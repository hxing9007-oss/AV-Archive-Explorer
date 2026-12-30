"""Private OpenList playback over the local proxy, with per-work resume state."""
from __future__ import annotations

import logging
import mimetypes
import posixpath
import re
import time
from collections import OrderedDict
from logging.handlers import RotatingFileHandler
from unicodedata import normalize
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4

import anyio
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, FiniteFloat
from .openlist_auth import OpenListAuth,Renewal,sms_required
from .openlist_scan import OpenListScan,code_keys,install_scan_routes,install_scan_schema,match_file
from .openlist_prefetch import CODE,StartupFiles

OPENLIST='http://127.0.0.1:5244'
LOCAL_HOSTS={'127.0.0.1','localhost','::1'}
VIDEO_EXTENSIONS={'.mp4','.m4v','.webm','.mkv','.mov','.avi','.ts','.ogv'}
BYTE_RANGE=re.compile(r'bytes=(?:\d{1,19}-\d{0,19}|-\d{1,19})\Z')
CONTENT_RANGE=re.compile(r'bytes (\d+)-(\d+)/(\d+)\Z')
OPEN_RANGE=re.compile(r'bytes=(\d{1,19})-\Z')
SEGMENT_BYTES=1024*1024
FIRST_BYTE_TIMEOUT=10
STARTUP_CACHE_BYTES=32*1024*1024
STARTUP_CACHE_ENTRIES=2


def strong_etag(response):
    tag=response.headers.get('etag','').strip()
    return tag if tag.startswith('"') and tag.endswith('"') and len(tag)>2 else ''


class VideoRelayError(HTTPException):
    def __init__(self,status,message,phase,allow_bounded=False):
        super().__init__(status,message)
        self.phase=phase
        self.allow_bounded=allow_bounded


async def first_payload(upstream):
    reader=upstream.aiter_raw()
    try:
        with anyio.fail_after(FIRST_BYTE_TIMEOUT):
            first=await anext(reader)
    except (TimeoutError,httpx.TimeoutException):
        raise VideoRelayError(504,'已连接 OpenList，但等待视频首字节超时','first-byte',True) from None
    except (StopAsyncIteration,httpx.HTTPError):
        raise VideoRelayError(502,'OpenList 在返回视频数据前已中断连接','first-byte',True) from None
    return reader,first

class _PrivateProxyLogs(logging.Filter):
    def filter(self,record):
        return OPENLIST+'/p/' not in record.getMessage()


logging.getLogger('httpx').addFilter(_PrivateProxyLogs())


