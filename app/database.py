from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from threading import RLock
from datetime import datetime, timezone
from pathlib import Path

from .models import Work,category_flags
from .language import fuzzy_score, has_kana, local_genre, match_key, seed_for, simplified

REQUEST_DATABASE_EPOCH=ContextVar('request_database_epoch',default=None)
_DATABASE_LOCKS={}
_DATABASE_LOCKS_GUARD=RLock()


def code_prefix(code: str) -> str:
    value=unicodedata.normalize('NFKC',code).upper().strip()
    value=re.sub(r'[-_ ]?\d+$','',value).rstrip('-_ ')
    return value or '其他'


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def actor_name(value: str) -> str:
    name = ' '.join(unicodedata.normalize('NFKC', value).split())
    if not name or len(name) > 100 or any(ord(char) < 32 for char in name):
        raise ValueError('请输入 1～100 字的演员名称')
    return name


class Database:
    def __init__(self, path: Path, data_dir: Path | None = None):
        self.path = path
        self.data_dir = data_dir or path.parent
        self.epoch=0
        with _DATABASE_LOCKS_GUARD:self.maintenance_lock=_DATABASE_LOCKS.setdefault(str(path.resolve()),RLock())
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            version = con.execute('PRAGMA user_version').fetchone()[0]
            legacy = bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='works'").fetchone())
            if version>9:raise RuntimeError('数据库版本高于此软件支持版本，请使用更新的软件，未修改数据库')
            if legacy and version < 9:
                backup_path = path.with_name(path.stem + f'.v{max(1,version)}-backup.sqlite3')
                if not backup_path.exists():
                    backup=sqlite3.connect(backup_path)
                    try:con.backup(backup)
                    finally:backup.close()
            fusion_schema=con.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name='identity_names'").fetchone()
            if legacy and not fusion_schema:
                backup_path=path.with_name(path.stem+'.before-actor-fusion.sqlite3')
                if not backup_path.exists():
                    backup=sqlite3.connect(backup_path)
                    try:con.backup(backup)
                    finally:backup.close()
            con.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS actors (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
                    last_synced_at TEXT, last_attempt_at TEXT, scan_complete INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS works (
                    code TEXT PRIMARY KEY NOT NULL COLLATE NOCASE, title TEXT NOT NULL,
                    cover_url TEXT NOT NULL DEFAULT '', detail_url TEXT NOT NULL,
                    duration TEXT NOT NULL DEFAULT '', first_seen_at TEXT NOT NULL,
                    last_synced_at TEXT NOT NULL, detail_synced_at TEXT,
                    release_date TEXT NOT NULL DEFAULT '', large_cover_url TEXT NOT NULL DEFAULT '',
                    series TEXT NOT NULL DEFAULT '', studio TEXT NOT NULL DEFAULT '',
                    is_detail_fetched INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS actor_works (
                    actor_id INTEGER NOT NULL REFERENCES actors(id) ON DELETE CASCADE,
                    code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE, PRIMARY KEY(actor_id,code)
                );
                CREATE TABLE IF NOT EXISTS work_terms (
                    code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,
                    kind TEXT NOT NULL, name TEXT NOT NULL, url TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(code,kind,name)
                );
                CREATE TABLE IF NOT EXISTS actor_sources (
                    actor_id INTEGER NOT NULL REFERENCES actors(id) ON DELETE CASCADE,
                    source TEXT NOT NULL, profile_url TEXT NOT NULL, source_name TEXT NOT NULL,
                    last_scanned_at TEXT, PRIMARY KEY(actor_id,source,profile_url)
                );
                CREATE TABLE IF NOT EXISTS work_sources (
                    code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE, source TEXT NOT NULL,
                    title TEXT NOT NULL, cover_url TEXT NOT NULL DEFAULT '', detail_url TEXT NOT NULL,
                    release_date TEXT NOT NULL DEFAULT '', large_cover_url TEXT NOT NULL DEFAULT '',
                    duration TEXT NOT NULL DEFAULT '', series TEXT NOT NULL DEFAULT '', studio TEXT NOT NULL DEFAULT '',
                    is_detail_fetched INTEGER NOT NULL DEFAULT 0, last_synced_at TEXT NOT NULL,
                    PRIMARY KEY(code,source)
                );
                CREATE TABLE IF NOT EXISTS source_terms (
                    code TEXT NOT NULL, source TEXT NOT NULL, name TEXT NOT NULL,
                    PRIMARY KEY(code,source,name),
                    FOREIGN KEY(code,source) REFERENCES work_sources(code,source) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS actor_aliases (
                    actor_id INTEGER NOT NULL REFERENCES actors(id) ON DELETE CASCADE,
                    alias TEXT NOT NULL, normalized TEXT NOT NULL, PRIMARY KEY(actor_id,alias)
                );
                CREATE INDEX IF NOT EXISTS ix_actor_alias ON actor_aliases(normalized);
                CREATE TABLE IF NOT EXISTS name_cache (
                    query TEXT PRIMARY KEY,payload TEXT NOT NULL,expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS term_labels (
                    original TEXT PRIMARY KEY,zh TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'local'
                );
                CREATE TABLE IF NOT EXISTS metadata_labels (
                    kind TEXT NOT NULL,original TEXT NOT NULL,zh TEXT NOT NULL,ja TEXT NOT NULL,
                    PRIMARY KEY(kind,original)
                );
                CREATE TABLE IF NOT EXISTS translation_cache (
                    original TEXT NOT NULL,target TEXT NOT NULL,provider TEXT NOT NULL,
                    translated TEXT NOT NULL,detected TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(original,target,provider)
                );
                CREATE TABLE IF NOT EXISTS actor_groups (
                    id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS actor_group_members (
                    actor_id INTEGER NOT NULL REFERENCES actors(id) ON DELETE CASCADE,
                    group_id INTEGER NOT NULL REFERENCES actor_groups(id) ON DELETE CASCADE,
                    PRIMARY KEY(actor_id,group_id)
                );
                CREATE TABLE IF NOT EXISTS work_images (
                    code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,kind TEXT NOT NULL,
                    requested_url TEXT NOT NULL,downloaded_url TEXT NOT NULL DEFAULT '',cache_key TEXT NOT NULL DEFAULT '',
                    mime TEXT NOT NULL DEFAULT '',status TEXT NOT NULL,error TEXT NOT NULL DEFAULT '',attempted_at REAL NOT NULL,
                    PRIMARY KEY(code,kind)
                );
                CREATE TABLE IF NOT EXISTS code_lookups (
                    id TEXT PRIMARY KEY,code TEXT NOT NULL,cache_key TEXT NOT NULL,payload TEXT NOT NULL,created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_code_lookups ON code_lookups(code,cache_key,created_at DESC);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, state TEXT NOT NULL, mode TEXT NOT NULL, actor_id INTEGER,
                    created_at TEXT NOT NULL, finished_at TEXT, new_count INTEGER NOT NULL DEFAULT 0,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS job_new_works (
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE, PRIMARY KEY(job_id,code)
                );
                CREATE INDEX IF NOT EXISTS ix_aw_code ON actor_works(code);
                CREATE INDEX IF NOT EXISTS ix_terms_name ON work_terms(name,code);
                CREATE INDEX IF NOT EXISTS ix_sources_pending ON work_sources(source,is_detail_fetched);
                CREATE INDEX IF NOT EXISTS ix_jobs_time ON jobs(created_at DESC);
            ''')
            columns = {row['name'] for row in con.execute('PRAGMA table_info(works)')}
            for column, definition in {
                'release_date': "TEXT NOT NULL DEFAULT ''", 'large_cover_url': "TEXT NOT NULL DEFAULT ''",
                'series': "TEXT NOT NULL DEFAULT ''", 'studio': "TEXT NOT NULL DEFAULT ''",
                'is_detail_fetched': 'INTEGER NOT NULL DEFAULT 0',
                'title_zh': "TEXT NOT NULL DEFAULT ''", 'title_ja': "TEXT NOT NULL DEFAULT ''",
                'title_source': "TEXT NOT NULL DEFAULT ''", 'title_translation_status': "TEXT NOT NULL DEFAULT 'pending'",
                'title_translation_error': "TEXT NOT NULL DEFAULT ''",
            }.items():
                if column not in columns:
                    con.execute(f'ALTER TABLE works ADD COLUMN {column} {definition}')
            if legacy and version < 2:
                con.execute('''INSERT OR IGNORE INTO work_sources(code,source,title,cover_url,detail_url,duration,
                    release_date,large_cover_url,series,studio,is_detail_fetched,last_synced_at)
                    SELECT code,'legacy',title,cover_url,detail_url,duration,release_date,large_cover_url,series,studio,
                    CASE WHEN detail_synced_at IS NOT NULL THEN 1 ELSE 0 END,last_synced_at FROM works''')
                con.execute("INSERT OR IGNORE INTO source_terms(code,source,name) SELECT code,'legacy',name FROM work_terms")
                con.execute('UPDATE works SET is_detail_fetched=CASE WHEN detail_synced_at IS NOT NULL THEN 1 ELSE 0 END')
            source_columns={row['name'] for row in con.execute('PRAGMA table_info(work_sources)')}
            cast_migration=legacy and 'cast_count' not in source_columns
            for table in ('works','work_sources'):
                existing={row['name'] for row in con.execute(f'PRAGMA table_info({table})')}
                for column,definition in {'cast_count':'INTEGER','has_solo_tag':'INTEGER NOT NULL DEFAULT 0','has_compilation_tag':'INTEGER NOT NULL DEFAULT 0'}.items():
                    if column not in existing: con.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
            if cast_migration:
                con.execute('UPDATE work_sources SET is_detail_fetched=0')
                con.execute('UPDATE works SET is_detail_fetched=0')
                for row in con.execute('SELECT code,source FROM work_sources').fetchall():
                    genres=[term[0] for term in con.execute('SELECT name FROM source_terms WHERE code=? AND source=?',(row['code'],row['source']))]
                    solo,compilation=category_flags(genres)
                    con.execute('UPDATE work_sources SET has_solo_tag=?,has_compilation_tag=? WHERE code=? AND source=?',(int(solo),int(compilation),row['code'],row['source']))
                for row in con.execute('SELECT code FROM works').fetchall(): self._refresh_cast(con,row['code'])
            actor_columns={row['name'] for row in con.execute('PRAGMA table_info(actors)')}
            for column in ['name_zh','name_ja']:
                if column not in actor_columns:
                    con.execute(f"ALTER TABLE actors ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            if 'custom_name' not in actor_columns:
                con.execute("ALTER TABLE actors ADD COLUMN custom_name TEXT NOT NULL DEFAULT ''")
            if 'deleted_at' not in actor_columns:
                con.execute('ALTER TABLE actors ADD COLUMN deleted_at TEXT')
            for row in con.execute('SELECT * FROM actors').fetchall():
                seed=seed_for(row['name'])
                # 已保存的姓名保持原样；重启只补缺失值和别名，不再反复简繁转换。
                self._aliases(con,row['id'],seed['name_zh'] if seed and not row['name_zh'] else '',seed['name_ja'] if seed and not row['name_ja'] else '',
                              [row['name'],row['name_zh'],row['name_ja']]+(seed['aliases'] if seed else []))
            for row in con.execute('SELECT DISTINCT name FROM work_terms').fetchall():
                label,complete=local_genre(row[0])
                con.execute('INSERT INTO term_labels(original,zh,status) VALUES(?,?,?) ON CONFLICT DO NOTHING',
                            (row[0],label,'local' if complete else 'pending'))
            from .video import init_video_schema
            init_video_schema(con)
            from .library import init_library_schema
            init_library_schema(con)
            from .extension_schema import init_extension_schema
            init_extension_schema(con)
            if not fusion_schema:
                from .actor_identity import install
                install(con)
            con.execute('PRAGMA user_version=9')
            for row in con.execute("SELECT id,payload FROM jobs WHERE state IN ('queued','running','paused')").fetchall():
                job = json.loads(row['payload'])
                job.update(state='interrupted', finished_at=now(), message='上次任务中断，重新同步即可续爬')
                job['new_count'] = con.execute('SELECT COUNT(*) FROM job_new_works WHERE job_id=?', (row['id'],)).fetchone()[0]
                con.execute('UPDATE jobs SET state=?,finished_at=?,new_count=?,payload=? WHERE id=?',
                            (job['state'], job['finished_at'], job['new_count'], json.dumps(job, ensure_ascii=False), row['id']))

    @contextmanager
    def connect(self):
        with self.maintenance_lock:
            expected=REQUEST_DATABASE_EPOCH.get()
            if expected is not None and expected!=(str(self.path.resolve()),self.epoch):
                from .studio_common import StudioError
                raise StudioError('数据库已恢复，本次旧请求已停止，请重新加载应用',409)
            con = sqlite3.connect(self.path, timeout=30)
            con.row_factory = sqlite3.Row
            con.create_function('code_prefix',1,code_prefix,deterministic=True)
            con.execute('PRAGMA foreign_keys=ON')
            con.execute('PRAGMA busy_timeout=30000')
            try:
                with con:yield con
            finally:con.close()

    @staticmethod
    def _aliases(con,actor_id: int,name_zh: str='',name_ja: str='',aliases=()):
        if name_zh:
            con.execute('UPDATE actors SET name_zh=? WHERE id=?',(simplified(name_zh),actor_id))
        if name_ja:
            con.execute('UPDATE actors SET name_ja=? WHERE id=?',(name_ja,actor_id))
        for alias in dict.fromkeys([name_zh,name_ja,*aliases]):
            if alias and len(alias)<=100 and match_key(alias):
                con.execute('INSERT INTO actor_aliases(actor_id,alias,normalized) VALUES(?,?,?) ON CONFLICT DO NOTHING',
                            (actor_id,alias,match_key(alias)))

    def set_actor_names(self,actor_id: int,name_zh: str='',name_ja: str='',aliases=()):
        with self.connect() as con:
            self._aliases(con,actor_id,name_zh,name_ja,aliases)

    def ensure_actor(self, name: str,name_zh: str='',name_ja: str='',aliases=()) -> dict:
        name = actor_name(name)
        seed=seed_for(name)
        if seed:
            name_zh=name_zh or seed['name_zh']; name_ja=name_ja or seed['name_ja']; aliases=[*aliases,*seed['aliases']]
        with self.connect() as con:
            existing=con.execute('SELECT * FROM actors WHERE name=?',(name,)).fetchone()
            if existing is None:
                keys=list(dict.fromkeys(match_key(value) for value in [name,name_zh,name_ja,*aliases] if value))
                matches=con.execute('SELECT DISTINCT actor_id FROM actor_aliases WHERE normalized IN ('+','.join('?' for _ in keys)+')',keys).fetchall()
                if len(matches)==1:
                    existing=con.execute('SELECT * FROM actors WHERE id=?',(matches[0][0],)).fetchone()
            if existing:
                con.execute('UPDATE actors SET deleted_at=NULL WHERE id=?',(existing['id'],))
                self._aliases(con,existing['id'],name_zh,name_ja,[name,*aliases])
                return dict(con.execute('SELECT * FROM actors WHERE id=?',(existing['id'],)).fetchone())
            con.execute('INSERT INTO actors(id,name,created_at) VALUES(?,?,?) ON CONFLICT(name) DO NOTHING', (self.next_actor_id(con),name,now()))
            row=con.execute('SELECT * FROM actors WHERE name=?', (name,)).fetchone()
            self._aliases(con,row['id'],name_zh or (simplified(name) if not has_kana(name) else ''),name_ja,[name,*aliases])
            return dict(con.execute('SELECT * FROM actors WHERE id=?',(row['id'],)).fetchone())

    @staticmethod
    def next_actor_id(con):
        # 已彻底删除的 ID 不再复用，避免旧任务或页面指向后来新增的其他演员。
        row=con.execute("SELECT value FROM studio_settings WHERE key='actor-id-high-watermark'").fetchone()
        high=int(row[0]) if row else 0
        return max(high,con.execute('SELECT COALESCE(MAX(id),0) FROM actors').fetchone()[0])+1

    def actor_suggestions(self,query: str) -> list[dict]:
        with self.connect() as con:
            result=[]
            for row in con.execute('SELECT * FROM actors WHERE deleted_at IS NULL'):
                aliases=[item[0] for item in con.execute('SELECT alias FROM actor_aliases WHERE actor_id=?',(row['id'],))]
                aliases=list(dict.fromkeys([row['name'],row['name_zh'],row['name_ja'],*aliases]))
                score=max(fuzzy_score(query,alias) for alias in [*aliases,row['custom_name']])
                if score>=0.45:
                    result.append({'actor_id':row['id'],'name_zh':row['name_zh'] or row['name'],
                                   'name_ja':row['name_ja'],'aliases':[alias for alias in aliases if alias],
                                   'display_name':row['custom_name'] or row['name_zh'] or row['name'],
                                   'score':score,'origin':'本地演员'})
            return result

    def name_cache(self,query: str) -> list[dict] | None:
        import time
        with self.connect() as con:
            row=con.execute('SELECT payload FROM name_cache WHERE query=? AND expires_at>?',(match_key(query),time.time())).fetchone()
            return json.loads(row[0]) if row else None

    def save_name_cache(self,query: str,items: list[dict]):
        import time
        with self.connect() as con:
            con.execute('INSERT INTO name_cache(query,payload,expires_at) VALUES(?,?,?) ON CONFLICT(query) DO UPDATE SET payload=excluded.payload,expires_at=excluded.expires_at',
                        (match_key(query),json.dumps(items,ensure_ascii=False),time.time()+(86400*30 if items else 3600)))

    def get_actor(self, actor_id: int) -> dict | None:
        with self.connect() as con:
            row = con.execute('SELECT * FROM actors WHERE id=?', (actor_id,)).fetchone()
            return dict(row) if row else None

    def actors(self,deleted: bool=False) -> list[dict]:
        with self.connect() as con:
            rows=[dict(row) for row in con.execute('''SELECT a.*,COUNT(aw.code) AS work_count,
                COALESCE(SUM(w.is_detail_fetched),0) AS detail_count,fd.name AS fusion_name FROM actors a
                LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id
                LEFT JOIN identity_works aw ON aw.actor_id=a.id LEFT JOIN works w ON w.code=aw.code
                WHERE '''+('a.deleted_at IS NOT NULL' if deleted else 'a.deleted_at IS NULL')+'''
                AND NOT EXISTS(SELECT 1 FROM actor_fusions f WHERE f.member_id=a.id)
                GROUP BY a.id ORDER BY COALESCE(a.last_synced_at,a.created_at) DESC,a.id DESC''')]
            for row in rows:
                row['display_name']=row.pop('fusion_name') or row['custom_name'] or row['name_zh'] or row['name']
                row['groups']=[dict(item) for item in con.execute('''SELECT DISTINCT g.id,g.name FROM actor_groups g JOIN actor_group_members m
                    ON m.group_id=g.id JOIN actor_identity_map i ON i.member_id=m.actor_id WHERE i.actor_id=? ORDER BY g.name''',(row['id'],))]
            return rows

    def groups(self) -> list[dict]:
        with self.connect() as con:
            order=con.execute("SELECT value FROM studio_settings WHERE key='actor-group-order'").fetchone()
            rows=[dict(row) for row in con.execute('''SELECT g.id,g.name,COUNT(DISTINCT i.actor_id) AS actor_count FROM actor_groups g
                LEFT JOIN actor_group_members m ON m.group_id=g.id LEFT JOIN actors a ON a.id=m.actor_id AND a.deleted_at IS NULL
                LEFT JOIN actor_identity_map i ON i.member_id=a.id
                GROUP BY g.id ORDER BY g.name''')]
        if not order:return rows
        try:stored=json.loads(order[0])
        except (TypeError,ValueError):return rows
        if not isinstance(stored,list):return rows
        positions={value:i for i,value in enumerate(stored) if type(value) is int}
        return sorted(rows,key=lambda row:positions.get(row['id'],len(stored)))

    def reorder_groups(self,group_ids: list[int]) -> None:
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            current={row[0] for row in con.execute('SELECT id FROM actor_groups')}
            if len(group_ids)!=len(current) or set(group_ids)!=current:
                raise ValueError('分组列表已变化，请刷新后重新排序')
            con.execute("INSERT INTO studio_settings(key,value) VALUES('actor-group-order',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(group_ids),))

    def save_group(self,name: str,group_id: int | None=None) -> dict:
        name=actor_name(name)
        with self.connect() as con:
            if group_id is None:
                cursor=con.execute('INSERT INTO actor_groups(name,created_at) VALUES(?,?)',(name,now()))
                group_id=cursor.lastrowid
            else:
                if not con.execute('SELECT 1 FROM actor_groups WHERE id=?',(group_id,)).fetchone(): raise ValueError('分组不存在')
                con.execute('UPDATE actor_groups SET name=? WHERE id=?',(name,group_id))
            return dict(con.execute('SELECT * FROM actor_groups WHERE id=?',(group_id,)).fetchone())

    def delete_group(self,group_id: int):
        with self.connect() as con:
            con.execute('DELETE FROM actor_groups WHERE id=?',(group_id,))

    def update_actor(self,actor_id: int,custom_name: str | None=None,group_ids: list[int] | None=None):
        with self.connect() as con:
            if custom_name is not None:
                custom_name=actor_name(custom_name) if custom_name.strip() else ''
                con.execute('UPDATE actors SET custom_name=? WHERE id=?',(custom_name,actor_id))
            if group_ids is not None:
                group_ids=list(dict.fromkeys(group_ids))
                for group_id in group_ids:
                    if not con.execute('SELECT 1 FROM actor_groups WHERE id=?',(group_id,)).fetchone(): raise ValueError('所选分组不存在')
                con.execute('DELETE FROM actor_group_members WHERE actor_id=?',(actor_id,))
                con.executemany('INSERT INTO actor_group_members(actor_id,group_id) VALUES(?,?)',[(actor_id,group_id) for group_id in group_ids])

    def delete_actor(self,actor_id: int):
        with self.connect() as con:
            from .actor_identity import members
            from .studio_common import StudioError
            if len(members(con,actor_id))>1:raise StudioError('请先解除演员融合，再删除原档案',409)
            con.execute('UPDATE actors SET deleted_at=? WHERE id=?',(now(),actor_id))

    def restore_actor(self,actor_id: int):
        with self.connect() as con:
            con.execute('UPDATE actors SET deleted_at=NULL WHERE id=?',(actor_id,))

    def profiles(self, actor_id: int, source: str = '') -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute('SELECT * FROM actor_sources WHERE actor_id=?' +
                (' AND source=?' if source else '') + ' ORDER BY source,profile_url',
                (actor_id, source) if source else (actor_id,))]

    def bind_profile(self, actor_id: int, source: str, url: str, name: str):
        with self.connect() as con:
            con.execute('''INSERT INTO actor_sources(actor_id,source,profile_url,source_name) VALUES(?,?,?,?)
                ON CONFLICT(actor_id,source,profile_url) DO UPDATE SET source_name=excluded.source_name''',
                (actor_id, source, url, name))

    def statuses(self, actor_id: int, source: str) -> dict[str, bool]:
        with self.connect() as con:
            return {row['code']: bool(row['is_detail_fetched']) for row in con.execute('''SELECT ws.code,ws.is_detail_fetched
                FROM work_sources ws JOIN actor_works aw ON aw.code=ws.code WHERE aw.actor_id=? AND ws.source=?''', (actor_id, source))}

    def pending(self, actor_id: int, source: str) -> list[Work]:
        with self.connect() as con:
            rows = con.execute('''SELECT ws.* FROM work_sources ws JOIN actor_works aw ON aw.code=ws.code
                WHERE aw.actor_id=? AND ws.source=? AND ws.is_detail_fetched=0''', (actor_id, source)).fetchall()
            return [Work(code=row['code'], title=row['title'], cover_url=row['cover_url'], detail_url=row['detail_url'],
                         source=source, release_date=row['release_date'], large_cover_url=row['large_cover_url'],
                         duration=row['duration'], series=row['series'], studio=row['studio']) for row in rows]

    def upsert(self, actor_id: int, work: Work, job_id: str | None) -> bool:
        timestamp = now()
        code = work.code.upper().strip()
        if not code:
            raise ValueError('作品编号不能为空')
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            is_new = con.execute('SELECT 1 FROM works WHERE code=?', (code,)).fetchone() is None
            con.execute('''INSERT INTO works(code,title,cover_url,detail_url,first_seen_at,last_synced_at)
                VALUES(?,?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET last_synced_at=excluded.last_synced_at''',
                (code, work.title, work.cover_url, work.detail_url, timestamp, timestamp))
            con.execute('INSERT INTO actor_works(actor_id,code) VALUES(?,?) ON CONFLICT DO NOTHING', (actor_id, code))
            con.execute('''INSERT INTO work_sources(code,source,title,cover_url,detail_url,release_date,large_cover_url,
                duration,series,studio,is_detail_fetched,last_synced_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(code,source) DO UPDATE SET
                title=CASE WHEN excluded.title<>'' AND (excluded.is_detail_fetched=1 OR work_sources.is_detail_fetched=0)
                    THEN excluded.title ELSE work_sources.title END,
                cover_url=CASE WHEN excluded.cover_url<>'' THEN excluded.cover_url ELSE work_sources.cover_url END,
                detail_url=excluded.detail_url,
                release_date=CASE WHEN excluded.release_date<>'' THEN excluded.release_date ELSE work_sources.release_date END,
                large_cover_url=CASE WHEN excluded.large_cover_url<>'' THEN excluded.large_cover_url ELSE work_sources.large_cover_url END,
                duration=CASE WHEN excluded.duration<>'' THEN excluded.duration ELSE work_sources.duration END,
                series=CASE WHEN excluded.is_detail_fetched=1 THEN excluded.series ELSE work_sources.series END,
                studio=CASE WHEN excluded.is_detail_fetched=1 THEN excluded.studio ELSE work_sources.studio END,
                is_detail_fetched=MAX(work_sources.is_detail_fetched,excluded.is_detail_fetched), last_synced_at=excluded.last_synced_at''',
                (code, work.source, work.title, work.cover_url, work.detail_url, work.release_date,
                 work.large_cover_url, work.duration, work.series, work.studio, int(work.detail_complete), timestamp))
            if work.detail_complete:
                solo,compilation=category_flags(work.genres)
                con.execute('UPDATE work_sources SET cast_count=?,has_solo_tag=?,has_compilation_tag=? WHERE code=? AND source=?',
                            (work.cast_count,int(work.has_solo_tag or solo),int(work.has_compilation_tag or compilation),code,work.source))
                con.execute('DELETE FROM source_terms WHERE code=? AND source=?', (code, work.source))
                con.executemany('INSERT INTO source_terms(code,source,name) VALUES(?,?,?) ON CONFLICT DO NOTHING',
                                [(code, work.source, name.strip()) for name in work.genres if name.strip()])
                for name in work.genres:
                    if name.strip():
                        label,complete=local_genre(name.strip())
                        con.execute('INSERT INTO term_labels(original,zh,status) VALUES(?,?,?) ON CONFLICT DO NOTHING',
                                    (name.strip(),label,'local' if complete else 'pending'))
            source_rows = con.execute("""SELECT * FROM work_sources WHERE code=? ORDER BY
                CASE source WHEN 'javbus' THEN 0 WHEN 'javdb' THEN 1 ELSE 2 END""", (code,)).fetchall()
            values = {key: next((row[key] for row in source_rows if row[key]), '') for key in
                      ['title', 'cover_url', 'detail_url', 'release_date', 'large_cover_url', 'duration', 'series', 'studio']}
            fetched = int(any(row['is_detail_fetched'] for row in source_rows))
            previous=con.execute('SELECT title,title_translation_status FROM works WHERE code=?',(code,)).fetchone()
            if previous['title']!=values['title'] and previous['title_translation_status']!='manual':
                con.execute("UPDATE works SET title_zh='',title_ja='',title_translation_status='pending',title_translation_error='' WHERE code=?",(code,))
            con.execute('''UPDATE works SET title=?,cover_url=?,detail_url=?,release_date=?,large_cover_url=?,duration=?,
                series=?,studio=?,is_detail_fetched=?,detail_synced_at=CASE WHEN ? THEN ? ELSE detail_synced_at END WHERE code=?''',
                (*values.values(), fetched, int(work.detail_complete), timestamp, code))
            con.execute('DELETE FROM work_terms WHERE code=?', (code,))
            con.execute("INSERT INTO work_terms(code,kind,name) SELECT DISTINCT code,'category',name FROM source_terms WHERE code=?", (code,))
            self._refresh_cast(con,code)
            if work.detail_complete:
                # 详情扩展沿用已存在的字段；只补空值，保留用户确认过的资料。
                for field in ('description','director','publisher'):
                    value=getattr(work,field,'').strip()
                    if value:con.execute('UPDATE works SET '+field+'=? WHERE code=? AND '+field+"=''",(value,code))
                if work.performers:
                    row=con.execute('SELECT performers_json FROM works WHERE code=?',(code,)).fetchone()
                    performers=list(dict.fromkeys([*json.loads(row[0] or '[]'),*work.performers]))
                    con.execute('UPDATE works SET performers_json=? WHERE code=?',(json.dumps(performers,ensure_ascii=False),code))
                con.execute("UPDATE works SET metadata_source_name=CASE WHEN metadata_source_url='' THEN ? ELSE metadata_source_name END,metadata_source_url=CASE WHEN metadata_source_url='' THEN ? ELSE metadata_source_url END,metadata_updated_at=?,metadata_status=CASE WHEN metadata_status='missing' THEN 'catalog' ELSE metadata_status END WHERE code=?",(work.source,work.detail_url,timestamp,code))
            from .library import apply_overrides
            apply_overrides(con,code)
            from .taxonomy import apply_taxonomy
            apply_taxonomy(con,code)
            if is_new and job_id:
                con.execute('INSERT INTO job_new_works(job_id,code) VALUES(?,?) ON CONFLICT DO NOTHING', (job_id, code))
            return is_new

    @staticmethod
    def _refresh_cast(con,code):
        row=con.execute('SELECT MAX(cast_count) AS cast_count,MAX(has_solo_tag) AS solo,MAX(has_compilation_tag) AS compilation FROM work_sources WHERE code=?',(code,)).fetchone()
        con.execute('UPDATE works SET cast_count=?,has_solo_tag=?,has_compilation_tag=? WHERE code=?',
                    (row['cast_count'],row['solo'] or 0,row['compilation'] or 0,code))

    def mark_detail_failed(self,code,source):
        with self.connect() as con:
            con.execute('UPDATE work_sources SET is_detail_fetched=0 WHERE code=? AND source=?',(code,source))
            con.execute('UPDATE works SET is_detail_fetched=EXISTS(SELECT 1 FROM work_sources WHERE code=? AND is_detail_fetched=1) WHERE code=?',(code,code))

    def mark_attempt(self, actor_id: int):
        with self.connect() as con:
            con.execute('UPDATE actors SET last_attempt_at=? WHERE id=?', (now(), actor_id))

    def mark_scanned(self, actor_id: int, source: str, url: str):
        with self.connect() as con:
            con.execute('UPDATE actor_sources SET last_scanned_at=? WHERE actor_id=? AND source=? AND profile_url=?', (now(), actor_id, source, url))

    def mark_synced(self, actor_id: int):
        with self.connect() as con:
            con.execute('UPDATE actors SET last_synced_at=?,scan_complete=1 WHERE id=?', (now(), actor_id))

    def save_job(self, job: dict):
        with self.connect() as con:
            con.execute('''INSERT INTO jobs(id,state,mode,actor_id,created_at,finished_at,new_count,payload)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,
                finished_at=excluded.finished_at,new_count=excluded.new_count,payload=excluded.payload''',
                (job['id'], job['state'], job['mode'], job.get('actor_id'), job['created_at'], job.get('finished_at'),
                 job['new_count'], json.dumps(job, ensure_ascii=False)))

    def get_job(self, job_id: str) -> dict | None:
        with self.connect() as con:
            row = con.execute('SELECT payload FROM jobs WHERE id=?', (job_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def latest_job(self) -> dict | None:
        with self.connect() as con:
            row = con.execute('SELECT payload FROM jobs ORDER BY created_at DESC,rowid DESC LIMIT 1').fetchone()
            return json.loads(row[0]) if row else None

    def stats(self) -> dict:
        with self.connect() as con:
            active="EXISTS(SELECT 1 FROM actor_works aw JOIN actors a ON a.id=aw.actor_id WHERE aw.code=w.code AND a.deleted_at IS NULL)"
            return {'actors': con.execute('SELECT COUNT(*) FROM actors WHERE deleted_at IS NULL').fetchone()[0],
                    'works': con.execute('SELECT COUNT(*) FROM works w WHERE '+active).fetchone()[0],
                    'categories': con.execute('SELECT COUNT(DISTINCT t.name) FROM work_terms t JOIN works w ON w.code=t.code WHERE '+active).fetchone()[0],
                    'pending': con.execute('SELECT COUNT(*) FROM works w WHERE is_detail_fetched=0 AND '+active).fetchone()[0]}

    def terms(self, actor_id: int) -> list[dict]:
        with self.connect() as con:
            grouped={}
            for row in con.execute('''SELECT t.name,t.code,COALESCE(l.zh,t.name) AS zh FROM work_terms t
                JOIN identity_works aw ON aw.code=t.code LEFT JOIN term_labels l ON l.original=t.name WHERE aw.actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?)''',(actor_id,)):
                entry=grouped.setdefault(row['zh'],{'codes':set(),'originals':set()})
                entry['codes'].add(row['code']); entry['originals'].add(row['name'])
            rows=[{'kind':'genre','name':name,'count':len(entry['codes']),'originals':sorted(entry['originals'])} for name,entry in grouped.items()]
            for field in ['series', 'studio']:
                rows += [dict(row) for row in con.execute(f'''SELECT ? AS kind,ws.{field} AS name,COUNT(DISTINCT ws.code) AS count
                    FROM work_sources ws JOIN identity_works aw ON aw.code=ws.code WHERE aw.actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?) AND ws.{field}<>'' GROUP BY ws.{field}''', (field, actor_id))]
            for row in rows:
                if row['kind'] in {'series','studio'}:
                    row.update(self.metadata_label(con,row['kind'],row['name']))
            rows += [dict(row) for row in con.execute('SELECT code_prefix(code) AS name,COUNT(*) AS count,\'prefix\' AS kind FROM identity_works WHERE actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?) GROUP BY code_prefix(code)',(actor_id,))]
            return sorted(rows, key=lambda row: (-row['count'], row['name']))

    def works(self, actor_id: int, genres: list[str] = (), series: list[str] = (), studios: list[str] = (),
              genre_mode: str = 'and', query: str = '', sort: str = 'release', page: int = 1,
              page_size: int = 24, batch_id: str = '', prefixes: list[str] = (),exact_code: str='',included: dict | None=None,excluded: dict | None=None,solo_only: bool=False,video_status: str='all',year_min: int | None=None,year_max: int | None=None) -> dict:
        clauses = ['aw.actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?)']
        if video_status in {'linked','unlinked'}:
            clauses.append(('NOT ' if video_status=='unlinked' else '')+'EXISTS(SELECT 1 FROM work_video_links vl WHERE vl.code=w.code)')
        args: list = [actor_id]
        if year_min is not None or year_max is not None:
            clauses.append("w.release_date >= ? AND w.release_date < ?")
            args.extend((str(year_min or 1900),str((year_max or 2100)+1)))
        for selections,negative in ((included or {},False),(excluded or {},True)):
            for kind,selected in selections.items():
                if kind not in {'genre','series','studio'}: continue
                for name in dict.fromkeys(selected):
                    if kind=='genre':
                        condition='EXISTS(SELECT 1 FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name WHERE t.code=w.code AND (t.name=? OR l.zh=?))'
                        args.extend([name,name])
                    else:
                        condition=f'EXISTS(SELECT 1 FROM work_sources ws WHERE ws.code=w.code AND ws.{kind}=?)'
                        args.append(name)
                    clauses.append(('NOT ' if negative else '')+condition)
        if exact_code:
            clauses.append('w.code=?'); args.append(exact_code.upper())
        if prefixes:
            clauses.append('code_prefix(w.code) IN ('+','.join('?' for _ in prefixes)+')')
            args.extend(prefixes)
        if genres:
            if genre_mode == 'and':
                for genre in dict.fromkeys(genres):
                    clauses.append('EXISTS(SELECT 1 FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name WHERE t.code=w.code AND (t.name=? OR l.zh=?))')
                    args.extend([genre,genre])
            else:
                placeholders=','.join('?' for _ in genres)
                clauses.append('EXISTS(SELECT 1 FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name WHERE t.code=w.code AND (t.name IN ('+placeholders+') OR l.zh IN ('+placeholders+')))')
                args.extend([*genres,*genres])
        for field, selected in [('series', series), ('studio', studios)]:
            if selected:
                clauses.append(f'EXISTS(SELECT 1 FROM work_sources ws WHERE ws.code=w.code AND ws.{field} IN (' + ','.join('?' for _ in selected) + '))')
                args.extend(selected)
        if query:
            for token in query.split():
                choices=[]
                for variant in dict.fromkeys([token,simplified(unicodedata.normalize('NFKC',token))]):
                    escaped=variant.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
                    choices.append("(w.title LIKE ? ESCAPE '\\' OR w.code LIKE ? ESCAPE '\\' OR w.title_zh LIKE ? ESCAPE '\\' OR w.title_ja LIKE ? ESCAPE '\\')")
                    args.extend(['%'+escaped+'%']*4)
                clauses.append('('+' OR '.join(choices)+')')
        where = ' AND '.join(clauses)
        order = {'code': 'w.code COLLATE NOCASE ASC', 'latest': 'w.first_seen_at DESC,w.rowid DESC',
                 'release': 'w.release_date DESC,w.code COLLATE NOCASE ASC',
                 'prefix': 'code_prefix(w.code),w.release_date DESC,w.code'}[sort]
        with self.connect() as con:
            total = con.execute(f'SELECT COUNT(*) FROM works w JOIN identity_works aw ON aw.code=w.code WHERE {where}', args).fetchone()[0]
            rows = con.execute(f'''SELECT w.*,EXISTS(SELECT 1 FROM job_new_works n WHERE n.code=w.code AND n.job_id=?) AS is_new
                FROM works w JOIN identity_works aw ON aw.code=w.code WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?''',
                [batch_id, *args, page_size, (page - 1) * page_size]).fetchall()
            codes=json.dumps([row['code'] for row in rows])
            def grouped(sql):
                by_code={}
                for related in con.execute(sql,(codes,)):
                    entry=dict(related)
                    by_code.setdefault(entry.pop('code'),[]).append(entry)
                return by_code
            terms=grouped('''SELECT t.code,t.name,COALESCE(l.zh,t.name) AS zh
                FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name
                WHERE t.code IN (SELECT value FROM json_each(?)) ORDER BY zh''')
            videos=grouped('''SELECT l.code,v.name,v.verification_status,v.verification_message,l.id AS link_id
                FROM work_video_links l JOIN video_files v ON v.id=l.video_id
                WHERE l.code IN (SELECT value FROM json_each(?)) ORDER BY l.id''')
            sources=grouped('''SELECT code,source,detail_url,series,studio,is_detail_fetched,cast_count,has_solo_tag,has_compilation_tag
                FROM work_sources WHERE code IN (SELECT value FROM json_each(?)) ORDER BY source''')
            names={kind:{row[kind] for group in sources.values() for row in group if row[kind]} for kind in ('series','studio')}
            translations={(row['kind'],row['original']):row for row in con.execute('''SELECT kind,original,zh,ja
                FROM metadata_labels WHERE (kind='series' AND original IN (SELECT value FROM json_each(?)))
                OR (kind='studio' AND original IN (SELECT value FROM json_each(?)))''',
                (json.dumps(sorted(names['series'])),json.dumps(sorted(names['studio']))))}
            items = []
            for row in rows:
                item = dict(row)
                labels=terms.get(row['code'],[])
                item['genres_original']=[term['name'] for term in labels]
                item['genre_original_map']={name:[term['name'] for term in labels if term['zh']==name] for name in dict.fromkeys(term['zh'] for term in labels)}
                item['genres']=list(dict.fromkeys(term['zh'] for term in labels))
                item['title_original']=item['title']
                video_rows=videos.get(row['code'],[])
                item['video_bindings']=video_rows
                item['video_linked']=bool(video_rows)
                from urllib.parse import quote
                import hashlib
                version=hashlib.sha256(('original:'+ (item['large_cover_url'] or item['cover_url'])).encode()).hexdigest()[:12]
                item['image_url']='/api/works/'+quote(item['code'],safe='')+'/image?v='+version
                item['large_image_url']='/api/works/'+quote(item['code'],safe='')+'/image?kind=large'
                item['sources'] = sources.get(row['code'],[])
                item['has_solo_tag']=bool(item['has_solo_tag']); item['has_compilation_tag']=bool(item['has_compilation_tag'])
                item['series_all'] = list(dict.fromkeys(s['series'] for s in item['sources'] if s['series']))
                item['studios_all'] = list(dict.fromkeys(s['studio'] for s in item['sources'] if s['studio']))
                item['prefix']=code_prefix(item['code'])
                item['series_labels']=[self.describe_metadata(name,translations.get(('series',name))) for name in item['series_all']]
                item['studio_labels']=[self.describe_metadata(name,translations.get(('studio',name))) for name in item['studios_all']]
                item['is_new'] = bool(item['is_new'])
                item['is_detail_fetched'] = bool(item['is_detail_fetched'])
                items.append(item)
            return {'items': items, 'total': total, 'page': page, 'page_size': page_size}

    def pending_titles(self,actor_id: int) -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute('''SELECT w.code,w.title FROM works w JOIN actor_works aw ON aw.code=w.code
                WHERE aw.actor_id=? AND w.title_translation_status<>'manual' AND
                (w.title_translation_status<>'complete' OR w.title_source<>w.title)''',(actor_id,))]

    @staticmethod
    def metadata_label(con,kind,original):
        row=con.execute('SELECT zh,ja FROM metadata_labels WHERE kind=? AND original=?',(kind,original)).fetchone()
        return Database.describe_metadata(original,row)

    @staticmethod
    def describe_metadata(original,row):
        return {'original':original,'zh':row['zh'] if row else simplified(original),
                'ja':row['ja'] if row else original if re.search(r'[\u3040-\u30ff]',original) else '',
                'translated':bool(row)}

    def pending_metadata(self,actor_id):
        with self.connect() as con:
            return [{'kind':kind,'original':row[0]} for kind in ('series','studio') for row in con.execute(
                f'''SELECT DISTINCT ws.{kind} FROM work_sources ws JOIN actor_works aw ON aw.code=ws.code
                    WHERE aw.actor_id=? AND ws.{kind}<>'' AND NOT EXISTS(SELECT 1 FROM metadata_labels l
                    WHERE l.kind=? AND l.original=ws.{kind})''',(actor_id,kind))]

    def save_metadata(self,kind,original,zh,ja):
        with self.connect() as con:
            con.execute('INSERT INTO metadata_labels VALUES(?,?,?,?) ON CONFLICT(kind,original) DO UPDATE SET zh=excluded.zh,ja=excluded.ja',
                        (kind,original,simplified(zh),ja))

    def save_titles(self,code: str,zh: str,ja: str,original: str,status: str='complete'):
        with self.connect() as con:
            con.execute('''UPDATE works SET title_zh=?,title_ja=?,title_source=?,title_translation_status=?,title_translation_error=''
                WHERE code=? AND (title_translation_status<>'manual' OR ?='manual') AND title=?''',(zh,ja,original,status,code,status,original))

    def fail_title(self,code: str,message: str):
        with self.connect() as con:
            con.execute("UPDATE works SET title_translation_status='failed',title_translation_error=? WHERE code=? AND title_translation_status<>'manual'",(message[:500],code))

    def pending_genres(self,actor_id: int) -> list[str]:
        with self.connect() as con:
            return [row[0] for row in con.execute('''SELECT DISTINCT l.original FROM term_labels l JOIN work_terms t ON t.name=l.original
                JOIN actor_works aw ON aw.code=t.code WHERE aw.actor_id=? AND l.status IN ('pending','failed')''',(actor_id,))]

    def save_genre_label(self,original: str,zh: str):
        with self.connect() as con:
            con.execute("INSERT INTO term_labels(original,zh,status) VALUES(?,?,'complete') ON CONFLICT(original) DO UPDATE SET zh=excluded.zh,status='complete'",(original,simplified(zh)))

    def translation_cache(self,text: str,target: str,provider: str) -> dict | None:
        with self.connect() as con:
            row=con.execute('SELECT translated,detected FROM translation_cache WHERE original=? AND target=? AND provider=?',(text,target,provider)).fetchone()
            return dict(row) if row else None

    def save_translation_cache(self,text: str,target: str,provider: str,translated: str,detected: str):
        with self.connect() as con:
            con.execute('INSERT INTO translation_cache(original,target,provider,translated,detected) VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING',
                        (text,target,provider,translated,detected))

    def image_work(self,code: str) -> dict | None:
        with self.connect() as con:
            row=con.execute('SELECT code,cover_url,large_cover_url,detail_url FROM works WHERE code=? COLLATE NOCASE',(code,)).fetchone()
            return dict(row) if row else None

    def image_record(self,code: str,kind: str) -> dict | None:
        with self.connect() as con:
            row=con.execute('SELECT * FROM work_images WHERE code=? AND kind=?',(code,kind)).fetchone()
            return dict(row) if row else None

    def save_image(self,code: str,kind: str,requested_url: str,downloaded_url: str='',cache_key: str='',mime: str='',error: str='',connection=None):
        import time
        def write(con):
            con.execute('''INSERT INTO work_images(code,kind,requested_url,downloaded_url,cache_key,mime,status,error,attempted_at)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(code,kind) DO UPDATE SET requested_url=excluded.requested_url,
                downloaded_url=excluded.downloaded_url,cache_key=excluded.cache_key,mime=excluded.mime,status=excluded.status,
                error=excluded.error,attempted_at=excluded.attempted_at''',
                (code,kind,requested_url,downloaded_url,cache_key,mime,'failed' if error else 'complete',error,time.time()))
        if connection is not None:write(connection)
        else:
            with self.connect() as con:write(con)

    def image_codes(self,actor_id: int) -> list[str]:
        with self.connect() as con:
            return [row[0] for row in con.execute('SELECT code FROM identity_works WHERE actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?) ORDER BY code',(actor_id,))]

    def save_lookup(self,lookup_id: str,code: str,cache_key: str,payload: dict):
        import time
        with self.connect() as con:
            con.execute('INSERT INTO code_lookups(id,code,cache_key,payload,created_at) VALUES(?,?,?,?,?)',
                        (lookup_id,code,cache_key,json.dumps(payload,ensure_ascii=False),time.time()))

    def get_lookup(self,lookup_id: str) -> dict | None:
        with self.connect() as con:
            row=con.execute('SELECT payload FROM code_lookups WHERE id=?',(lookup_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def cached_lookup(self,code: str,cache_key: str) -> dict | None:
        import time
        with self.connect() as con:
            row=con.execute('SELECT payload FROM code_lookups WHERE code=? AND cache_key=? AND created_at>? ORDER BY created_at DESC LIMIT 1',
                            (code,cache_key,time.time()-21600)).fetchone()
            return json.loads(row[0]) if row else None
