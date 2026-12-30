"""Bounded, on-demand maintenance checks. No external requests or raw log output."""
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
import re
import sqlite3
from time import monotonic

from .private_sources import read_r18
from .studio_common import StudioError


CACHES = {
    'images': '封面、剧照和头像',
    'network': '资料源请求缓存',
    'openlist-startup': '播放启动缓存',
}
LOG_ENTRY = re.compile(r'^([0-9-]{10} [0-9:,]{12}) (WARNING|ERROR|CRITICAL) (.*)$')
ERROR_CATEGORIES = (
    (re.compile(r'locked|busy|数据库|sqlite', re.I), '数据库'),
    (re.compile(r'timeout|超时|429|403|connection|网络', re.I), '网络与访问'),
    (re.compile(r'cover|封面|sample|portrait|剧照|头像', re.I), '图片'),
    (re.compile(r'translat|ollama|翻译', re.I), '翻译'),
)


def cache_size(path, *, limit=4096, seconds=.18):
    import os
    pending=[path]
    scanned=total=0
    deadline=monotonic()+seconds
    complete=True
    try:
        if path.is_symlink() or path.is_junction():return {'size_bytes':0,'complete':False}
        while pending:
            directory=pending.pop()
            if monotonic()>=deadline:return {'size_bytes':total,'complete':False}
            if not directory.exists():continue
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if scanned>=limit or monotonic()>=deadline:return {'size_bytes':total,'complete':False}
                        scanned+=1
                        if entry.is_junction():continue
                        if entry.is_dir(follow_symlinks=False):pending.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):total+=entry.stat(follow_symlinks=False).st_size
            except OSError:
                complete=False
    except OSError:
        complete=False
    return {'size_bytes':total,'complete':complete}


def recent_errors(log):
    try:
        with log.open('rb') as stream:
            size=stream.seek(0,2)
            offset=max(0,size-65536)
            stream.seek(offset)
            data=stream.read(65536)
        lines=data.decode('utf-8',errors='replace').splitlines()
    except OSError:
        return []
    result=[]
    for line in reversed(lines[bool(offset):]):
        match=LOG_ENTRY.match(line)
        if not match:continue
        stamp,level,body=match.groups()
        category=next((name for pattern,name in ERROR_CATEGORIES if pattern.search(body)), '后台处理')
        result.append({'time':stamp,'level':level,'category':category})
        if len(result)==12:break
    return result


def snapshot(state):
    db=state.db
    services={'backend':'running','library':'available','r18':'unconfigured','openlist':'unchecked',
              'translation':'running' if state.bilingual.active else 'idle'}
    try:
        with db.connect() as con:con.execute('SELECT code FROM works LIMIT 1').fetchone()
    except (sqlite3.Error, OSError):
        services['library']='error'
    try:
        source=state.multi_source.private_sources.config()
        if source['database_path']:
            from .config import PROJECT_ROOT,within_project
            path=within_project(PROJECT_ROOT/source['database_path'])
            if path==db.path.resolve():raise ValueError()
            with read_r18(path) as con:con.execute('SELECT dvd_id FROM derived_video LIMIT 1').fetchone()
            services['r18']='available' if source['enabled'] else 'disabled'
    except (StudioError,OSError,ValueError):
        services['r18']='error'
    openlist=state.openlist_video.auth.status().get('state')
    if openlist in {'connected','checking','unchecked','error'}:services['openlist']=openlist
    sources={}
    try:
        # Reuse the network manager's local records. No site is contacted by this page.
        with state.network_protection.connect() as con:
            sources=dict(con.execute('SELECT state,COUNT(*) FROM health GROUP BY state').fetchall())
    except (sqlite3.Error,OSError):
        services['network']='error'
    else:
        services['network']='available'
    try:
        task_states=dict(Counter(task['state'] for task in state.task_conflicts.list()))
    except (sqlite3.Error,OSError):
        task_states=None
    return {
        'checked_at':datetime.now(UTC).isoformat(),
        'services':services,'tasks':task_states,'sources':sources,
        'caches':[{'label':label,**cache_size(db.data_dir/folder)} for folder,label in CACHES.items()],
        'errors':recent_errors(db.data_dir/'logs/online.log'),
    }
