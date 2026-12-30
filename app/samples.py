"""Ordered, verified, lazy product sample gallery. No login or video extraction."""
from __future__ import annotations
import asyncio
import hashlib
import io
import json
import logging
import re
import time
from pathlib import Path
from threading import Event, Lock, RLock, BoundedSemaphore
from urllib.parse import quote, urlsplit
from uuid import uuid4
from PIL import Image, UnidentifiedImageError
from .database import now
from .metadata import MetadataError
from .metasources.base import SourceError
from .metasources.http import SourceHTTP
from .metasources.sample_images import image_urls
from .metasources.budget_context import CANCEL, DEADLINE
from .studio_common import StudioError
from .work_route import WorkRoute
from .sample_validation import validate,static_preview,SampleError,network_failure,LABELS,MIN_SIDE

LOGGER = logging.getLogger('av.online')
MAX_BYTES = 15 * 1024 * 1024
DISCOVERY_REVISION = '5'

class ImageRequestCancel:
    def __init__(self,shutdown,request):self.shutdown=shutdown;self.request=request
    def is_set(self):return self.shutdown.is_set() or self.request.is_set()
    def wait(self,seconds):
        deadline=time.monotonic()+seconds
        while not self.is_set():
            left=deadline-time.monotonic()
            if left<=0:return False
            self.request.wait(min(.05,left))
        return True


def install(db, backup):
    with db.maintenance_lock:
        with db.connect() as con:
            columns = {r[1] for r in con.execute('PRAGMA table_info(works)')}
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            sample_columns={r[1] for r in con.execute('PRAGMA table_info(work_samples)')} if 'work_samples' in tables else set()
        if 'sample_images' in columns and {'work_samples','work_sample_scans'} <= tables and {'diagnostics_json','failure_kind','quality'}<=sample_columns:
            return
        backup('before-sample-validation-v2' if 'work_samples' in tables else 'before-official-sample-gallery')
        with db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            if 'sample_images' not in columns:
                con.execute("ALTER TABLE works ADD COLUMN sample_images TEXT NOT NULL DEFAULT '[]'")
            con.execute('''CREATE TABLE IF NOT EXISTS work_samples(
                code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,
                position INTEGER NOT NULL,url TEXT NOT NULL,source TEXT NOT NULL,referer TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending',cache_name TEXT NOT NULL DEFAULT '',mime TEXT NOT NULL DEFAULT '',
                width INTEGER NOT NULL DEFAULT 0,height INTEGER NOT NULL DEFAULT 0,byte_size INTEGER NOT NULL DEFAULT 0,
                sha256 TEXT NOT NULL DEFAULT '',pixel_hash TEXT NOT NULL DEFAULT '',error TEXT NOT NULL DEFAULT '',
                attempted_at REAL NOT NULL DEFAULT 0,PRIMARY KEY(code,url))''')
            con.execute('CREATE INDEX IF NOT EXISTS ix_samples_order ON work_samples(code,position)')
            con.execute('''CREATE TABLE IF NOT EXISTS work_sample_scans(
                code TEXT PRIMARY KEY REFERENCES works(code) ON DELETE CASCADE,
                checked_at REAL NOT NULL,errors_json TEXT NOT NULL DEFAULT '[]')''')
            for name in ('diagnostics_json','failure_kind','quality'):
                if name not in sample_columns:con.execute('ALTER TABLE work_samples ADD COLUMN '+name+" TEXT NOT NULL DEFAULT '"+('{}' if name=='diagnostics_json' else '')+"'")
            # Retry old false-negative size/format decisions once, keeping valid caches intact.
            affected=[r[0] for r in con.execute("SELECT DISTINCT code FROM work_samples WHERE state='failed' AND error LIKE '%格式或尺寸无效%'")]
            con.execute("UPDATE work_samples SET state='pending',failure_kind='',error='',attempted_at=0 WHERE state='failed' AND error LIKE '%格式或尺寸无效%'")
            for code in affected:con.execute('DELETE FROM work_sample_scans WHERE code=?',(code,))


def validate_image(raw,diagnostics=None,matched=True):
    return validate(raw,diagnostics,matched)


