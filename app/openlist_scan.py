"""Index the metadata of videos under a user-selected OpenList directory."""
from __future__ import annotations

import asyncio
import json
import logging
import posixpath
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date
from unicodedata import normalize
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .openlist_auth import atomic_write

logger = logging.getLogger(__name__)
PAGE_SIZE = 100
REQUEST_INTERVAL = 1.0
VIDEO_MARKERS = {'AVC','DIVX','FHD','HD','HDR','HEVC','UHD','XVID'}
ATTACHED_DATE = re.compile(
    r'(?<![A-Z0-9])(?P<year>(?:19|20)\d{2}|\d{2})(?P<sep>[._-])'
    r'(?P<month>\d{1,2})(?P=sep)(?P<day>\d{1,2})(?=[A-Z])'
)
CODE = re.compile(
    r'(?<![A-Z0-9])(?:FC2[-_. ]*(?:PPV[-_. ]*)?(?P<fc2>\d{5,9})'
    r'|(?P<prefix>[A-Z]{2,10})[-_. ]*(?P<number>\d{3,5}))(?!\d)'
    r'(?=$|[^A-Z0-9]|(?:U|UC|C|CH|HD|FHD|UHD)(?=$|[^A-Z0-9]))'
)
EMBEDDED_CODE = re.compile(r'([A-Z]+)[-_. ]*([0-9]+)')
EMBEDDED_FC2 = re.compile(r'FC2[-_. ]*(?:PPV[-_. ]*)?([0-9]{5,})')


def code_keys(value):
    stem = normalize('NFKC', value).upper()
    def date_boundary(match):
        year,month,day=map(int,(match['year'],match['month'],match['day']))
        try:
            date(year+2000 if year<100 else year,month,day)
        except ValueError:
            return match[0]
        return ' '

    stem=ATTACHED_DATE.sub(date_boundary,stem)
    return list(dict.fromkeys(
        'FC2-PPV-'+match['fc2'] if match['fc2'] else match['prefix']+'-'+match['number']
        for match in CODE.finditer(stem) if match['prefix'] not in VIDEO_MARKERS
    ))


def match_file(name, works):
    stem=normalize('NFKC',posixpath.splitext(name)[0]).upper()
    hits=[]

    def add_matches(start,prefix,number,minimum,maximum):
        for length in range(min(len(number),maximum),minimum-1,-1):
            key=prefix+'-'+number[:length]
            if key in works:
                # At the same position, prefer the more specific known code.
                hits.append((start,-len(key),key))
                break

    for match in EMBEDDED_CODE.finditer(stem):
        letters,number=match.groups()
        for length in range(2,min(len(letters),10)+1):
            add_matches(match.end(1)-length,letters[-length:],number,3,5)
    for match in EMBEDDED_FC2.finditer(stem):
        add_matches(match.start(),'FC2-PPV',match[1],5,9)

    candidates=list(dict.fromkeys(code for _,_,key in sorted(hits)
                                  for code in sorted(works[key],key=lambda code:(code!=key,code))))
    if candidates:
        return 'matched',candidates[0],candidates,'文件名包含本地作品番号'
    keys=code_keys(stem)
    if not keys:
        return 'pending', None, candidates, '文件名未识别出明确番号'
    return 'unmatched', None, candidates, '作品库未收录番号 '+keys[0]


