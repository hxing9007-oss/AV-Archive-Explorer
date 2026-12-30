"""公开作品元数据采集：通用结构化解析，不绕过登录、验证码或访问限制。"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass,asdict,field
import hashlib
import ipaddress
import json
import logging
import re
import socket
from threading import Event,Lock
import time
from urllib.parse import urljoin,urlsplit,quote,parse_qsl
from urllib.robotparser import RobotFileParser
from uuid import uuid4

from bs4 import BeautifulSoup
from curl_cffi import requests,CurlOpt

from .database import now
from .video import codes_in_name,code_key


class MetadataError(Exception):
    def __init__(self,message,status=422,kind=''):super().__init__(message);self.status=status;self.kind=kind


def public_url(value):
    value=str(value or '').strip()
    try:p=urlsplit(value);p.port
    except ValueError:raise MetadataError('网址格式无效') from None
    if p.scheme not in {'http','https'} or not p.hostname or p.username or p.password or '\\' in value or len(value)>4096 or any(ord(c)<32 for c in value):raise MetadataError('请填写不含登录凭据的 HTTP/HTTPS 公开网址')
    if any(k.lower() in {'token','password','api_key','access_token','authorization','signature'} for k,_ in parse_qsl(p.query)):raise MetadataError('请勿提供带登录令牌或私有签名的网址')
    if any(part in p.path.lower() for part in ('/login','/signin','/sign-in')):raise MetadataError('登录页面不能作为公开作品资料')
    return value


@dataclass
class MetadataRecord:
    title:str=''
    code:str=''
    description:str=''
    cover_url:str=''
    release_date:str=''
    performers:list=field(default_factory=list)
    director:str=''
    studio:str=''
    publisher:str=''
    series:str=''
    duration:str=''
    genres:list=field(default_factory=list)
    source_url:str=''
    source_name:str=''


def names(value):
    if value is None:return []
    if not isinstance(value,list):value=[value]
    result=[]
    for item in value:
        text=str(item.get('name','') if isinstance(item,dict) else item).strip()
        if text and text not in result:result.append(text[:150])
    return result[:100]


def plain(value):
    return BeautifulSoup(str(value or ''),'html.parser').get_text(' ',strip=True)[:30000]


def image_value(value,url):
    if isinstance(value,list):
        value=max(value,key=lambda i:int(i.get('width') or 0) if isinstance(i,dict) and str(i.get('width') or '0').isdigit() else 0,default='')
    if isinstance(value,dict):value=value.get('url') or value.get('contentUrl') or value.get('thumbnailUrl') or ''
    if not isinstance(value,str) or not value:return ''
    try:return public_url(urljoin(url,value))
    except MetadataError:return ''


def record_from_object(obj,url,label='',mapping=None):
    def get(path):
        value=obj
        for key in path.split('.'):
            if not isinstance(value,dict):return None
            value=value.get(key)
        return value
    def first(key,*defaults):
        for path in ([mapping[key]] if mapping and key in mapping else defaults):
            value=get(path)
            if value not in (None,'',[]):return value
        return ''
    title=plain(first('title','title','name','headline'))
    identifier=first('code','code','identifier','sku','productID')
    if isinstance(identifier,dict):identifier=identifier.get('value') or identifier.get('name') or ''
    codes=codes_in_name(str(identifier)) or codes_in_name(title)
    date=str(first('release_date','release_date','datePublished','releaseDate','uploadDate'))
    match=re.search(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',date)
    date=match[0].replace('/','-') if match else ''
    genre=first('genres','genres','genre','keywords')
    if isinstance(genre,str):genre=re.split(r'[,，;；|]',genre)
    return MetadataRecord(title=title,code=codes[0] if len(codes)==1 else '',description=plain(first('description','description','summary','plot','outline','abstract')),
        cover_url=image_value(first('cover_url','cover_url','image','thumbnailUrl','poster'),url),release_date=date,
        performers=names(first('performers','performers','actors','actor','performer')),
        director=' / '.join(names(first('director','director'))),studio=' / '.join(names(first('studio','studio','productionCompany','manufacturer','brand'))),
        publisher=' / '.join(names(first('publisher','publisher'))),series=' / '.join(names(first('series','series','partOfSeries','isPartOf'))),
        duration=plain(first('duration','duration')),genres=names(genre),source_url=url,source_name=label or urlsplit(url).hostname or '')


def parse_metadata(raw,url,label='',kind='html',mapping=None,items_path=''):
    if kind=='json':
        try:data=json.loads(raw)
        except (ValueError,UnicodeError):raise MetadataError('公开 API 未返回有效 JSON') from None
        if items_path:
            for part in items_path.split('.'):
                data=data.get(part) if isinstance(data,dict) else None
        if isinstance(data,dict):data=data.get('items',data.get('results',data))
        rows=data if isinstance(data,list) else [data]
        return [asdict(record_from_object(row,url,label,mapping)) for row in rows[:50] if isinstance(row,dict) and record_from_object(row,url,label,mapping).title]
    soup=BeautifulSoup(raw,'html.parser')
    title=soup.title.get_text(' ',strip=True).lower() if soup.title else ''
    if any(t in title for t in ('just a moment','verify you are human','captcha','access denied')) or soup.select_one('#challenge-form,.cf-challenge'):
        raise MetadataError('网站要求验证或限制自动访问，已停止；请手动录入资料',403)
    objects=[]
    def walk(obj):
        if isinstance(obj,list):
            for row in obj:walk(row)
        elif isinstance(obj,dict):
            types=obj.get('@type',[]);types=types if isinstance(types,list) else [types]
            if any(str(t).lower() in {'movie','videoobject','product','creativework','tvseries','tvepisode'} for t in types):objects.append(obj)
            if '@graph' in obj:walk(obj['@graph'])
            if isinstance(obj.get('mainEntity'),(dict,list)):walk(obj['mainEntity'])
    for node in soup.select('script[type="application/ld+json"]'):
        try:walk(json.loads(node.string or node.get_text()))
        except (ValueError,TypeError):continue
    records=[record_from_object(obj,url,label) for obj in objects]
    meta={}
    for node in soup.select('meta[property],meta[name]'):
        key=node.get('property') or node.get('name');meta.setdefault(key,node.get('content',''))
    if not records:records=[MetadataRecord(source_url=url,source_name=label or urlsplit(url).hostname or '')]
    for record in records:
        record.title=record.title or plain(meta.get('og:title') or meta.get('twitter:title') or (soup.title.get_text(' ',strip=True) if soup.title else ''))
        record.description=record.description or plain(meta.get('og:description') or meta.get('description') or meta.get('twitter:description'))
        record.cover_url=record.cover_url or image_value(meta.get('og:image') or meta.get('twitter:image'),url)
        if not record.code:
            codes=codes_in_name(record.title) or codes_in_name(urlsplit(url).path.rsplit('/',1)[-1])
            record.code=codes[0] if len(codes)==1 else ''
        # 只读取有语义的公开字段，不假设特定网站的 CSS 结构。
        for dt in soup.select('dt'):
            dd=dt.find_next_sibling('dd')
            if not dd:continue
            key=dt.get_text(' ',strip=True).strip(':：').lower();value=dd.get_text(' ',strip=True)
            field_name={'发行日期':'release_date','発売日':'release_date','release date':'release_date','制作商':'studio','メーカー':'studio','studio':'studio',
                '发行商':'publisher','レーベル':'publisher','publisher':'publisher','系列':'series','シリーズ':'series','series':'series','导演':'director','監督':'director','director':'director','时长':'duration','duration':'duration'}.get(key)
            if field_name and not getattr(record,field_name):setattr(record,field_name,value[:1000])
    return [asdict(record) for record in records[:30] if record.title]


class PublicFetcher:
    def __init__(self,interval=1,proxy='',proxy_hosts=(),timeout=12,retries=1):
        self.interval=interval;self.lock=Lock();self.last=0.;self.robots={};self.delays={};self.proxy=proxy;self.proxy_hosts=tuple(proxy_hosts);self.timeout=timeout;self.retries=retries
        from .request_manager import get_manager
        self.request_manager=get_manager()
    def fetch(self,url,limit=2_000_000,cancel=None,request_headers=None,method='GET',data=None):
        from .network import fetch_response
        return fetch_response(self,url,limit,cancel,request_headers,method,data)

    def allowed(self,url,cancel=None):
        from .request_manager import get_manager,REFRESH
        manager=self.request_manager
        if not REFRESH.get() and manager.has_cached_url(url):return
        return manager.rules(self,url,cancel)


class MetadataManager:
    defaults={'default_source_id':None,'auto_code':True,'auto_cover':True,'auto_description':True,'workers':1,'interval':1.0}
    def __init__(self,db,library,fetcher=None):
        self.db=db;self.library=library;self.fetcher=fetcher or PublicFetcher();self.tasks={};self.gates={};self.cancel={};self.live={}
        with db.connect() as con:
            con.execute('CREATE TABLE IF NOT EXISTS metadata_config(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            for row in con.execute("SELECT id,payload FROM metadata_tasks WHERE state IN ('running','paused','queued')").fetchall():
                data=json.loads(row['payload']);data.update(state='interrupted',message='上次任务中断，可重新处理未完成项目');self.save_task(data,con)
    def config(self,values=None):
        with self.db.connect() as con:
            row=con.execute("SELECT value FROM metadata_config WHERE key='settings'").fetchone();data={**self.defaults,**(json.loads(row[0]) if row else {})}
            if values is not None:
                data.update({k:v for k,v in values.items() if k in self.defaults})
                if not 1<=int(data['workers'])<=3 or not .8<=float(data['interval'])<=10:raise MetadataError('并发应为 1～3，请求间隔应为 0.8～10 秒')
                con.execute("INSERT INTO metadata_config VALUES('settings',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(data),))
        self.fetcher.interval=float(data['interval']);return data
    def sources(self):
        with self.db.connect() as con:return [{**dict(row),'field_map':json.loads(row['field_map'])} for row in con.execute('SELECT * FROM metadata_sources ORDER BY id') if not getattr(self,'source_is_deleted',lambda identity:False)(row['id'])]
    def save_source(self,values,source_id=None):
        if source_id and getattr(self,'source_is_deleted',lambda identity:False)(source_id):raise MetadataError('资料源已删除，请重新添加',404)
        base=public_url(values['base_url']).rstrip('/');p=urlsplit(base)
        if p.query or p.fragment:raise MetadataError('资料源基础地址不应包含查询参数或片段')
        template=values.get('search_template','').strip()
        if template:
            test=public_url(template.replace('{query}','demo').replace('{code}','DEMO-123'))
            if urlsplit(test).netloc!=p.netloc:raise MetadataError('搜索模板必须属于该资料源')
        mapping=values.get('field_map') or {}
        if not isinstance(mapping,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in mapping.items()):raise MetadataError('字段映射应为 JSON 字符串键值对象')
        payload={'name':values['name'].strip()[:100],'base_url':base,'kind':values['kind'],'search_template':template,
            'items_path':values.get('items_path','')[:200],'field_map':json.dumps(mapping),'enabled':int(values.get('enabled',True)),'permitted':int(values.get('permitted',False))}
        with self.db.connect() as con:
            if source_id:
                if not con.execute('SELECT 1 FROM metadata_sources WHERE id=?',(source_id,)).fetchone():raise MetadataError('资料源不存在',404)
                con.execute('UPDATE metadata_sources SET '+','.join(k+'=?' for k in payload)+' WHERE id=?',[*payload.values(),source_id])
            else:source_id=con.execute('INSERT INTO metadata_sources('+','.join(payload)+',created_at) VALUES('+','.join('?' for _ in range(len(payload)+1))+')',[*payload.values(),now()]).lastrowid
        return next(s for s in self.sources() if s['id']==source_id)
    def source(self,source_id=None):
        source_id=source_id or self.config()['default_source_id'];rows=[s for s in self.sources() if s['enabled'] and (not source_id or s['id']==source_id)]
        if not rows:raise MetadataError('请先在设置中添加允许检索的资料源；也可以直接粘贴公开详情页 URL')
        source=rows[0]
        if not source['permitted']:
            from .config import SettingsStore
            if not SettingsStore(self.db.data_dir).get().auto_confirm_rules:raise MetadataError('请先在资料源设置中确认该站允许公开元数据采集',428)
        return source
    async def download(self,url,cancel=None,limit=2_000_000):
        await asyncio.to_thread(self.fetcher.allowed,url,cancel)
        return await asyncio.to_thread(self.fetcher.fetch,url,limit,cancel)
    def decode(self,raw,headers):
        charset=re.search(r'charset=([\w-]+)',headers.get('content-type',headers.get('Content-Type','')),re.I)
        if charset:
            try:return raw.decode(charset[1])
            except (LookupError,UnicodeError):pass
        if raw.lstrip().startswith((b'{',b'[')):
            try:return raw.decode('utf-8-sig')
            except UnicodeError:pass
        return str(BeautifulSoup(raw,'html.parser'))
    def store_preview(self,target,record,cache_key):
        work=self.library.work(target);identity=work['display_code'];actual=record.get('code','')
        record.update(id=uuid4().hex,target_code=target,match='exact' if identity and actual and code_key(identity)==code_key(actual) else 'uncertain',
            mismatch=bool(identity and actual and code_key(identity)!=code_key(actual)),created_at=now())
        with self.db.connect() as con:con.execute('INSERT INTO metadata_results VALUES(?,?,?,?,?,?,?)',(record['id'],target,cache_key,json.dumps(record,ensure_ascii=False),'pending',time.time(),time.time()+86400))
        return record
    async def preview(self,target,url,confirmed=False,source_id=None,force=False,cancel=None):
        work=self.library.work(target);url=public_url(url)
        if not confirmed:raise MetadataError('请先确认该公开网页允许采集元数据',428)
        if getattr(self,'routed',None) is not None and work['display_code']:
            record=await self.routed_preview(work['display_code'],cancel)
            if not record:raise MetadataError('三级检索未找到确切作品')
            return self.candidate(target,record)
        source=self.source(source_id) if source_id else None
        if source and urlsplit(url).netloc!=urlsplit(source['base_url']).netloc:raise MetadataError('网址不属于所选资料源；可清空资料源后按 URL 通用解析')
        key=hashlib.sha256((target+':'+url+':'+json.dumps(source,sort_keys=True)).encode()).hexdigest()
        if not force:
            with self.db.connect() as con:row=con.execute('SELECT payload FROM metadata_results WHERE cache_key=? AND expires_at>? ORDER BY created_at DESC LIMIT 1',(key,time.time())).fetchone()
            if row:return {**json.loads(row[0]),'cached':True}
        from .request_manager import REFRESH
        token=REFRESH.set(REFRESH.get() or force)
        try:raw,headers,final=await self.download(url,cancel)
        finally:REFRESH.reset(token)
        kind=source['kind'] if source else 'json' if 'json' in str(headers.get('content-type',headers.get('Content-Type',''))) else 'html'
        records=parse_metadata(self.decode(raw,headers),final,source['name'] if source else '',kind,source['field_map'] if source else None,source['items_path'] if source else '')
        if not records:raise MetadataError('未找到可靠的公开作品元数据，请手动录入或更换网页')
        work=self.library.work(target);wanted=work['display_code'];records.sort(key=lambda row:bool(wanted and code_key(row['code'])==code_key(wanted)),reverse=True)
        if len(records)>1 and wanted and sum(code_key(r['code'])==code_key(wanted) for r in records)>1:raise MetadataError('页面中存在多个同号记录，请使用单部作品详情地址')
        return self.store_preview(target,records[0],key)
    async def search(self,target,query,source_id=None,mode='code',cancel=None):
        if getattr(self,'routed',None) is not None:
            if mode=='code':
                routed=await self.routed_preview(query,cancel)
                return {'items':[routed] if routed else [],'source_id':source_id,'query':query,'mode':mode}
            class Context:
                async def checkpoint(self):
                    if cancel is not None and cancel.is_set():
                        from .task_hub import TaskCancelled
                        raise TaskCancelled()
                def progress(self,*args,**kwargs):pass
            result=await self.routed.lookup_task(Context(),{'q':query,'mode':'title'})
            items=[{**item,'source_name':item.get('source',''),'needs_fetch':False} for item in result.get('items',[])]
            return {'items':items,'source_id':source_id,'query':query,'mode':mode}
        source=self.source(source_id);template=source['search_template']
        if not template:raise MetadataError('此资料源尚未配置搜索地址模板，请使用 URL 导入')
        url=template.replace('{query}',quote(query,safe='')).replace('{code}',quote(query,safe=''))
        raw,headers,final=await self.download(url,cancel);text=self.decode(raw,headers)
        records=parse_metadata(text,final,source['name'],source['kind'],source['field_map'],source['items_path'])
        candidates=[];seen=set()
        for record in records:
            if source['kind']=='json' or record['code']:
                record['id']=None;record['needs_fetch']=False;candidates.append(record)
        if source['kind']=='html':
            soup=BeautifulSoup(text,'html.parser')
            for link in soup.select('a[href]'):
                label=link.get_text(' ',strip=True);candidate=urljoin(final,link['href'])
                if not label or urlsplit(candidate).netloc!=urlsplit(source['base_url']).netloc:continue
                codes=codes_in_name(label)
                if (mode=='code' and not any(code_key(c)==code_key(query) for c in codes)) or (mode=='title' and not any(token.casefold() in label.casefold() for token in query.split())):continue
                if candidate in seen:continue
                try:public_url(candidate)
                except MetadataError:continue
                seen.add(candidate);candidates.append({'title':label[:500],'code':codes[0] if len(codes)==1 else '', 'source_url':candidate,'source_name':source['name'],'needs_fetch':True})
                if len(candidates)>=30:break
        wanted=code_key(query) if mode=='code' else ''
        candidates.sort(key=lambda row:code_key(row.get('code',''))==wanted if wanted else query.casefold() in row['title'].casefold(),reverse=True)
        return {'items':candidates,'source_id':source['id'],'query':query,'mode':mode}

    async def routed_preview(self,code,cancel=None,gate=None,task=None):
        from .task_hub import TaskCancelled
        class Context:
            async def checkpoint(self):
                if gate is not None:await gate.wait()
                if cancel is not None and cancel.is_set():raise TaskCancelled()
            def progress(self,done=None,total=None,message=None,**extra):
                if task is not None:
                    task.update(message=message or task['message'],**{k:v for k,v in extra.items() if k=='source_activity'})
        data=await self.routed.lookup_task(Context(),{'code':code})
        if not data.get('found'):return None
        record={key:data[key] for key in MetadataRecord.__dataclass_fields__ if key in data}
        record.update(performers=[a['name'] for a in data.get('actors',[])],
                      source_url=next((r['url'] for r in data['sources'] if r.get('url')), ''),
                      source_name=' / '.join(r['id'] for r in data['sources']),needs_fetch=False)
        return record
    def candidate(self,target,record):
        # API 候选仍需用户选择后才能成为待确认记录；不直接写作品。
        allowed=set(MetadataRecord.__dataclass_fields__)
        clean={k:v for k,v in record.items() if k in allowed}
        if not clean.get('title') or not clean.get('source_url'):raise MetadataError('候选内容不完整')
        if not (getattr(self,'routed',None) is not None and re.fullmatch(r'private-r18://work/[A-Za-z0-9._%+-]+',clean['source_url'])):
            public_url(clean['source_url'])
        return self.store_preview(target,asdict(MetadataRecord(**clean)),uuid4().hex)
    def result(self,preview_id):
        with self.db.connect() as con:row=con.execute('SELECT * FROM metadata_results WHERE id=?',(preview_id,)).fetchone()
        if not row:raise MetadataError('预览不存在或缓存已清理，请重新查询',404)
        return dict(row)
    async def cover(self,preview_id):
        row=self.result(preview_id);record=json.loads(row['payload']);url=record.get('cover_url')
        if not url:raise MetadataError('该预览没有封面')
        folder=self.db.data_dir/'previews';folder.mkdir(exist_ok=True)
        path=folder/(hashlib.sha256(url.encode()).hexdigest()+'.img')
        if not path.exists():
            raw,_,_=await self.download(public_url(url),limit=15*1024*1024)
            from PIL import Image
            import io
            with Image.open(io.BytesIO(raw)) as image:
                if image.width*image.height>30_000_000:raise MetadataError('封面尺寸过大')
                image.verify()
            temporary=path.with_suffix('.part');temporary.write_bytes(raw);temporary.replace(path)
        return path
    async def apply(self,preview_id,edits,confirmed=False,allow_mismatch=False,include_cover=True,include_description=True,fields=None):
        if not confirmed:raise MetadataError('请核对采集预览后确认导入',428)
        row=self.result(preview_id);record=json.loads(row['payload'])
        if row['state']=='applied':return {'work':self.library.work(row['target_code']),'already_applied':True}
        if row['expires_at']<time.time():raise MetadataError('预览已过期，请重新获取')
        if record.get('mismatch') and not allow_mismatch:raise MetadataError('候选番号与当前作品不同，请明确确认后再导入',409)
        keys=set(MetadataRecord.__dataclass_fields__)-{'source_url','source_name'}
        values={k:v for k,v in record.items() if k in keys};values.update({k:v for k,v in edits.items() if k in keys or k in {'title_zh','title_ja'}})
        if fields is not None:
            if not fields or set(fields)-(keys|{'title_zh','title_ja'}):raise MetadataError('请选择有效的待导入字段')
            values={k:v for k,v in values.items() if k in fields}
        if values.get('code'):values['catalog_code']=values.pop('code')
        if not include_description:values.pop('description',None)
        if not include_cover:values.pop('cover_url',None)
        work=self.library.update(row['target_code'],values,record['source_name'],record['source_url'],'complete')
        warning=''
        if include_cover and values.get('cover_url'):
            try:path=await self.cover(preview_id);self.library.cache_cover(row['target_code'],path.read_bytes(),values['cover_url'])
            except Exception:warning='资料已保存，但封面缓存失败；可重试或手动替换封面'
        with self.db.connect() as con:con.execute("UPDATE metadata_results SET state='applied' WHERE id=?",(preview_id,))
        return {'work':self.library.work(row['target_code']),'warning':warning,'already_applied':False}
    def save_task(self,data,con=None):
        if con is None:
            with self.db.connect() as connection:return self.save_task(data,connection)
        con.execute('INSERT INTO metadata_tasks VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,payload=excluded.payload',
            (data['id'],data['state'],json.dumps(data,ensure_ascii=False),data['created_at']))
    def task(self,task_id):
        if live:=self.live.get(task_id):return json.loads(json.dumps(live,ensure_ascii=False))
        with self.db.connect() as con:row=con.execute('SELECT payload FROM metadata_tasks WHERE id=?',(task_id,)).fetchone()
        if not row:raise MetadataError('批量任务不存在',404)
        return json.loads(row[0])
    async def start(self,codes,source_id=None):
        source={'id':source_id} if getattr(self,'routed',None) is not None else self.source(source_id)
        codes=list(dict.fromkeys(codes))
        if not codes or len(codes)>1000:raise MetadataError('请选择 1～1000 部作品')
        if any(not task.done() for task in self.tasks.values()):raise MetadataError('已有资料补全任务，请先暂停或取消',409)
        with self.db.connect() as con:
            if con.execute('''SELECT 1 FROM json_each(?) j WHERE NOT EXISTS(
                SELECT 1 FROM works w WHERE w.code=j.value COLLATE NOCASE) LIMIT 1''',(json.dumps(codes),)).fetchone():
                raise LookupError('作品不存在')
        task_id=uuid4().hex;data={'id':task_id,'state':'queued','created_at':now(),'codes':codes,'source_id':source['id'],'done':0,'total':len(codes),'success':0,'failed':0,'items':[], 'message':'等待逐个检索，结果仅生成待确认记录'}
        self.save_task(data);gate=asyncio.Event();gate.set();cancel=Event();self.gates[task_id]=gate;self.cancel[task_id]=cancel
        self.live[task_id]=data
        task=asyncio.create_task(self._run(data,codes,source,gate,cancel))
        self.tasks[task_id]=task
        task.add_done_callback(lambda completed:self.release(task_id,completed))
        return data

    def release(self,task_id,task):
        if task.cancelled() or task.exception() is None:
            for entries in (self.tasks,self.live,self.gates,self.cancel):entries.pop(task_id,None)

    async def _run(self,data,codes,source,gate,cancel):
        last_save=0.0
        try:
            data['state']='running'
            for code in codes:
                await gate.wait()
                if cancel.is_set():break
                try:
                    work=self.library.work(code);query=work['display_code'] or work['title']
                    if getattr(self,'routed',None) is not None:
                        if not work['display_code']:raise MetadataError('缺少可验证的作品番号，请先核对作品身份')
                        selected=await self.routed_preview(work['display_code'],cancel,gate,data)
                        if not selected:raise MetadataError('三级检索未找到确切作品')
                        result=self.candidate(code,selected)
                    else:
                        matches=await self.search(code,query,source['id'],'code' if work['display_code'] else 'title',cancel)
                        exact=[r for r in matches['items'] if work['display_code'] and code_key(r.get('code',''))==code_key(work['display_code'])]
                        if len(exact)!=1:raise MetadataError('没有唯一的精确番号结果，请手动选择候选')
                        selected=exact[0]
                        result=await self.preview(code,selected['source_url'],True,source['id'],cancel=cancel) if selected.get('needs_fetch') else self.candidate(code,selected)
                    data['items'].append({'code':code,'state':'pending','preview_id':result['id'],'title':result['title']});data['success']+=1
                except Exception as error:
                    data['items'].append({'code':code,'state':'failed','error':str(error) if isinstance(error,MetadataError) else '采集失败，请单独重试'});data['failed']+=1
                data['done']+=1;data['message']=f"已处理 {data['done']}/{data['total']}，待确认 {data['success']}，失败 {data['failed']}"
                timestamp=time.monotonic()
                if timestamp-last_save>=.6:
                    self.save_task(data)
                    last_save=timestamp
            data['state']='cancelled' if cancel.is_set() else 'completed'
        except asyncio.CancelledError:data['state']='interrupted'
        finally:self.save_task(data)
    def control(self,task_id,action):
        data=self.live.get(task_id) or self.task(task_id);gate=self.gates.get(task_id)
        if not gate or self.tasks[task_id].done():
            if action=='cancel':return data
            raise MetadataError('此任务已停止，可重新处理未完成作品')
        if action=='pause':gate.clear();data['state']='paused'
        elif action=='resume':gate.set();data['state']='running'
        elif action=='cancel':self.cancel[task_id].set();gate.set();data['state']='cancelling'
        self.save_task(data);return data
    async def shutdown(self):
        for event in self.cancel.values():event.set()
        for gate in self.gates.values():gate.set()
        for task in self.tasks.values():
            if not task.done():task.cancel()
        if self.tasks:await asyncio.gather(*self.tasks.values(),return_exceptions=True)