class SampleGallery:
    def __init__(self,db,multi,settings):
        self.db=db;self.multi=multi;self.settings=settings
        self.root=db.data_dir/'images/samples';self.root.mkdir(parents=True,exist_ok=True)
        self.cancel=Event();self.lock=RLock();self.locks={};self.downloads=BoundedSemaphore(2)
        self.tasks={};self.queue=asyncio.Semaphore(1);self.verified={}
        self.client=None;self.client_key=None
        self.identity_cache={}
        self.viewer_events={};self.work_events={};self.deleting=set();self.prefetch_progress={};self.prefetch_slots=asyncio.Semaphore(2)

    def work_event(self,code):
        with self.lock:return self.work_events.setdefault(code.upper(),Event())

    async def stop_for_delete(self,codes):
        with self.lock:
            self.deleting.update(codes)
            for code in codes:self.work_event(code).set()
            for (code,_),(_,event) in self.viewer_events.items():
                if code in codes:event.set()
        pending=[self.tasks[c] for c in codes if c in self.tasks and not self.tasks[c].done()]
        if pending:await asyncio.gather(*pending,return_exceptions=True)
        def drain():
            with self.lock:locks=[v for (c,_),v in self.locks.items() if c in codes]
            for lock in locks:
                with lock:pass
        await asyncio.to_thread(drain)

    def finish_delete(self,codes):
        with self.lock:
            self.deleting.difference_update(codes)
            for code in codes:self.work_events.pop(code,None);self.prefetch_progress.pop(code,None)
            self.identity_cache={k:v for k,v in self.identity_cache.items() if k[-1] not in codes}

    def viewer_event(self,code,viewer):
        key=(code.upper(),viewer);moment=time.monotonic()
        with self.lock:
            for old,(stamp,event) in list(self.viewer_events.items()):
                if moment-stamp>900:self.viewer_events.pop(old,None)
            if key not in self.viewer_events:
                while len(self.viewer_events)>=128:
                    oldest=next(iter(self.viewer_events));self.viewer_events.pop(oldest)[1].set()
                self.viewer_events[key]=(moment,Event())
            return self.viewer_events[key][1]

    def cancel_viewer(self,code,viewer):
        self.viewer_event(code,viewer).set()
        return {'state':'cancelled'}

    def identity_records(self,code):
        from .sample_identity import local_records
        options=self.multi.private_sources.options()
        if not options:return []
        path=Path(options['database_path']);key=(str(path),path.stat().st_mtime_ns,code)
        with self.lock:
            if key in self.identity_cache:return self.identity_cache[key]
        rows=local_records(options,code)
        from .sample_identity import local_work_evidence,corroborate_local
        if not any(row.get('sample_urls') for row in rows):
            evidence=local_work_evidence(self.db,code)
            if evidence:rows=[*rows,*corroborate_local(options,code,evidence)]
        # Reuse public-page corroboration saved alongside samples after restart.
        # Recheck it against the read-only private row instead of treating cached CID text as proof.
        from .sample_identity import corroborate_local
        with self.db.connect() as con:saved=con.execute("SELECT diagnostics_json FROM work_samples WHERE code=? AND source='jav321'",(code,)).fetchall()
        seen=set()
        for saved_row in saved:
            try:evidence=json.loads(saved_row[0] or '{}').get('identity_record',{})
            except ValueError:continue
            source_url=evidence.get('record_id','')
            if source_url in seen or not evidence.get('corroboration'):continue
            seen.add(source_url);rows.extend(corroborate_local(options,code,evidence))
        with self.lock:
            if len(self.identity_cache)>128:self.identity_cache.clear()
            if rows:self.identity_cache[key]=rows
        return rows

    def require(self,code):
        with self.db.connect() as con:
            row=con.execute('SELECT code FROM works WHERE code=? COLLATE NOCASE',(code,)).fetchone()
        if not row:raise StudioError('作品不存在',404)
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}',row[0]):raise StudioError('作品编号不适合图片缓存路径',422)
        return row[0]

    def http(self):
        proxy=self.settings.get().proxy
        with self.lock:
            if self.client is None or self.client_key!=proxy:
                # Proxy routes public image hosts too; URL/DNS checks remain in the shared network layer.
                from .metadata import PublicFetcher
                class ImageFetcher(PublicFetcher):
                    def __init__(owner,**kwargs):
                        super().__init__(**kwargs);owner.rules_lock=RLock();owner.rules_failures={};owner.direct_hosts=set();owner.traces={}
                    def observe_response(owner,url,status,headers):
                        with owner.rules_lock:owner.traces[url]={'http_status':status,'content_type':headers.get('Content-Type') or headers.get('content-type',''),'download_bytes':0,'observed_at':time.monotonic()}
                    def observe_body(owner,url,downloaded):
                        with owner.rules_lock:owner.traces.setdefault(url,{})['download_bytes']=downloaded
                    def observation(owner,url):
                        with owner.rules_lock:return dict(owner.traces.get(url,{}))
                    def allowed(owner,url,cancel=None):
                        origin=urlsplit(url).netloc
                        with owner.rules_lock:
                            failed=owner.rules_failures.get(origin)
                            if failed and failed[0]>time.monotonic():raise failed[1]
                            try:return super(ImageFetcher,owner).allowed(url,cancel)
                            except MetadataError as error:
                                owner.rules_failures[origin]=(time.monotonic()+60,error);raise
                    def fetch(owner,url,*args,**kwargs):
                        from .network import fetch_response
                        import ipaddress
                        host=urlsplit(url).hostname or ''
                        try:address=ipaddress.ip_address(host)
                        except ValueError:address=None
                        if host in {'localhost','localhost.localdomain'} or address and not address.is_global:
                            raise MetadataError('不读取本机或内网图片',403,'restricted')
                        from copy import copy
                        routed=copy(owner);routed.proxy_hosts=(host,)
                        result=fetch_response(routed,url,*args,**kwargs)
                        with owner.rules_lock:
                            trace=owner.traces.setdefault(url,{'http_status':200,'content_type':result[1].get('Content-Type') or result[1].get('content-type','')})
                            trace.update(download_bytes=len(result[0]),returned_html=result[0].lstrip().lower().startswith((b'<html',b'<!doctype html')))
                        return result
                self.client=SourceHTTP(ImageFetcher(proxy=proxy,timeout=10,interval=1.2,retries=0))
                self.client_key=proxy
            return self.client

    def add(self,code,urls,source,referer,evidence=None):
        from .metadata import public_url
        source='r18local' if source=='rl8local' else source
        candidates=[]
        for value in (urls if isinstance(urls,list) else [])[:100]:
            if not isinstance(value,str) or not value.strip():continue
            value=value.strip();kind='';reason=''
            try:public_url(value)
            except MetadataError:kind='invalid_url';reason='图片 URL 无效，只允许公开 HTTP(S) 图片地址'
            else:
                cleaned=image_urls([value])
                if cleaned:value=cleaned[0]
                else:kind='placeholder';reason='来源地址明确标记为无效占位图片'
            if not any(v[0]==value for v in candidates):candidates.append((value,kind,reason))
        urls=[v[0] for v in candidates]
        with self.db.maintenance_lock,self.db.connect() as con:
            if not con.execute('SELECT 1 FROM works WHERE code=?',(code,)).fetchone():return []
            position=con.execute('SELECT COALESCE(MAX(position),-1)+1 FROM work_samples WHERE code=?',(code,)).fetchone()[0]
            for url,kind,reason in candidates:
                changed=con.execute('INSERT OR IGNORE INTO work_samples(code,position,url,source,referer) VALUES(?,?,?,?,?)',(code,position,url,source,referer)).rowcount
                if evidence and url in evidence.get('sample_urls',[]):
                    old=con.execute('SELECT diagnostics_json FROM work_samples WHERE code=? AND url=?',(code,url)).fetchone()
                    try:details=json.loads(old[0] or '{}')
                    except ValueError:details={}
                    details['identity_record']=evidence
                    from .sample_identity import evaluate
                    identity=evaluate(code,url,[evidence]);details.update(identity)
                    if evidence.get('linked_r18_record'):
                        linked=evidence['linked_r18_record'];details.update(record_cid=linked['record_cid'],database_code=linked.get('database_code'),cid_mapping_basis=linked['mapping_basis'])
                    con.execute('UPDATE work_samples SET diagnostics_json=? WHERE code=? AND url=?',(json.dumps(details,ensure_ascii=False),code,url))
                    if source=='r18local' and identity['identity_status']=='verified':
                        con.execute('UPDATE work_samples SET source=?,referer=? WHERE code=? AND url=?',(source,referer,code,url))
                if changed and kind:
                    diag={'source':source,'url':url,'http_status':None,'content_type':None,'download_bytes':0,'actual_format':None,'width':None,'height':None,'pillow_decoded':False,'thresholds':{'min_side':MIN_SIDE},'failure_kind':kind,'reason':reason}
                    con.execute("UPDATE work_samples SET state='failed',error=?,failure_kind=?,diagnostics_json=?,attempted_at=? WHERE code=? AND url=?",(reason,kind,json.dumps(diag,ensure_ascii=False),time.time(),code,url))
                    LOGGER.warning('Sample diagnostic %s',json.dumps(diag,ensure_ascii=False))
                position+=bool(changed)
            all_urls=[r[0] for r in con.execute('SELECT url FROM work_samples WHERE code=? ORDER BY position',(code,))]
            con.execute('UPDATE works SET sample_images=? WHERE code=?',(json.dumps(all_urls,ensure_ascii=False),code))
            return [dict(r) for r in con.execute('SELECT * FROM work_samples WHERE code=? ORDER BY position',(code,)) if r['url'] in urls]

    def file(self,row):
        if row['state']!='complete' or not re.fullmatch(r'[a-f0-9]{64}\.img',row['cache_name']):return None
        path=self.root/row['code']/row['cache_name']
        if not path.resolve().is_relative_to(self.root.resolve()) or not path.is_file() or path.is_symlink():return None
        stamp=(str(path),path.stat().st_mtime_ns,path.stat().st_size)
        with self.lock:
            if self.verified.get(stamp)==row['sha256']:return path,row['mime']
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=row['sha256']:return None
        try:validate_image(raw)
        except StudioError:return None
        with self.lock:
            if len(self.verified)>512:self.verified.clear()
            self.verified[stamp]=row['sha256']
        return path,row['mime']

    def cached_image(self,code,position):
        code=self.require(code)
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM work_samples WHERE code=? AND position=?',(code,position)).fetchone()
        if row:
            try:cached=self.file(row)
            except OSError:cached=None
            if cached:return cached
        raise StudioError('本地尚无这张剧照',404)

    def get(self,code,position,retry=False,request_cancel=None,upgrade_quality=False):
        code=self.require(code)
        cancelled=ImageRequestCancel(self.cancel,self.work_event(code))
        if request_cancel is not None:cancelled=ImageRequestCancel(cancelled,request_cancel)
        if cancelled.is_set():raise StudioError('作品剧照获取已停止',409)
        with self.lock:lock=self.locks.setdefault((code,position),Lock())
        with lock:
            if cancelled.is_set():raise StudioError('作品剧照获取已停止',409)
            with self.db.connect() as con:row=con.execute('SELECT * FROM work_samples WHERE code=? AND position=?',(code,position)).fetchone()
            if not row:raise StudioError('该作品没有这张剧照',404)
            row=dict(row);cached=self.file(row)
            if cached:
                if not upgrade_quality:return cached
                from .sample_quality import upgrade
                token=CANCEL.set(cancelled)
                try:return upgrade(self,row,cached)
                finally:CANCEL.reset(token)
            if row['state']=='duplicate':raise StudioError('重复图片已过滤',410)
            if row['state']=='failed' and not retry and time.time()-row['attempted_at']<300:raise StudioError(row['error'],502)
            if not self.settings.get().download_images:raise StudioError('图片下载已关闭，可在设置中启用',409)
            while not self.downloads.acquire(timeout=.2):
                if cancelled.is_set():raise StudioError('本页剧照请求已停止',409)
            token=CANCEL.set(cancelled)
            request_started=time.monotonic()
            diag={'input_code':code,'record_code':'','record_cid':'','image_cid':'','identity_status':'source_validated','source':'r18local' if row['source']=='rl8local' else row['source'],'url':row['url'],'http_status':None,'content_type':None,'download_bytes':0,'actual_format':None,'width':None,'height':None,'pillow_decoded':False,'thresholds':{'min_side':MIN_SIDE}}
            try:
                if cancelled.is_set():raise StudioError('本页剧照请求已停止',409)
                from .metadata import public_url
                try:public_url(row['url'])
                except MetadataError:raise SampleError('invalid_url','图片 URL 无效，只允许公开 HTTP(S) 地址',dict(diag,failure_kind='invalid_url',reason='图片 URL 无效')) from None
                if not image_urls([row['url']]):raise SampleError('placeholder','来源地址标记为无效占位图片',dict(diag,failure_kind='placeholder',reason='无效占位图片'))
                raw,headers,_=self.http().get(row['url'],MAX_BYTES,headers={'Referer':row['referer'] if row['referer'].startswith(('https://','http://')) else 'https://www.dmm.co.jp/','Accept':'image/*'})
                diag.update(http_status=200,content_type=headers.get('Content-Type') or headers.get('content-type',''),download_bytes=len(raw))
                matched=True
                try:record=json.loads(row['diagnostics_json'] or '{}').get('identity_record')
                except ValueError:record=None
                if (row['source'] in {'r18local','rl8local','r18dev'} and urlsplit(row['url']).hostname in {'pics.dmm.co.jp','pics.dmm.com'}) or (row['source'] in {'jav321','avgood'} and record):
                    from .sample_identity import evaluate
                    records=self.identity_records(code)
                    if record:records=[record,*records];diag['identity_record']=record
                    identity=evaluate(code,row['url'],records);diag.update(identity);diag['source']='r18local' if row['source']=='rl8local' else row['source'];diag['match_evidence']=identity['identity_basis']
                    if record and record.get('linked_r18_record'):
                        linked=record['linked_r18_record'];diag.update(record_cid=linked['record_cid'],database_code=linked.get('database_code'),cid_mapping_basis=linked['mapping_basis'])
                    if identity['identity_status']!='verified':
                        validate_image(raw,diag,True)
                        kind='identity_pending' if identity['identity_status']=='pending' else 'unmatched'
                        raise SampleError(kind,'归属待确认：'+identity['identity_basis'] if kind=='identity_pending' else '拒绝关联：'+identity['identity_basis'],dict(diag,failure_kind=kind,reason=identity['identity_basis']))
                else:diag['match_evidence']='来源已核对的作品剧照列表'
                mime,w,h,pixels=validate_image(raw,diag,matched)
                if cancelled.is_set():raise StudioError('本页剧照请求已停止',409)
                raw,preview_mime=static_preview(raw,diag['actual_format']);mime=preview_mime or mime
                digest=hashlib.sha256(raw).hexdigest()
                with self.db.maintenance_lock,self.db.connect() as con:
                    if not con.execute('SELECT 1 FROM works WHERE code=?',(code,)).fetchone():raise StudioError('作品已删除，停止保存剧照',404)
                    duplicate=con.execute("SELECT position FROM work_samples WHERE code=? AND pixel_hash=? AND state='complete' AND position<>? ORDER BY position LIMIT 1",(code,pixels,position)).fetchone()
                    if duplicate:
                        con.execute("UPDATE work_samples SET state='duplicate',error='相同图片已过滤',attempted_at=? WHERE code=? AND position=?",(time.time(),code,position))
                        diag.update(failure_kind='duplicate',reason='解码后的像素与已缓存剧照相同，已过滤重复图片')
                    else:
                        folder=self.root/code
                        if not folder.resolve().is_relative_to(self.root.resolve()):raise StudioError('剧照缓存路径无效',422)
                        folder.mkdir(parents=True,exist_ok=True)
                        name=hashlib.sha256(row['url'].encode()).hexdigest()+'.img';path=folder/name;tmp=folder/(uuid4().hex+'.part')
                        try:tmp.write_bytes(raw);tmp.replace(path)
                        finally:tmp.unlink(missing_ok=True)
                        con.execute("UPDATE work_samples SET state='complete',cache_name=?,mime=?,width=?,height=?,byte_size=?,sha256=?,pixel_hash=?,error='',attempted_at=? WHERE code=? AND position=?",(name,mime,w,h,len(raw),digest,pixels,time.time(),code,position))
                    con.execute('UPDATE work_samples SET diagnostics_json=?,failure_kind=?,quality=? WHERE code=? AND position=?',(json.dumps(diag,ensure_ascii=False),diag.get('failure_kind',''),diag.get('quality',''),code,position))
                LOGGER.info('Sample diagnostic %s',json.dumps(diag,ensure_ascii=False))
                if duplicate:raise SampleError('duplicate','重复图片已过滤',diag,410)
                LOGGER.info('Sample cached code=%s position=%s dimensions=%sx%s bytes=%s',code,position,w,h,len(raw))
                if not upgrade_quality:return path,mime
                from .sample_quality import upgrade
                with self.db.connect() as con:updated=dict(con.execute('SELECT * FROM work_samples WHERE code=? AND position=?',(code,position)).fetchone())
                return upgrade(self,updated,(path,mime),locked=True)
            except (SourceError,StudioError,MetadataError,OSError) as error:
                if cancelled.is_set():raise StudioError('本页剧照请求已取消，未记为图片失效',409) from None
                if not isinstance(error,SampleError):
                    observe=getattr(self.http().fetcher,'observation',None)
                    if observe:
                        observed=observe(row['url'])
                        if observed.get('observed_at',0)>=request_started:diag.update(observed)
                    diag['transport_status']=getattr(error,'status',None)
                    kind=network_failure(error)
                    if diag.get('returned_html') and diag.get('http_status')==200:kind='html'
                    host=urlsplit(row['url']).hostname or ''
                    reason=str(error)
                    if kind=='cooldown':reason='图片服务器 '+host+' 正在冷却，尚未发送图片请求；本地资料未受影响，稍后可重试'
                    diag.update(failure_kind=kind,reason=reason,download_host=host,metadata_source=diag['source'])
                else:diag=error.diagnostics
                if not isinstance(error,StudioError) or error.status!=410:
                    with self.db.connect() as con:con.execute("UPDATE work_samples SET state='failed',error=?,attempted_at=?,diagnostics_json=?,failure_kind=?,width=?,height=?,byte_size=? WHERE code=? AND position=?",(diag.get('reason',str(error))[:300],time.time(),json.dumps(diag,ensure_ascii=False),diag['failure_kind'],diag.get('width') or 0,diag.get('height') or 0,diag.get('download_bytes') or 0,code,position))
                    if diag['failure_kind']=='identity_pending':
                        with self.db.connect() as con:con.execute("UPDATE work_samples SET state='candidate' WHERE code=? AND position=?",(code,position))
                LOGGER.warning('Sample diagnostic %s',json.dumps(diag,ensure_ascii=False))
                if isinstance(error,StudioError):raise
                raise StudioError(diag.get('reason',str(error)),502) from None
            finally:CANCEL.reset(token);self.downloads.release()

    def status(self,code,include_diagnostics=True):
        code=self.require(code)
        with self.db.connect() as con:
            rows=[dict(r) for r in con.execute("SELECT * FROM work_samples WHERE code=? ORDER BY source NOT IN ('r18local','rl8local'),position",(code,))]
            scan=con.execute('SELECT * FROM work_sample_scans WHERE code=?',(code,)).fetchone()
        # Prefer a page-declared same-frame fallback over its failed/pending DMM
        # address. Preserve historical rows and evidence; never guess a mirror.
        replacements={}
        for row in rows:
            if row['source']!='jav321' or row['state'] not in {'pending','complete'}:continue
            try:record=json.loads(row.get('diagnostics_json') or '{}').get('identity_record',{})
            except ValueError:continue
            from .sample_identity import evaluate
            p=urlsplit(row['url']);cid=record.get('record_cid','')
            frame=re.fullmatch(r'/digital/(?:video|amateur)/([^/]+)/([^/]+)jp-\d+\.(?:jpe?g|png|webp)',p.path,re.I)
            if not frame or frame[1]!=cid or frame[2]!=cid or evaluate(code,row['url'],[record])['identity_status']!='verified':continue
            if p.hostname!=urlsplit(record.get('record_id','')).hostname:continue
            replacements[p.path]=row['position']
        superseded={row['position'] for row in rows if urlsplit(row['url']).hostname in {'pics.dmm.co.jp','pics.dmm.com'} and row['state']!='complete' and urlsplit(row['url']).path in replacements}
        items=[];ready=0;low=0;failure_counts={};diagnostics=[]
        for row in rows:
            try:d=json.loads(row.get('diagnostics_json') or '{}') if include_diagnostics else {}
            except ValueError:d={}
            d.update(index=row['position'],source='r18local' if row['source']=='rl8local' else row['source'],url=row['url'],state=row['state'])
            if '冷却' in row['error']:
                d.update(failure_kind='cooldown',download_host=urlsplit(row['url']).hostname,reason='图片服务器 '+(urlsplit(row['url']).hostname or '')+' 正在冷却，尚未下载；本地资料未受影响，稍后可重试')
            if row['position'] in superseded:d.update(state='fallback_available',reason='已找到同一作品、同一剧照的公开备用地址，改用 Jav321 按需加载',failure_kind='')
            d.setdefault('http_status',None);d.setdefault('content_type',None);d.setdefault('download_bytes',row['byte_size']);d.setdefault('actual_format',None);d.setdefault('width',row['width'] or None);d.setdefault('height',row['height'] or None);d.setdefault('pillow_decoded',None);d.setdefault('thresholds',{'min_side':MIN_SIDE})
            if row['cache_name']:d['local_path']=str(self.root/code/row['cache_name'])
            if include_diagnostics:
                record=d.get('identity_record')
                if record:d['identity_record']={k:v for k,v in record.items() if k!='sample_urls'}
                diagnostics.append(d)
            if row['position'] in superseded:continue
            if row['state'] in {'failed','candidate'}:
                kind='cooldown' if '冷却' in row['error'] else row.get('failure_kind') or ('timeout' if '超时' in row['error'] else 'legacy_unknown')
                failure_counts[kind]=failure_counts.get(kind,0)+1
            if row['state'] in {'failed','duplicate','candidate'}:continue
            cached=bool(self.file(row));ready+=cached
            is_low=row.get('quality')=='low' or bool(cached and (row['width']<480 or row['height']<300));low+=bool(cached and is_low)
            items.append({'index':row['position'],'state':'complete' if cached else 'pending','width':row['width'],'height':row['height'],'source':'r18local' if row['source']=='rl8local' else row['source'],
                          'quality':'low' if is_low else 'normal',
                          'image_url':'/api/library/works/'+quote(code,safe='')+'/samples/'+str(row['position'])+'?v=hd1-'+(row['sha256'][:12] or 'pending')+'-'+str(int(row['attempted_at'] or 0))})
        task=self.tasks.get(code);running=bool(task and not task.done())
        raw_errors=json.loads(scan['errors_json']) if scan else [];errors=[];seen=set()
        for entry in raw_errors:
            entry=dict(entry);entry['source']='r18local' if entry.get('source')=='rl8local' else entry.get('source','gallery')
            if '冷却' in entry.get('message',''):
                entry['kind']='cooldown'
                host=entry.get('host') or next((urlsplit(r['url']).hostname for r in rows if r['source'] in {entry['source'],'rl8local'}),'')
                entry['host']=host
                entry['message']='图片服务器 '+host+' 正在冷却，未继续请求；本地 R18 查询不受影响' if entry['source']=='r18local' else '图片服务器 '+host+' 正在冷却，稍后可重试'
            key=(entry.get('source'),entry.get('host'),entry.get('message'))
            if key not in seen:errors.append(entry);seen.add(key)
        failed=sum(r['state']=='failed' and r['position'] not in superseded for r in rows)
        return {'code':code,'state':'running' if running else 'ready' if ready else 'pending' if items else 'unavailable' if errors or failed else 'empty',
                'items':items,'cached_count':ready,'candidate_count':len(items),'failed_count':failed,'duplicate_count':sum(r['state']=='duplicate' for r in rows),
                'low_resolution_count':low,'fallback_count':len(superseded),'failure_counts':failure_counts,'failure_labels':LABELS,'diagnostics':diagnostics,'validation_version':2,
                'checked_at':scan['checked_at'] if scan else None,'errors':errors,'prefetch':self.prefetch_progress.get(code),
                'message':'剧照正在按需获取，已验证 '+str(ready)+' 张' if running or items else '暂未取得可验证的官方剧照，可稍后重新获取。'}

    async def start(self,code,force=False,include_diagnostics=True,prefetch=False):
        code=self.require(code)
        if code in self.deleting:raise StudioError('作品正在删除，已停止剧照获取',409)
        existing=self.tasks.get(code)
        if existing and not existing.done():return await asyncio.to_thread(self.status,code,include_diagnostics)
        with self.db.connect() as con:
            scan=con.execute('SELECT checked_at FROM work_sample_scans WHERE code=?',(code,)).fetchone()
            revision=con.execute('SELECT value FROM studio_settings WHERE key=?',('sample-discovery-revision:'+code,)).fetchone()
        status=await asyncio.to_thread(self.status,code,include_diagnostics)
        if not force and status['cached_count'] and (not prefetch or status['cached_count']==status['candidate_count']):return status
        if not self.settings.get().download_images:raise StudioError('图片下载已关闭，可在设置中启用；现有封面与资料已保留',409)
        ttl=86400 if status['cached_count'] else 900
        old_identity=any(d.get('state')=='failed' and d.get('failure_kind')=='unmatched' and not d.get('identity_status') for d in status['diagnostics'])
        old_pipeline=(not status['cached_count'] or status['failed_count']) and (not revision or revision[0]!=DISCOVERY_REVISION)
        warm_scan=bool(not force and scan and time.time()-scan[0]<ttl and not old_identity and not old_pipeline)
        if warm_scan and (not prefetch or not status['candidate_count']):return status
        if code in self.deleting:raise StudioError('作品正在删除，已停止剧照获取',409)
        existing=self.tasks.get(code)
        if existing and not existing.done():return await asyncio.to_thread(self.status,code,include_diagnostics)
        if old_identity:
            with self.db.connect() as con:con.execute("UPDATE work_samples SET state='pending',attempted_at=0 WHERE code=? AND failure_kind='unmatched'",(code,))
        if len([t for t in self.tasks.values() if not t.done()])>=(32 if prefetch else 8):raise StudioError('剧照队列已满，请稍后重试',429)
        if force:
            with self.lock:self.identity_cache={key:value for key,value in self.identity_cache.items() if key[-1]!=code}
            with self.db.connect() as con:
                for row in con.execute("SELECT code,url,diagnostics_json FROM work_samples WHERE code=? AND quality='low'",(code,)).fetchall():
                    try:diag=json.loads(row['diagnostics_json'] or '{}')
                    except ValueError:diag={}
                    diag.pop('quality_checked_at',None)
                    con.execute('UPDATE work_samples SET diagnostics_json=? WHERE code=? AND url=?',(json.dumps(diag,ensure_ascii=False),code,row['url']))
                failed=[r[0] for r in con.execute("SELECT url FROM work_samples WHERE code=? AND state IN ('failed','candidate')",(code,))]
                con.execute("UPDATE work_samples SET state='pending',error='',attempted_at=0 WHERE code=? AND state IN ('failed','candidate')",(code,))
            for url in failed:self.http().invalidate(url)
        async def run():
            from .request_manager import REFRESH
            refresh_token=REFRESH.set(force)
            try:
                cancelled=ImageRequestCancel(self.cancel,self.work_event(code))
                if not cancelled.is_set() and (force or not warm_scan and (old_pipeline or not prefetch or not status['candidate_count'])):
                    async with self.queue:await asyncio.to_thread(self.discover,code,force)
                if prefetch and not cancelled.is_set():
                    with self.db.connect() as con:rows=con.execute("SELECT position FROM work_samples WHERE code=? AND state IN ('pending','complete','failed') ORDER BY source NOT IN ('r18local','rl8local'),position",(code,)).fetchall()
                    self.prefetch_progress[code]={'done':0,'total':len(rows),'failed':0}
                    for i,row in enumerate(rows):
                        if cancelled.is_set():break
                        try:
                            async with self.prefetch_slots:await asyncio.to_thread(self.get,code,row[0],False,cancelled,bool(force))
                        except Exception:
                            if cancelled.is_set():break
                            self.prefetch_progress[code]['failed']+=1
                        self.prefetch_progress[code]['done']=i+1
            except Exception as error:
                LOGGER.warning('Sample discovery failed code=%s error_type=%s',code,type(error).__name__)
                with self.db.connect() as con:
                    if con.execute('SELECT 1 FROM works WHERE code=?',(code,)).fetchone():con.execute('INSERT OR REPLACE INTO work_sample_scans VALUES(?,?,?)',(code,time.time(),json.dumps([{'source':'gallery','message':'剧照查询失败，可重新获取'}],ensure_ascii=False)))
            finally:REFRESH.reset(refresh_token)
        self.tasks={k:t for k,t in self.tasks.items() if not t.done()}
        self.tasks[code]=asyncio.create_task(run())
        return await asyncio.to_thread(self.status,code,include_diagnostics)

    def discover(self,code,force=False):
        errors=[];attempts=0;token=CANCEL.set(ImageRequestCancel(self.cancel,self.work_event(code)));deadline=DEADLINE.set(time.monotonic()+90)
        try:
            route=WorkRoute(self.multi,code);private=route.local
            with self.db.connect() as con:
                row=con.execute('SELECT sample_images,metadata_source_url,metadata_source_name FROM works WHERE code=?',(code,)).fetchone()
            if not row:return
            checked=set()
            def usable(rows):
                # Confirm actual bytes before calling a source usable; other thumbnails are lazy.
                rows=sorted(rows,key=lambda item:item['state']!='complete')
                for item in rows[:2]:
                    if CANCEL.get().is_set() or time.monotonic()>=DEADLINE.get():return False
                    if item['url'] in checked:continue
                    checked.add(item['url'])
                    try:self.get(code,item['position'],force);return True
                    except StudioError as e:
                        entry={'source':'r18local' if item['source']=='rl8local' else item['source'],'host':urlsplit(item['url']).hostname,'message':str(e)[:200]}
                        if entry not in errors:errors.append(entry)
                        if '冷却' in str(e):break
                return False
            if private:
                private_budget=DEADLINE.set(min(DEADLINE.get(),time.monotonic()+35))
                try:
                    records=self.identity_records(code)
                    for identity in records:
                        urls=identity['sample_urls']
                        if urls and usable(self.add(code,urls,'r18local','private-r18://work/'+quote(identity['record_cid'],safe=''),identity)):
                            return
                    if not any(record['sample_urls'] for record in records):
                        from .metasources.r18local import R18Local
                        R18Local(private).lookup_samples(code)
                except (SourceError,MetadataError,StudioError,OSError,ValueError) as error:
                    errors.append({'source':'r18local','message':str(error)[:200]})
                finally:DEADLINE.reset(private_budget)
            try:stored=json.loads(row['sample_images'] or '[]')
            except ValueError:stored=[]
            if stored:
                stored_rows=self.add(code,stored,row['metadata_source_name'] or 'local',row['metadata_source_url'])
                if not force and not any(item['state']=='failed' for item in stored_rows) and usable(stored_rows):return
            evidence=[]
            if private:
                try:evidence=route.r18()
                except (StudioError,OSError,SourceError):pass
            for provider in route.network(evidence,{'sample_images'}):
                if CANCEL.get().is_set() or time.monotonic()>=DEADLINE.get() or attempts>=5:break
                key=provider['id'];attempts+=1
                try:
                    record=route.lookup({**provider,'fields':{'sample_images'}},evidence)
                    if record.sample_identity.get('corroboration') and private:
                        from .sample_identity import corroborate_local
                        mapped=corroborate_local(private,code,record.sample_identity)
                        if mapped:
                            record.sample_identity['linked_r18_record']=mapped[0]
                            path=Path(private['database_path']);cache_key=(str(path),path.stat().st_mtime_ns,code)
                            with self.lock:self.identity_cache[cache_key]=[*self.identity_cache.get(cache_key,[]),*mapped]
                    rows=self.add(code,record.sample_images,key,record.source_url,record.sample_identity)
                    if rows and usable(rows):break
                    if not rows:
                        errors.append({'source':key,'kind':'no_samples','message':'作品已找到，但资料中没有明确发布的剧照地址'})
                        LOGGER.info('Sample source result input=%s source=%s matched_code=%s cid=%s state=no_samples',code,key,record.code,record.sample_identity.get('record_cid',''))
                except (SourceError,MetadataError,StudioError) as error:
                    errors.append({'source':key,'message':str(error)[:200]})
                    LOGGER.warning('Sample source unavailable code=%s source=%s kind=%s',code,key,getattr(error,'kind',type(error).__name__))
        finally:
            with self.db.maintenance_lock,self.db.connect() as con:
                if con.execute('SELECT 1 FROM works WHERE code=?',(code,)).fetchone():con.execute('INSERT OR REPLACE INTO work_sample_scans VALUES(?,?,?)',(code,time.time(),json.dumps(errors,ensure_ascii=False)))
                con.execute('INSERT INTO studio_settings(key,value) SELECT ?,? WHERE EXISTS(SELECT 1 FROM works WHERE code=?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('sample-discovery-revision:'+code,DISCOVERY_REVISION,code))
            DEADLINE.reset(deadline);CANCEL.reset(token)

    async def close(self):
        self.cancel.set()
        if self.tasks:await asyncio.gather(*self.tasks.values(),return_exceptions=True)