def install_scan_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS openlist_scan_files (
        id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, remote_id TEXT NOT NULL DEFAULT '',
        parent TEXT NOT NULL, size INTEGER, modified TEXT NOT NULL DEFAULT '',
        code TEXT REFERENCES works(code) ON DELETE SET NULL,
        match_state TEXT NOT NULL, candidates TEXT NOT NULL, reason TEXT NOT NULL,
        reviewed INTEGER NOT NULL DEFAULT 0, available INTEGER NOT NULL DEFAULT 1, seen_run TEXT NOT NULL,
        position REAL NOT NULL DEFAULT 0, duration REAL NOT NULL DEFAULT 0
    )""")
    con.execute('CREATE INDEX IF NOT EXISTS openlist_scan_by_work ON openlist_scan_files(code,available)')
    con.execute("CREATE INDEX IF NOT EXISTS openlist_scan_by_remote ON openlist_scan_files(remote_id) WHERE remote_id<>''")


@dataclass
class ScanJob:
    root: str
    mode: str
    id: str = field(default_factory=lambda:uuid4().hex)
    state: str = 'running'
    pages: int = 0
    files: int = 0
    changed: int = 0
    missing: int = 0
    queue: deque = field(default_factory=deque)
    failed: dict = field(default_factory=dict)
    discovered: set = field(default_factory=set)
    current: str = ''

    def snapshot(self):
        return {key:getattr(self,key) for key in ('id','root','mode','state','pages','files','changed','missing','current')} | {
            'remaining':len(self.queue),'error_count':len(self.failed),
            'errors':[{'path':path,'message':message} for (path,_),message in list(self.failed.items())[:15]]
        }


class OpenListScan:
    def __init__(self, service):
        self.service = service
        self.db = service.db
        self.settings_path = self.db.data_dir / 'openlist-scan.local.json'
        self.job = None
        self.task = None
        self.last_request = 0.0

    def default_directory(self):
        try:
            data = json.loads(self.settings_path.read_text(encoding='utf-8'))
            return data['directory'] if isinstance(data['directory'],str) else None
        except (OSError,ValueError,KeyError,TypeError):
            return None

    def save_directory(self,path):
        try:
            atomic_write(self.settings_path,json.dumps({'directory':path},ensure_ascii=False).encode('utf-8'))
        except OSError as error:
            raise HTTPException(500,'默认云盘目录未能保存到本地') from error
        return path

    def start(self, root, mode):
        if self.task and not self.task.done():
            raise HTTPException(409,'已有云盘扫描任务正在执行')
        job = self.job = ScanJob(root,mode)
        job.queue.append((root,1))
        job.discovered.add(root)
        self.task = asyncio.create_task(self.run(job))
        return job.snapshot()

    def control(self,action):
        job=self.job
        if not job:
            raise HTTPException(404,'当前没有云盘扫描任务')
        if action=='pause' and job.state=='running':
            job.state='paused'
        elif action=='resume' and job.state=='paused':
            job.state='running'
        elif action=='cancel' and job.state in {'running','paused'}:
            job.state='cancelled'
            self.task.cancel()
        elif action=='retry' and job.state=='partial':
            job.queue.extendleft(reversed(job.failed))
            job.failed.clear()
            job.state='running'
            self.task=asyncio.create_task(self.run(job))
        else:
            raise HTTPException(409,'当前任务状态不能执行该操作')
        return job.snapshot()

    async def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)

    async def write(self, operation, *args):
        write=asyncio.create_task(asyncio.to_thread(operation,*args))
        try:
            return await asyncio.shield(write)
        except asyncio.CancelledError:
            await asyncio.gather(write,return_exceptions=True)
            raise

    def works(self):
        works=defaultdict(list)
        with self.db.connect() as con:
            for (code,) in con.execute('SELECT code FROM works'):
                keys=code_keys(code)
                if len(keys)==1:
                    works[keys[0]].append(code)
        return works

    def save_page(self,job,directory,entries,works):
        from .openlist_video import is_video

        folders=[]
        changed=files=0
        with self.db.connect() as con:
            for item in entries:
                name=item.get('name') if isinstance(item,dict) else None
                if (not isinstance(name,str) or not name or name in {'.','..'}
                        or any(c in name for c in '/\\') or any(ord(c)<32 for c in name)):
                    continue
                path=directory.rstrip('/')+'/'+name
                if len(path)>4096:
                    raise HTTPException(502,'OpenList 返回了超过支持长度的文件路径')
                if item.get('is_dir'):
                    folders.append(path)
                    continue
                if not is_video(name):
                    continue
                files+=1
                remote=item.get('id')
                remote=str(remote) if isinstance(remote,(str,int)) and not isinstance(remote,bool) else ''
                size=item.get('size')
                size=size if isinstance(size,int) and 0<=size<2**63 else None
                modified=str(item.get('modified') or item.get('updated_at') or '')
                old=con.execute('SELECT * FROM openlist_scan_files WHERE path=?',(path,)).fetchone()
                if old and old['remote_id'] and remote and old['remote_id']!=remote:
                    # A different remote file now occupies this path.
                    con.execute('DELETE FROM openlist_scan_files WHERE id=?',(old['id'],))
                    old=None
                if not old and remote:
                    prefix=job.root.rstrip('/')+'/'
                    same=con.execute("""SELECT * FROM openlist_scan_files
                        WHERE remote_id=? AND substr(path,1,?)=? LIMIT 2""",(remote,len(prefix),prefix)).fetchall()
                    if (len(same)==1 and same[0]['seen_run']!=job.id
                            and same[0]['path'].split('/')[1]==path.split('/')[1]
                            and (size is None or same[0]['size'] is None or size==same[0]['size'])):
                        old=same[0]
                state,code,candidates,reason=match_file(name,works)
                if old and old['reviewed'] and old['code']:
                    state,code,candidates,reason='matched',old['code'],[old['code']],'用户已确认'
                if old and (old['path'],old['size'],old['modified'],old['code'],old['match_state'],old['available'],
                            old['remote_id'],old['candidates'],old['reason'])==(
                            path,size,modified,code,state,1,remote,json.dumps(candidates,ensure_ascii=False),reason):
                    con.execute('UPDATE openlist_scan_files SET seen_run=? WHERE id=?',(job.id,old['id']))
                    continue
                changed+=1
                con.execute("""INSERT INTO openlist_scan_files
                    (id,path,remote_id,parent,size,modified,code,match_state,candidates,reason,seen_run)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                    path=excluded.path, remote_id=excluded.remote_id, parent=excluded.parent, size=excluded.size,
                    modified=excluded.modified, code=excluded.code, match_state=excluded.match_state,
                    candidates=excluded.candidates, reason=excluded.reason, seen_run=excluded.seen_run, available=1""",
                    (old['id'] if old else uuid4().hex,path,remote,directory,size,modified,code,state,
                     json.dumps(candidates,ensure_ascii=False),reason,job.id))
        return folders,files,changed

    def mark_missing(self,job):
        prefix=job.root.rstrip('/')+'/'
        with self.db.connect() as con:
            return con.execute("""UPDATE openlist_scan_files SET available=0
                WHERE available=1 AND seen_run<>? AND substr(path,1,?)=?""",(job.id,len(prefix),prefix)).rowcount

    async def run(self,job):
        try:
            works=await asyncio.to_thread(self.works)
            async with self.service.client() as client:
                while job.queue:
                    while job.state=='paused':
                        await asyncio.sleep(.2)
                    directory,page=job.queue.popleft()
                    job.current=directory
                    try:
                        loop=asyncio.get_running_loop()
                        await asyncio.sleep(max(0,REQUEST_INTERVAL-(loop.time()-self.last_request)))
                        while job.state=='paused':
                            await asyncio.sleep(.2)
                        self.last_request=loop.time()
                        data=await self.service.metadata(client,'list',{
                            'path':directory,'page':page,'per_page':PAGE_SIZE,
                            'refresh':job.mode in {'incremental','sync'} and page==1,
                        })
                        entries=data.get('content')
                        total=data.get('total')
                        if entries is None and total==0:
                            entries=[]
                        if not isinstance(entries,list) or not isinstance(total,int) or total<0:
                            raise HTTPException(502,'OpenList 返回的目录分页格式无效')
                        if not entries and total>(page-1)*PAGE_SIZE:
                            raise HTTPException(502,'OpenList 分页不完整，请重试此目录')
                        folders,files,changed=await self.write(self.save_page,job,directory,entries,works)
                    except HTTPException as error:
                        job.failed[(directory,page)]=error.detail
                        if error.status_code in {401,403,429,503,504}:
                            break
                        continue
                    except Exception:
                        logger.exception('OpenList catalog page could not be indexed')
                        job.failed[(directory,page)]='目录元数据或本地索引写入失败'
                        continue
                    job.pages+=1
                    job.files+=files
                    job.changed+=changed
                    if page*PAGE_SIZE<total:
                        job.queue.appendleft((directory,page+1))
                    for folder in folders:
                        if folder not in job.discovered:
                            job.discovered.add(folder)
                            job.queue.append((folder,1))
            if job.failed:
                job.state='partial'
            else:
                job.missing=await self.write(self.mark_missing,job)
                job.state='completed'
        except asyncio.CancelledError:
            job.state='cancelled'
            raise
        except Exception:
            logger.exception('OpenList catalog job could not finish')
            job.failed[(job.current or job.root,1)]='扫描初始化或本地索引处理失败'
            job.state='partial'

    def results(self,state,page,root):
        prefix=root.rstrip('/')+'/'
        where='substr(path,1,?)=?'
        values=(len(prefix),prefix)
        status="CASE WHEN available=0 THEN 'missing' WHEN code IS NULL AND match_state='matched' THEN 'unmatched' ELSE match_state END"
        with self.db.connect() as con:
            counts={row[0]:row[1] for row in con.execute(f'SELECT {status},count(*) FROM openlist_scan_files WHERE {where} GROUP BY 1',values)}
            if state!='all':
                where+=f' AND ({status})=?'
                values+= (state,)
            total=sum(counts.values()) if state=='all' else counts.get(state,0)
            rows=con.execute(f"""SELECT id,path,remote_id,size,modified,code,{status} AS state,candidates,reason
                FROM openlist_scan_files WHERE {where} ORDER BY path LIMIT 50 OFFSET ?""",(*values,(page-1)*50)).fetchall()
        return {'counts':counts,'total':total,'next':page*50<total,
                'items':[{**dict(row),'candidates':json.loads(row['candidates'])} for row in rows]}

    def unbound_works(self,keyword,page,root=None):
        page_size=30
        where="""NOT EXISTS (SELECT 1 FROM openlist_videos AS manual WHERE manual.code=w.code)
            AND NOT EXISTS (SELECT 1 FROM openlist_scan_files AS scanned WHERE scanned.code=w.code AND scanned.available=1)"""
        params=()
        if root is not None:
            prefix=root.rstrip('/')+'/'
            where+=""" AND w.code IN (
                SELECT code FROM openlist_scan_files WHERE substr(path,1,?)=? AND code IS NOT NULL
                UNION
                SELECT candidate.value FROM openlist_scan_files AS scoped,
                    json_each(CASE WHEN json_valid(scoped.candidates) THEN scoped.candidates ELSE '[]' END) AS candidate
                WHERE substr(scoped.path,1,?)=?
            )"""
            params=(len(prefix),prefix)*2
        if keyword:
            where+=""" AND (instr(lower(w.code),lower(?))>0 OR instr(lower(w.title),lower(?))>0
                OR instr(lower(w.title_zh),lower(?))>0 OR instr(lower(w.title_ja),lower(?))>0)"""
            params+=(keyword,)*4
        with self.db.connect() as con:
            total=con.execute('SELECT count(*) FROM works AS w WHERE '+where,params).fetchone()[0]
            rows=con.execute('SELECT w.code,w.title,w.title_zh,w.title_ja FROM works AS w WHERE '+where+
                ' ORDER BY w.code LIMIT ? OFFSET ?',(*params,page_size,(page-1)*page_size)).fetchall()
        return {'items':[dict(row) for row in rows],'total':total,'next':page*page_size<total}

    def confirm(self,identity,code):
        with self.db.connect() as con:
            if not con.execute('SELECT 1 FROM works WHERE code=?',(code,)).fetchone():
                raise HTTPException(404,'作品库中没有该番号')
            changed=con.execute("""UPDATE openlist_scan_files SET code=?,match_state='matched',reviewed=1,
                candidates=?,reason='用户已确认' WHERE id=? AND available=1""",
                (code,json.dumps([code],ensure_ascii=False),identity)).rowcount
            if not changed:
                raise HTTPException(404,'云盘文件已失效，请先重新扫描')


class DirectoryInput(BaseModel):
    path: str=Field(min_length=1,max_length=4096)


class ScanInput(DirectoryInput):
    mode: str=Field(default='sync',pattern='^(full|incremental|sync)$')


class MatchConfirmation(BaseModel):
    code: str=Field(min_length=1,max_length=120)


def install_scan_routes(app,local_request,clean_path):
    router=APIRouter(prefix='/api/studio/openlist-scan',dependencies=[Depends(local_request)])
    def index():
        return app.state.openlist_video.scan

    @router.get('/directory')
    def default_directory():
        return {'directory':index().default_directory()}

    @router.post('/directory')
    def save_directory(data:DirectoryInput):
        return {'directory':index().save_directory(clean_path(data.path))}

    @router.get('/folders')
    async def folders(path:str='/',page:int=1):
        if len(path)>4096 or not 1<=page<=10000:
            raise HTTPException(422,'目录或页码超出限制')
        directory=clean_path(path)
        result=await app.state.openlist_video.list('',directory,'',page)
        return {**result,'items':[item for item in result['items'] if item['directory']]}

    @router.get('/task')
    async def task():
        job=index().job
        return {'task':job.snapshot() if job else None}

    @router.post('/task')
    async def begin(data:ScanInput):
        return index().start(clean_path(data.path),data.mode)

    @router.post('/task/{action}')
    async def control(action:str):
        return index().control(action)

    @router.get('/results')
    def results(state:str='all',page:int=1,path:str='/'):
        if state not in {'all','matched','pending','unmatched','missing'} or not 1<=page<=10000 or len(path)>4096:
            raise HTTPException(422,'结果筛选参数无效')
        return index().results(state,page,clean_path(path))

    @router.get('/unbound-works')
    def unbound_works(q:str='',page:int=1,path:str|None=None):
        if len(q)>200 or not 1<=page<=10000 or path is not None and len(path)>4096:
            raise HTTPException(422,'搜索或页码超出限制')
        return index().unbound_works(q.strip(),page,clean_path(path) if path is not None else None)

    @router.post('/results/{identity}')
    def confirm(identity:str,data:MatchConfirmation):
        code=app.state.catalog.require_code(data.code.strip())
        index().confirm(identity,code)
        return {'code':code}

    app.include_router(router)
