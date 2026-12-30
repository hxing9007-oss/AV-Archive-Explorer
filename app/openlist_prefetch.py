"""Bounded, validator-checked startup data for videos already linked to local works."""
import asyncio
import hashlib
import json
import re
import shutil
from uuid import uuid4
from threading import RLock

from fastapi import HTTPException

from .openlist_auth import atomic_write

MIB = 1024 * 1024
TAIL_BYTES = 4 * MIB
CHUNK_BYTES = 4 * MIB
CACHE_NAME = re.compile(r'([a-f0-9]{32})\.(?:prefix|tail)(?:\.[a-f0-9]{32}\.stale)?\Z')
CODE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z')


def index_in_prefix(data):
    """Recognize a complete top-level MP4 moov box, without scanning inside media payloads."""
    offset = 0
    while offset + 8 <= len(data):
        size = int.from_bytes(data[offset:offset+4], 'big')
        kind = data[offset+4:offset+8]
        header = 8
        if size == 1 and offset + 16 <= len(data):
            size = int.from_bytes(data[offset+8:offset+16], 'big')
            header = 16
        if size < header or offset + size > len(data):
            return False
        if kind == b'moov':
            return True
        offset += size
    return False


class StartupFiles:
    def __init__(self,service,limit):
        self.service=service
        self.db=service.db
        self.root=self.db.data_dir/'openlist-startup'
        self.limit=limit
        self.pending={}
        self.recent={}
        self.task=None
        self.active=None
        self.active_key=None
        self.busy_until=0
        self.maintenance=False
        self.generation=0
        self.disk_lock=RLock()

    def location(self,code,binding,path):
        if not CODE.fullmatch(code):
            return None
        directory=self.root/code
        if directory.resolve()!=directory.absolute():
            return None
        key=hashlib.sha256((binding+'\0'+path).encode()).hexdigest()[:32]
        return directory/(key+'.prefix')

    def read(self,target):
        if target is None or target.is_symlink():
            return None
        try:
            with self.disk_lock,target.open('rb') as file:
                tag,total=json.loads(file.readline(8192))
                data=file.read(self.limit+1)
            if isinstance(tag,str) and isinstance(total,int) and 0<len(data)<=self.limit and len(data)<total:
                return tag,total,data
        except (OSError,ValueError,TypeError):
            pass
        return None

    def inspect(self,target):
        if target is None or target.is_symlink():return None
        try:
            with self.disk_lock,target.open('rb') as file:
                tag,total=json.loads(file.readline(8192))
                position=file.tell()
                file.seek(0,2)
                length=file.tell()-position
            if isinstance(tag,str) and isinstance(total,int) and 0<length<=self.limit and length<total:
                return tag,total,length
        except (OSError,ValueError,TypeError):
            pass
        return None

    def mark_stale(self,target,expected):
        with self.disk_lock:
            current=self.inspect(target)
            if current and current[:2]==expected:
                target.rename(target.with_name(target.name+'.'+uuid4().hex+'.stale'))

    def save(self,code,record,target,tag,total,body,generation=None):
        with self.disk_lock,self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            row=con.execute("""SELECT 1 FROM openlist_videos WHERE code=? AND binding=? AND path=?
                UNION ALL SELECT 1 FROM openlist_scan_files WHERE code=? AND id=? AND path=? AND available=1""",
                (code,record['binding'],record['path'])*2).fetchone()
            if (not row or not target or self.maintenance or generation is not None and generation!=self.generation
                    or target.parent.resolve()!=target.parent.absolute() or target.is_symlink()):
                return False
            target.parent.mkdir(parents=True,exist_ok=True)
            previous=self.inspect(target)
            if previous and previous[:2]!=(tag,total):
                self.mark_stale(target,previous[:2])
            elif previous and previous[2]>=len(body):
                return True
            atomic_write(target,json.dumps([tag,total]).encode()+b'\n'+body)
            return True

    async def fetch(self,code,record,generation):
        from .openlist_video import CONTENT_RANGE,strong_etag
        from .openlist_auth import Renewal

        target=self.location(code,record['binding'],record['path'])
        if target is None:return 'skipped'
        existing=await asyncio.to_thread(self.read,target)
        tail_path=target.with_suffix('.tail')
        is_mp4=record['path'].lower().endswith(('.mp4','.m4v','.mov'))
        tail=await asyncio.to_thread(self.read,tail_path) if is_mp4 else None
        if existing and len(existing[2])>=min(self.limit,existing[1]-1) and (
                not is_mp4 or index_in_prefix(existing[2]) or tail and tail[:2]==existing[:2]
                or existing[1]<=self.limit+1):
            return 'cached'
        if shutil.disk_usage(self.db.data_dir).free<self.limit+TAIL_BYTES+16*MIB:
            raise HTTPException(507,'项目所在磁盘的可用空间不足')
        origin={'url':None,'renewal':Renewal()}
        async with self.service.client() as client:
            async def read_range(start,end):
                upstream=await self.service.open_stream(client,record['path'],f'bytes={start}-{end}',source=origin)
                try:
                    if upstream.status_code!=206 or not strong_etag(upstream):return None
                    first,last,total=map(int,CONTENT_RANGE.fullmatch(upstream.headers['content-range']).groups())
                    if start==0 and last==total-1:
                        return strong_etag(upstream),total,None
                    body=bytearray()
                    async for chunk in upstream.aiter_raw():
                        body.extend(chunk)
                        if len(body)>last-first+1:raise HTTPException(502,'缓存分段超出声明长度')
                    if len(body)!=last-first+1:raise HTTPException(502,'缓存分段传输不完整')
                    return strong_etag(upstream),total,body
                finally:
                    await upstream.aclose()

            head=bytearray(existing[2]) if existing else bytearray()
            identity=existing[:2] if existing else None
            goal=min(self.limit,identity[1]-1) if identity else self.limit
            while len(head)<goal:
                start=len(head)
                part=await read_range(start,min(goal,start+CHUNK_BYTES)-1)
                if not part:return 'skipped'
                if identity and part[:2]!=identity:
                    for file in (target,tail_path):
                        await asyncio.to_thread(self.mark_stale,file,identity)
                    return 'changed'
                identity=part[:2]
                goal=min(self.limit,identity[1]-1)
                if part[2] is None:continue
                head.extend(part[2])
                if not await asyncio.to_thread(self.save,code,record,target,*identity,bytes(head),generation):
                    return 'skipped'
                await asyncio.sleep(.05)
            if is_mp4 and identity and not index_in_prefix(head) and not (tail and tail[:2]==identity):
                total=identity[1]
                size=min(TAIL_BYTES,self.limit//2,total-self.limit-1)
                if size>0:
                    part=await read_range(total-size,total-1)
                    if part and part[:2]==identity and part[2] is not None:
                        await asyncio.to_thread(self.save,code,record,tail_path,*identity,bytes(part[2]),generation)
            return 'saved'

    def enqueue(self,code,record):
        key=(code,record['binding'])
        now=asyncio.get_running_loop().time()
        if self.maintenance or self.active_key==key or self.recent.get(key,0)>now or len(self.pending)>=32:return
        self.pending.pop(key,None)
        self.pending[key]=record
        if not self.task or self.task.done():self.task=asyncio.create_task(self.run())

    async def run(self):
        while self.pending:
            now=asyncio.get_running_loop().time()
            if self.busy_until>now:
                await asyncio.sleep(min(2,self.busy_until-now))
                continue
            key=next(reversed(self.pending))
            record=self.pending.pop(key)
            now=asyncio.get_running_loop().time()
            self.recent={item:until for item,until in self.recent.items() if until>now}
            self.active_key=key
            self.active=asyncio.create_task(self.fetch(key[0],record,self.generation))
            try:
                result=await asyncio.shield(self.active)
                self.recent[key]=now+(15 if result=='changed' else 300)
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():raise
                if not self.maintenance:self.pending.setdefault(key,record)
            except Exception as error:
                self.recent[key]=now+30
                self.service.logger.info('startup_prefetch outcome=%s',type(error).__name__)
            finally:
                self.active=None;self.active_key=None
            await asyncio.sleep(1)

    def defer(self,seconds=15):
        self.busy_until=asyncio.get_running_loop().time()+seconds
        if self.active and not self.active.done():self.active.cancel()

    def entries(self):
        if not self.root.is_dir() or self.root.resolve()!=self.root.absolute():return []
        groups={}
        for folder in self.root.iterdir():
            if not CODE.fullmatch(folder.name) or not folder.is_dir() or folder.is_symlink():continue
            for file in folder.iterdir():
                match=CACHE_NAME.fullmatch(file.name)
                if not match or not file.is_file() or file.is_symlink():continue
                row=groups.setdefault((folder.name,match[1]),{'code':folder.name,'id':match[1],'bytes':0,'stale_bytes':0})
                try:size=file.stat().st_size
                except FileNotFoundError:continue
                row['bytes']+=size
                if file.suffix=='.stale':row['stale_bytes']+=size
        return sorted(groups.values(),key=lambda row:(row['code'],row['id']))

    def remove(self,code=None,key=None):
        with self.disk_lock:
            if not self.root.is_dir() or self.root.resolve()!=self.root.absolute():return 0
            count=0
            folders=self.root.iterdir() if code is None else (self.root/code,)
            for folder in folders:
                if not CODE.fullmatch(folder.name) or not folder.is_dir() or folder.resolve()!=folder.absolute():continue
                for file in folder.iterdir():
                    match=CACHE_NAME.fullmatch(file.name)
                    if match and (key is None or match[1]==key) and file.is_file() and not file.is_symlink():
                        file.unlink(missing_ok=True);count+=1
            return count

    async def clear(self,code=None,key=None):
        if self.maintenance:raise HTTPException(409,'正在清理视频缓存')
        self.maintenance=True
        self.generation+=1
        try:
            self.pending.clear()
            self.recent.clear()
            self.service.startup_cache.clear()
            active=self.active
            if active:
                active.cancel()
                await asyncio.gather(active,return_exceptions=True)
            return await asyncio.to_thread(self.remove,code,key)
        finally:
            self.maintenance=False

    async def close(self):
        self.maintenance=True
        tasks=[task for task in (self.task,self.active) if task]
        for task in tasks:task.cancel()
        if tasks:await asyncio.gather(*tasks,return_exceptions=True)