def install_schema(db,backup):
    with db.connect() as con:
        tables={row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('openlist_videos','openlist_scan_files')")}
    if len(tables)==2:return
    backup('before-openlist-video-v1' if 'openlist_videos' not in tables else 'before-openlist-scan-v1')
    with db.connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS openlist_videos (
            code TEXT PRIMARY KEY REFERENCES works(code) ON DELETE CASCADE,
            path TEXT NOT NULL, binding TEXT NOT NULL,
            position REAL NOT NULL DEFAULT 0, duration REAL NOT NULL DEFAULT 0
        )""")
        install_scan_schema(con)


def clean_path(value):
    if not value.startswith('/') or '\\' in value or any(ord(c)<32 for c in value):
        raise HTTPException(422,'请输入 OpenList 内以 / 开头的文件路径')
    segments=[segment for segment in value.split('/') if segment]
    if any(segment in {'.','..'} for segment in segments):
        raise HTTPException(422,'OpenList 路径不能包含 . 或 ..')
    return '/'+ '/'.join(segments)


def is_video(path):
    return posixpath.splitext(path)[1].lower() in VIDEO_EXTENSIONS


def filename_match(code,name):
    keys=code_keys(code)
    return len(keys)==1 and match_file(name,{keys[0]:[code]})[1]==code


def filename_search_key(value):
    return ''.join(c for c in normalize('NFKC',value).casefold() if c.isalnum())


def proxy_url(value):
    try:
        url=urlsplit(value)
        local=not url.netloc and not url.scheme or (
            url.scheme=='http' and url.hostname in LOCAL_HOSTS and url.port==5244 and not url.username and not url.password)
        prefix,_,rest=unquote(url.path).partition('/p/')
        if not local or prefix or not rest or url.fragment or not url.path.startswith('/p/'):
            raise ValueError
        clean_path('/'+rest)
        return OPENLIST+url.path+('?' + url.query if url.query else '')
    except (ValueError,TypeError,AttributeError,HTTPException):
        raise HTTPException(502,'OpenList 没有返回本机代理地址。请将该挂载设为 Web 代理和本机代理后重试') from None


class OpenListVideo:
    def __init__(self,db,transport=None):
        self.db=db
        self.transport=transport
        self.auth=OpenListAuth(db.data_dir)
        self.playback_errors=OrderedDict()
        self.playback_activity=OrderedDict()
        self.startup_cache=OrderedDict()
        self.startup_writers=set()
        self.startup_files=StartupFiles(self,STARTUP_CACHE_BYTES)
        self.scan=OpenListScan(self)
        log_path=(db.data_dir/'logs/openlist-playback.log').resolve()
        self.logger=logging.getLogger('openlist.playback.'+str(log_path))
        if transport is None and not self.logger.handlers:
            try:
                log_path.parent.mkdir(parents=True,exist_ok=True)
                handler=RotatingFileHandler(log_path,maxBytes=1_000_000,backupCount=2,encoding='utf-8')
                handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
                self.logger.addHandler(handler)
                self.logger.setLevel(logging.INFO)
                self.logger.propagate=False
            except OSError:
                self.logger.warning('Unable to create local OpenList playback log')

    def activity(self,session,received=0,phase=None):
        if not session:return {}
        if received:self.startup_files.defer()
        state=self.playback_activity.setdefault(session,{'bytes':0,'phase':'metadata'})
        state['bytes']+=received
        if phase:state['phase']=phase
        self.playback_activity.move_to_end(session)
        if len(self.playback_activity)>128:self.playback_activity.popitem(last=False)
        return state

    def cache_startup(self,key,tag,total,data):
        existing=self.startup_cache.get(key)
        if data and (existing is None or existing[:2]!=(tag,total) or len(existing[2])<len(data)):
            self.startup_cache[key]=(tag,total,bytes(data))
            self.startup_cache.move_to_end(key)
            while len(self.startup_cache)>STARTUP_CACHE_ENTRIES:self.startup_cache.popitem(last=False)

    def record_error(self,session,error):
        if session:
            self.playback_errors[session]={'status':error.status_code,'message':error.detail,
                                           'phase':getattr(error,'phase','metadata')}
            self.playback_errors.move_to_end(session)
            if len(self.playback_errors)>128:self.playback_errors.popitem(last=False)

    def client(self):
        return httpx.AsyncClient(transport=self.transport,base_url=OPENLIST,trust_env=False,follow_redirects=False,
                                 timeout=httpx.Timeout(45,connect=3))

    async def metadata(self,client,operation,payload,renewal=None):
        status,message,data=await self.auth.authenticated(client,'POST','/api/fs/'+operation,payload,renewal)
        if sms_required(message):raise HTTPException(403,'迅雷账号需要短信验证，请在 OpenList 的迅雷挂载或迅雷官方客户端完成人工验证')
        if status==403 or 'permission denied' in message:raise HTTPException(403,'云盘文件或目录无读取权限，请检查 OpenList 账号和目录密码')
        if status==429:raise HTTPException(429,'OpenList 请求过于频繁，请稍后重试')
        if operation=='search' and ('not available' in message or 'unavailable' in message or 'index not' in message):
            raise HTTPException(503,'OpenList 搜索索引不可用。可浏览目录，再用「查找当前目录」筛选文件。')
        if status==404 or 'object not found' in message or 'file not found' in message:
            raise HTTPException(404,'OpenList 找不到该文件或目录，请重新选择')
        if status!=200:
            if operation=='search':raise HTTPException(502,'OpenList 搜索不可用，请检查索引，或浏览目录、手动填写路径')
            raise HTTPException(502,'OpenList 无法读取该文件或目录，请检查挂载状态与访问权限')
        if not isinstance(data,dict):raise HTTPException(502,'OpenList 未返回文件资料')
        return data

    async def check_connection(self):
        async with self.client() as client:return await self.auth.check(client)

    async def list(self,code,path,keyword,page,directory_only=False,refresh=False):
        search=bool(keyword) and not directory_only
        local_key=filename_search_key(keyword) if directory_only else ''
        target={'parent':path,'keywords':keyword,'scope':2} if search else {'path':path,'refresh':refresh}
        async with self.client() as client:
            data=await self.metadata(client,'search' if search else 'list',
                {**target,'page':page,'per_page':50})
        items=[]
        for entry in data.get('content') or []:
            name=entry.get('name','')
            directory=bool(entry.get('is_dir'))
            if not name or '/' in name or '\\' in name or (not directory and not is_video(name)):continue
            if not directory and local_key and local_key not in filename_search_key(name):continue
            full=clean_path((entry.get('parent') or path).rstrip('/')+'/'+name)
            items.append({'name':name,'path':full,'directory':directory,'match':not directory and filename_match(code,name)})
        items.sort(key=lambda item:(not item['directory'],not item['match']))
        return {'items':items,'path':path,'parent':posixpath.dirname(path) if path!='/' else None,
                'next':page*50<(data.get('total') or 0)}

    async def file(self,client,path,renewal=None):
        if not is_video(path):raise HTTPException(422,'请选择视频文件')
        info=await self.metadata(client,'get',{'path':path},renewal)
        if info.get('is_dir'):raise HTTPException(422,'请选择视频文件，不能关联文件夹')
        return proxy_url(info.get('raw_url') or '')

    def videos(self,code):
        with self.db.connect() as con:
            manual=con.execute("""SELECT path,binding,position,duration,'manual' AS source
                FROM openlist_videos WHERE code=?""",(code,)).fetchone()
            automatic=con.execute("""SELECT path,id AS binding,position,duration,
                CASE reviewed WHEN 1 THEN 'confirmed' ELSE 'automatic' END AS source
                FROM openlist_scan_files WHERE code=? AND available=1 ORDER BY rowid""",(code,)).fetchall()
        return ([dict(manual)] if manual else [])+[dict(row) for row in automatic if not manual or row['path']!=manual['path']]

    def binding(self,code,identity=None):
        rows=self.videos(code)
        if identity is None:return rows[0] if rows else None
        result=next((row for row in rows if row['binding']==identity),None)
        if result is None:
            raise HTTPException(409,'关联已发生变化，请重新打开播放器')
        return result

    async def bind(self,code,path):
        async with self.client() as client:await self.file(client,path)
        with self.db.connect() as con:
            con.execute("""INSERT INTO openlist_videos(code,path,binding) VALUES(?,?,?)
                ON CONFLICT(code) DO UPDATE SET path=excluded.path,binding=excluded.binding,position=0,duration=0
                WHERE openlist_videos.path<>excluded.path""",(code,path,uuid4().hex))
        return self.binding(code)

    async def open_stream(self,client,path,range_value,method='GET',source=None):
        if range_value and not BYTE_RANGE.fullmatch(range_value):
            raise HTTPException(416,'仅支持一个 HTTP 字节范围')
        # The proxy URL carries OpenList's own signature. Keep the API token
        # out of media requests because a proxy driver may forward headers.
        headers={'Accept-Encoding':'identity'}
        if range_value:headers['Range']=range_value
        if source is None:source={'url':None,'renewal':Renewal()}
        for attempt in range(2):
            if not source['url']:source['url']=await self.file(client,path,source['renewal'])
            try:
                request=client.build_request(method,source['url'],headers=headers,timeout=httpx.Timeout(12,connect=3))
                upstream=await client.send(request,stream=True)
            except httpx.ConnectTimeout:
                raise VideoRelayError(504,'连接 OpenList 本机代理超时','connect') from None
            except httpx.ConnectError:
                raise VideoRelayError(503,'无法连接 OpenList 本机代理','connect') from None
            except httpx.TimeoutException:
                raise VideoRelayError(504,'OpenList 未及时返回视频响应头','headers',True) from None
            except httpx.HTTPError:
                raise VideoRelayError(502,'OpenList 视频连接在发送响应头前中断','headers',True) from None
            source['proxy_status']=upstream.status_code
            details=''
            if upstream.status_code>=400 and upstream.status_code!=416:
                try:
                    async for chunk in upstream.aiter_bytes(chunk_size=8192):
                        details=chunk.decode('utf-8',errors='replace')
                        break
                except httpx.HTTPError:
                    pass
                if sms_required(details):
                    await upstream.aclose()
                    raise HTTPException(403,'迅雷账号需要短信验证，请在 OpenList 的迅雷挂载或迅雷官方客户端完成人工验证')
            if attempt==0 and upstream.status_code in {401,403,410,500,502,503,504}:
                await upstream.aclose()
                source['url']=None
                continue
            break
        status=upstream.status_code
        reason=''
        if 300<=status<400:reason=f'OpenList 代理返回 HTTP {status} 跳转，请检查挂载的本机代理设置'
        elif status in {401,403,410}:reason='重新获取代理地址后仍无法读取。请检查云盘读取权限或 OpenList 挂载状态'
        elif status==404:reason='云盘视频不存在，请重新关联'
        elif status in {500,502,503,504}:reason=f'OpenList 本机代理返回 HTTP {status}，更新地址后仍未恢复，请稍后重试'
        elif status==204:reason='OpenList 本机代理返回 HTTP 204，未提供视频数据'
        elif status not in {200,206,416}:reason=f'OpenList 无法读取视频（上游 HTTP {status}）'
        elif status!=416 and ('html' in upstream.headers.get('content-type','').lower()
                             or 'json' in upstream.headers.get('content-type','').lower()):
            reason='OpenList 返回了网页或错误消息，未提供视频内容'
        elif status!=416 and upstream.headers.get('content-encoding','identity').lower()!='identity':
            reason='OpenList 返回了压缩响应，无法安全转发视频字节范围'
        elif status==206:
            accepted=CONTENT_RANGE.fullmatch(upstream.headers.get('content-range',''))
            if accepted:
                first,last,total=map(int,accepted.groups())
                start,end=range_value[6:].split('-',1) if range_value else ('','')
                expected_first=int(start) if start else max(0,total-int(end)) if end else 0
                expected_last=min(int(end),total-1) if start and end else total-1
                length=upstream.headers.get('content-length')
                if ((first,last)!=(expected_first,expected_last) or not first<=last<total
                        or length is not None and (not length.isdecimal() or int(length)!=last-first+1)):
                    accepted=None
            if not accepted:reason='OpenList 返回的 Content-Range 与请求的视频分段不一致'
        elif range_value and status==200:reason='OpenList 未响应 Range 请求，请检查本机代理的快进支持'
        if reason:
            await upstream.aclose()
            raise VideoRelayError(status if status in {403,404} else 502,reason,
                                  'redirect' if 300<=status<400 else 'proxy-response',
                                  status in {500,502,503,504})
        return upstream


class Association(BaseModel):
    path: str=Field(min_length=1,max_length=4096)
    confirmed: bool=False


class CloudProgress(BaseModel):
    binding: str=Field(pattern='^[a-f0-9]{32}$')
    position: FiniteFloat=Field(ge=0)
    duration: FiniteFloat=Field(ge=0)


class PlaybackReport(BaseModel):
    binding: str=Field(pattern='^[a-f0-9]{32}$')
    session: str=Field(pattern='^[a-f0-9]{32}$')
    phase: str=Field(pattern='^(decode|unsupported|player-interrupted|player-stall|metadata-parse)$')


def local_request(request: Request):
    if request.url.hostname not in LOCAL_HOSTS or request.headers.get('sec-fetch-site') in {'cross-site','same-site'}:
        raise HTTPException(403,'云盘视频仅供本机应用访问')
    origin=request.headers.get('origin')
    if origin and origin!=str(request.base_url).rstrip('/'):
        raise HTTPException(403,'云盘视频仅供本机应用访问')


def install_openlist_routes(app):
    router=APIRouter(prefix='/api/library/works/{code}/openlist',dependencies=[Depends(local_request)])
    settings=APIRouter(prefix='/api/studio/openlist-auth',dependencies=[Depends(local_request)])
    cache=APIRouter(prefix='/api/studio/openlist-cache',dependencies=[Depends(local_request)])

    @cache.get('')
    def cache_state(page:int=1):
        files=app.state.openlist_video.startup_files
        rows=files.entries()
        pages=max(1,(len(rows)+49)//50)
        page=max(1,min(page,pages))
        return {'directory':str(files.root),'count':len(rows),'bytes':sum(row['bytes'] for row in rows),
                'stale_bytes':sum(row['stale_bytes'] for row in rows),'items':rows[(page-1)*50:page*50],
                'page':page,'pages':pages}

    @cache.delete('')
    async def clear_cache(confirmed:bool=False,code:str|None=None,cache_id:str|None=None):
        if not confirmed:raise HTTPException(428,'请先确认删除视频缓存')
        if code is not None or cache_id is not None:
            if not CODE.fullmatch(code or '') or not re.fullmatch(r'[a-f0-9]{32}',cache_id or ''):
                raise HTTPException(422,'视频缓存标识无效')
        return {'removed':await app.state.openlist_video.startup_files.clear(code,cache_id)}

    @settings.get('')
    def auth_status():
        return app.state.openlist_video.auth.status()

    @settings.put('')
    async def save_credentials(request:Request):
        try:
            payload=await request.json()
            username,password=payload['username'],payload['password']
            if not isinstance(username,str) or not isinstance(password,str):raise ValueError
            username=username.strip()
            if not 1<=len(username)<=128 or not 1<=len(password)<=1024:raise ValueError
        except (ValueError,KeyError,TypeError):
            raise HTTPException(422,'请输入有效的 OpenList 管理员账号和密码') from None
        service=app.state.openlist_video
        async with service.client() as client:return await service.auth.save(client,username,password)

    @settings.post('/test')
    async def test_connection():
        return await app.state.openlist_video.check_connection()

    @settings.delete('')
    async def delete_credentials():
        return await app.state.openlist_video.auth.delete()

    def work(code):
        return app.state.catalog.require_code(code)

    @router.get('')
    def binding(code:str):
        service=app.state.openlist_video
        rows=service.videos(work(code))
        return {'binding':rows[0] if rows else None,'videos':rows,'default_directory':service.scan.default_directory()}

    @router.get('/files')
    async def files(code:str,path:str='/',q:str='',page:int=1,directory_only:bool=False,refresh:bool=False):
        if len(path)>4096 or len(q)>200 or not 1<=page<=10000:raise HTTPException(422,'目录、关键词或页码超出限制')
        return await app.state.openlist_video.list(work(code),clean_path(path),q.strip(),page,directory_only,refresh)

    @router.put('')
    async def bind(code:str,data:Association):
        if not data.confirmed:raise HTTPException(428,'请选择并确认这个文件后再关联')
        code=work(code)
        service=app.state.openlist_video
        await service.bind(code,clean_path(data.path))
        rows=service.videos(code)
        return {'binding':rows[0],'videos':rows}

    @router.delete('')
    def unlink(code:str):
        identity=work(code)
        with app.state.db.connect() as con:con.execute('DELETE FROM openlist_videos WHERE code=?',(identity,))
        rows=app.state.openlist_video.videos(identity)
        return {'binding':rows[0] if rows else None,'videos':rows}

    @router.post('/play')
    async def play(code:str,binding:str|None=None):
        code=work(code);service=app.state.openlist_video;record=service.binding(code,binding)
        if not record:raise HTTPException(404,'请先关联 OpenList 云盘视频')
        service.startup_files.defer()
        session=uuid4().hex
        return {**record,'session':session,'url':'/api/library/works/'+quote(code,safe='')+
                '/openlist/stream?binding='+record['binding']+'&session='+session}

    @router.get('/playback-status')
    async def playback_status(code:str,binding:str,session:str):
        service=app.state.openlist_video
        record=service.binding(work(code),binding)
        if not re.fullmatch('[a-f0-9]{32}',session):raise HTTPException(422,'播放会话无效')
        key=(record['binding'],session)
        return {'error':service.playback_errors.get(key),'activity':service.playback_activity.get(key)}

    @router.post('/playback-report')
    async def playback_report(code:str,data:PlaybackReport):
        service=app.state.openlist_video
        service.binding(work(code),data.binding)
        state=service.playback_activity.get((data.binding,data.session))
        if state is not None:
            service.logger.warning('player_phase=%s bytes=%d',data.phase,state['bytes'])
        return {'state':'recorded'}

    @router.api_route('/stream',methods=['GET','HEAD'])
    async def stream(request:Request,code:str,binding:str,session:str=''):
        code=work(code)
        service=app.state.openlist_video;record=service.binding(code,binding)
        if session and not re.fullmatch('[a-f0-9]{32}',session):raise HTTPException(422,'播放会话无效')
        session_key=(record['binding'],session) if session else None
        range_value=request.headers.get('range')
        open_range=OPEN_RANGE.fullmatch(range_value or '') if request.method=='GET' else None
        requested=BYTE_RANGE.fullmatch(range_value or '') if request.method=='GET' else None
        begin,finish=requested[0][6:].split('-',1) if requested else ('','')
        start=int(begin) if open_range else None
        head_start=int(begin) if begin else None
        path=record['path']
        cache_key=(binding,path)
        files=service.startup_files
        if session_key:files.defer()
        target=files.location(code,binding,path) if requested else None
        tail_path=target.with_suffix('.tail') if target else None
        head_candidate=head_start is not None and head_start<files.limit
        cached=service.startup_cache.get(cache_key) if head_candidate else None
        stored=await anyio.to_thread.run_sync(files.read,target) if target and head_candidate else None
        if stored and (not cached or stored[:2]!=cached[:2] or len(stored[2])>=len(cached[2])):cached=stored
        tail_info=await anyio.to_thread.run_sync(files.inspect,tail_path) if tail_path else None
        tail=None
        if tail_info:
            _,tail_total,tail_length=tail_info
            low=int(begin) if begin else max(0,tail_total-int(finish))
            high=min(int(finish),tail_total-1) if begin and finish else tail_total-1
            if low<=high and high>=tail_total-tail_length:
                tail=await anyio.to_thread.run_sync(files.read,tail_path)
        prefix=suffix=b''
        response_end=None
        source={'url':None,'renewal':Renewal()}
        trace=uuid4().hex[:10]
        started=time.monotonic()
        client=service.client()
        upstream=None
        fallback=False
        cache_generation=files.generation
        reader=None
        chunk=None
        service.activity(session_key,phase='metadata')

        async def connect(selection):
            nonlocal upstream
            upstream=await service.open_stream(client,path,selection,request.method,source)
            if request.method=='GET' and upstream.status_code in {200,206}:
                service.activity(session_key,phase='first-byte')
                return await first_payload(upstream)
            return None,None

        def matches(response,entry):
            return (response.status_code==206 and strong_etag(response)==entry[0]
                    and response.headers['content-range'].endswith(f'/{entry[1]}'))

        async def invalidate(response,entry):
            tag=strong_etag(response)
            size=re.fullmatch(r'bytes \*/(\d+)',response.headers.get('content-range',''))
            shorter=response.status_code==416 and size and int(size[1])!=entry[1]
            if not shorter and (response.status_code!=206 or not tag or matches(response,entry)):return
            service.startup_cache.pop(cache_key,None)
            for file in (target,tail_path):
                await anyio.to_thread.run_sync(files.mark_stale,file,entry[:2])

        def bounds(total):
            first=int(begin) if begin else max(0,total-int(finish))
            last=min(int(finish),total-1) if begin and finish else total-1
            return first,last

        for entry,is_tail in ((cached,False),(tail,True)):
            if not entry:continue
            tag,total_local,data=entry
            position=total_local-len(data) if is_tail else 0
            low,high=bounds(total_local)
            if not position<=low<=high<position+len(data):continue
            probe=None
            try:
                try:
                    probe=await service.open_stream(client,path,'bytes=0-0','HEAD',source)
                    if probe.status_code==206 and not strong_etag(probe):
                        await probe.aclose()
                        probe=await service.open_stream(client,path,'bytes=0-0',source=source)
                except VideoRelayError:
                    probe=await service.open_stream(client,path,'bytes=0-0',source=source)
                if matches(probe,entry):
                    body=data[low-position:high-position+1]
                    service.playback_errors.pop(session_key,None)
                    service.activity(session_key,len(body),phase='receiving')
                    await probe.aclose()
                    probe=None
                    await client.aclose()
                    return Response(body,status_code=206,media_type=mimetypes.guess_type(path)[0] or 'application/octet-stream',
                        headers={'Content-Range':f'bytes {low}-{high}/{total_local}','Accept-Ranges':'bytes',
                                 'Cache-Control':'private, no-store','Content-Disposition':'inline',
                                 'Cross-Origin-Resource-Policy':'same-origin','X-Content-Type-Options':'nosniff'})
                await invalidate(probe,entry)
                if is_tail:tail=None
                else:cached=None
            except HTTPException:
                pass
            finally:
                if probe is not None:await probe.aclose()

        try:
            # Preserve the browser's byte range on the normal path. Short
            # windows are a recovery mode for proxies that reject open ranges.
            try:
                if cached and head_start is not None:
                    low,high=bounds(cached[1])
                if cached and head_start is not None and head_start<len(cached[2])<=high:
                    try:
                        remote_end=high
                        if tail and tail[:2]==cached[:2]:
                            tail_start=cached[1]-len(tail[2])
                            if len(cached[2])<tail_start<=high:
                                remote_end=tail_start-1
                        finish_at='' if open_range and remote_end==high else str(remote_end)
                        upstream=await service.open_stream(client,path,f'bytes={len(cached[2])}-{finish_at}',source=source)
                        if matches(upstream,cached):
                            prefix=cached[2][low:]
                            response_end=high
                            if remote_end<high:suffix=tail[2][:high-remote_end]
                            if cache_key in service.startup_cache:service.startup_cache.move_to_end(cache_key)
                        else:
                            await invalidate(upstream,cached)
                    except VideoRelayError as error:
                        if not error.allow_bounded:raise
                    if not prefix and upstream is not None:await upstream.aclose()
                if not prefix and tail:
                    low,high=bounds(tail[1])
                    tail_start=tail[1]-len(tail[2])
                    if low<tail_start<=high:
                        try:
                            reader,chunk=await connect(f'bytes={low}-{tail_start-1}')
                            if matches(upstream,tail):
                                response_end=high
                                suffix=tail[2][:high-tail_start+1]
                            else:await invalidate(upstream,tail)
                        except VideoRelayError as error:
                            if not error.allow_bounded:raise
                        if not suffix and upstream is not None:await upstream.aclose()
                if not prefix and not suffix:reader,chunk=await connect(range_value)
            except VideoRelayError as error:
                if start is None or not error.allow_bounded:raise
                fallback=True
                if upstream is not None:await upstream.aclose()
                service.logger.info('range=%s fallback=%s upstream_http=%s',trace,error.phase,source.get('proxy_status','-'))
                reader,chunk=await connect(f'bytes={start}-{start+SEGMENT_BYTES-1}')
        except BaseException as error:
            with anyio.CancelScope(shield=True):
                if upstream is not None:await upstream.aclose()
                await client.aclose()
            if isinstance(error,HTTPException):
                service.record_error(session_key,error)
                service.logger.warning('range=%s http=%s upstream_http=%s elapsed_ms=%d bytes=0 phase=%s',
                                       trace,error.status_code,source.get('proxy_status','-'),(time.monotonic()-started)*1000,
                                       getattr(error,'phase','metadata'))
            raise
        if chunk is not None:
            service.logger.info('range=%s http=%s first_byte_ms=%d bounded=%s startup_cache_bytes=%d',trace,upstream.status_code,
                                (time.monotonic()-started)*1000,fallback,len(prefix))
        else:
            service.logger.info('range=%s http=%s elapsed_ms=%d bytes=0',trace,upstream.status_code,(time.monotonic()-started)*1000)
        headers={key:upstream.headers[key] for key in ('content-range','content-length','accept-ranges') if key in upstream.headers}
        if session_key:service.playback_errors.pop(session_key,None)
        if upstream.status_code==206:
            first,last,total=map(int,CONTENT_RANGE.fullmatch(headers['content-range']).groups())
            end=total-1 if fallback else last
            response_start=head_start if prefix else first
            final_end=response_end if response_end is not None else end
            headers.update({'content-range':f'bytes {response_start}-{final_end}/{total}',
                            'content-length':str(final_end-response_start+1),'accept-ranges':'bytes'})
        headers.update({'cache-control':'private, no-store','cross-origin-resource-policy':'same-origin','x-content-type-options':'nosniff','content-disposition':'inline'})
        mime=upstream.headers.get('content-type','').split(';')[0].strip()
        if not mime.startswith('video/'):mime=mimetypes.guess_type(record['path'])[0] or 'application/octet-stream'
        async def close():
            with anyio.CancelScope(shield=True):
                await upstream.aclose()
                await client.aclose()
        if request.method=='HEAD' or upstream.status_code==416:
            await close()
            if upstream.status_code==416:headers.pop('content-length',None)
            return Response(status_code=upstream.status_code,headers=headers,media_type=mime)
        async def chunks():
            segment=upstream
            received=0
            outcome='complete'
            current=reader
            first_chunk=chunk
            tag=strong_etag(upstream)
            capture=None
            if (upstream.status_code==206 and start==0 and tag
                    and len(prefix)<STARTUP_CACHE_BYTES and cache_key not in service.startup_writers
                    and len(service.startup_writers)<STARTUP_CACHE_ENTRIES):
                service.startup_writers.add(cache_key)
                capture=bytearray(prefix)

            def record_payload(body):
                nonlocal received
                received+=len(body)
                service.activity(session_key,len(body))
                if capture is not None and len(capture)<STARTUP_CACHE_BYTES:
                    capture.extend(body[:STARTUP_CACHE_BYTES-len(capture)])
                    if len(capture)==STARTUP_CACHE_BYTES and len(capture)<total and cache_generation==files.generation:
                        service.cache_startup(cache_key,tag,total,capture)

            service.activity(session_key,phase='receiving')
            try:
                if upstream.status_code!=206:
                    if first_chunk is not None:
                        received+=len(first_chunk)
                        service.activity(session_key,len(first_chunk))
                        yield first_chunk
                    async for body in current:
                        received+=len(body)
                        service.activity(session_key,len(body))
                        yield body
                    return
                cursor=first
                segment_end=last
                for offset in range(0,len(prefix),128*1024):
                    body=prefix[offset:offset+128*1024]
                    received+=len(body)
                    service.activity(session_key,len(body))
                    yield body
                if prefix:
                    current,first_chunk=await first_payload(segment)
                while cursor<=end:
                    for attempt in range(2):
                        try:
                            if first_chunk is not None:
                                if cursor+len(first_chunk)>segment_end+1:
                                    raise VideoRelayError(502,'OpenList 返回的视频分段超过声明长度','range')
                                cursor+=len(first_chunk)
                                record_payload(first_chunk)
                                yield first_chunk
                                first_chunk=None
                            async for body in current:
                                if cursor+len(body)>segment_end+1:
                                    raise VideoRelayError(502,'OpenList 返回的视频分段超过声明长度','range')
                                cursor+=len(body)
                                record_payload(body)
                                yield body
                            if cursor<=segment_end:raise httpx.ReadError('incomplete range')
                            break
                        except httpx.HTTPError as error:
                            if attempt:
                                timeout=isinstance(error,httpx.TimeoutException)
                                raise VideoRelayError(504 if timeout else 502,
                                    '视频已经开始传输，随后读取超时' if timeout else '视频已经开始传输，随后连接中断',
                                    'read-timeout' if timeout else 'interrupted') from None
                            if cursor>segment_end:break
                            await segment.aclose()
                            remaining_end=segment_end
                            segment_end=min(remaining_end,cursor+SEGMENT_BYTES-1)
                            service.logger.info('range=%s resume_at=%s',trace,cursor)
                            if open_range and not fallback and not suffix and remaining_end==end:
                                try:
                                    segment=await service.open_stream(client,path,f'bytes={cursor}-',source=source)
                                    segment_end=remaining_end
                                except VideoRelayError as error:
                                    if not error.allow_bounded:raise
                                    segment=await service.open_stream(client,path,f'bytes={cursor}-{segment_end}',source=source)
                            else:
                                segment=await service.open_stream(client,path,f'bytes={cursor}-{segment_end}',source=source)
                            if (segment.status_code!=206 or not segment.headers['content-range'].endswith(f'/{total}')
                                    or tag and strong_etag(segment)!=tag):
                                raise VideoRelayError(502,'OpenList 视频在播放中发生变化，请重新打开播放器','range')
                            current,first_chunk=await first_payload(segment)
                    if cursor>end:break
                    await segment.aclose()
                    segment_end=min(end,cursor+SEGMENT_BYTES-1)
                    segment=await service.open_stream(client,path,f'bytes={cursor}-{segment_end}',source=source)
                    if (segment.status_code!=206 or not segment.headers['content-range'].endswith(f'/{total}')
                            or tag and strong_etag(segment)!=tag):
                        raise VideoRelayError(502,'OpenList 视频在播放中发生变化，请重新打开播放器','range')
                    current,first_chunk=await first_payload(segment)
                for offset in range(0,len(suffix),128*1024):
                    body=suffix[offset:offset+128*1024]
                    received+=len(body)
                    service.activity(session_key,len(body))
                    yield body
            except HTTPException as error:
                service.record_error(session_key,error)
                outcome=getattr(error,'phase','metadata')
            except httpx.HTTPError as error:
                timeout=isinstance(error,httpx.TimeoutException)
                outcome='read-timeout' if timeout else 'interrupted'
                service.record_error(session_key,VideoRelayError(504 if timeout else 502,
                    '视频已经开始传输，随后读取超时' if timeout else '视频已经开始传输，随后连接中断',outcome))
            except BaseException:
                outcome='client-close'
                raise
            finally:
                if capture is not None:
                    service.startup_writers.discard(cache_key)
                    if outcome in {'complete','client-close'} and len(capture)<total and cache_generation==files.generation:
                        service.cache_startup(cache_key,tag,total,capture)
                with anyio.CancelScope(shield=True):
                    await segment.aclose()
                    await client.aclose()
                service.logger.info('range=%s http=%d bytes=%d elapsed_ms=%d outcome=%s',
                                    trace,upstream.status_code,received,(time.monotonic()-started)*1000,outcome)
        return StreamingResponse(chunks(),status_code=upstream.status_code,headers=headers,media_type=mime)

    @router.post('/progress')
    def progress(code:str,data:CloudProgress):
        identity=work(code)
        with app.state.db.connect() as con:
            position=min(data.position,data.duration) if data.duration else data.position
            changed=con.execute('UPDATE openlist_videos SET position=?,duration=? WHERE code=? AND binding=?',
                (position,data.duration,identity,data.binding)).rowcount
            if not changed:
                changed=con.execute('UPDATE openlist_scan_files SET position=?,duration=? WHERE code=? AND id=? AND available=1',
                    (position,data.duration,identity,data.binding)).rowcount
        if not changed:raise HTTPException(409,'关联已更改，旧播放进度未写入')
        return {'state':'saved'}

    @router.post('/prefetch',status_code=202)
    async def prefetch(code:str,binding:str|None=None):
        code=work(code)
        service=app.state.openlist_video
        record=service.binding(code,binding)
        if record:service.startup_files.enqueue(code,record)
        return {'state':'queued' if record else 'unbound'}

    app.include_router(router)
    app.include_router(settings)
    app.include_router(cache)
    install_scan_routes(app,local_request,clean_path)
