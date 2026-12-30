"""Persistent public-network cache, host scheduler, robots policy and circuit breaker.

All data lives beside the library in its own SQLite/cache directory. No user
catalogue or R18 table is altered. Locks/leases also coordinate app processes.
"""
from __future__ import annotations
import hashlib,io,json,logging,re,sqlite3,threading,time,uuid
from concurrent.futures import Future,TimeoutError as FutureTimeout
from contextlib import contextmanager
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
from urllib.robotparser import RobotFileParser

log=logging.getLogger('av.online')
REFRESH=__import__('contextvars').ContextVar('public_network_refresh',default=False)
CACHE_MAX_AGE=__import__('contextvars').ContextVar('public_network_cache_max_age',default=None)
_global_lock=threading.Lock();_managers={};_active=None

def error(message,status=502,kind='network_error',headers=None):
    from .metadata import MetadataError
    result=MetadataError(message,status,kind);result.headers=headers or {};return result

def service_key(url,aliases=None):
    host=(urlsplit(url).hostname or '').lower().rstrip('.')
    # Explicit service boundaries, not an unsafe "last two labels" heuristic.
    aliases=aliases or {}
    if host in aliases:return aliases[host]
    for family in ('dmm.co.jp','dmm.com','wikipedia.org','wikimedia.org','javbus.com','javdb.com','jav321.com','avgood.com','r18.dev','libredmm.com','seesaawiki.jp'):
        if host==family or host.endswith('.'+family):return 'dmm-public' if family in {'dmm.co.jp','dmm.com'} else family
    return host.removeprefix('www.')

def health_key(url):
    return (urlsplit(url).hostname or '').lower().rstrip('.')

def health_entry(url,states,aliases,now):
    host=health_key(url);group=service_key(url,aliases)
    inherited=states.get(group,{})
    if group!=host and (inherited.get('manual_required') or inherited.get('cooldown_until',0)>now):
        return group,inherited
    return host,states.get(host,{})

def safe_url(url):
    p=urlsplit(url)
    query=[(k,'[redacted]' if re.search('token|key|secret|auth|cookie|sign|pass|credential',k,re.I) else v) for k,v in parse_qsl(p.query,keep_blank_values=True)]
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(query),''))

def get_manager():
    global _active
    with _global_lock:
        if _active is not None:return _active
    from project_runtime import DEFAULT_DATA_DIR
    return configure(DEFAULT_DATA_DIR/'network')

def configure(root):
    global _active
    key=str(Path(root).resolve())
    with _global_lock:
        if key not in _managers:_managers[key]=RequestManager(Path(root))
        _active=_managers[key];return _active

class RequestManager:
    defaults={'interval':5.0,'negative_ttl':604800,'metadata_ttl':2592000,'image_ttl':31536000,
              'robots_ttl':86400,'retries':1,'failure_threshold':3,'cooldown':300,'sites':{},'aliases':{}}
    def __init__(self,root,clock=None,wait=None):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True);self.path=self.root/'requests.sqlite3'
        self.bodies=self.root/'bodies';self.bodies.mkdir(exist_ok=True)
        self.clock=clock or time.time;self.wait=wait;self.lock=threading.RLock();self.inflight={};self.hits=0;self.merges=0
        self.instance=uuid.uuid4().hex;self.cache_lock=threading.RLock()
        self.local=threading.local()
        with self.connect() as con:
            con.execute('PRAGMA journal_mode=WAL')
            con.executescript('''
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS responses(key TEXT PRIMARY KEY,site TEXT NOT NULL,url TEXT NOT NULL,method TEXT NOT NULL,
                status INTEGER NOT NULL,headers TEXT NOT NULL,body_hash TEXT NOT NULL,byte_size INTEGER NOT NULL,
                fetched_at REAL NOT NULL,expires_at REAL NOT NULL,validation TEXT NOT NULL,final_url TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS response_urls ON responses(url,expires_at);
            CREATE TABLE IF NOT EXISTS negative_cache(key TEXT PRIMARY KEY,site TEXT NOT NULL,expires_at REAL NOT NULL,reason TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS health(site TEXT PRIMARY KEY,state TEXT NOT NULL,failures INTEGER NOT NULL DEFAULT 0,
                cooldown_until REAL NOT NULL DEFAULT 0,manual_required INTEGER NOT NULL DEFAULT 0,
                last_started REAL NOT NULL DEFAULT 0,last_error TEXT NOT NULL DEFAULT '',status INTEGER,updated_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS robots(origin TEXT PRIMARY KEY,text TEXT NOT NULL,state TEXT NOT NULL,fetched_at REAL NOT NULL,expires_at REAL NOT NULL,error TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS leases(key TEXT PRIMARY KEY,owner TEXT NOT NULL,expires_at REAL NOT NULL);
            ''')
    @contextmanager
    def connect(self):
        con=sqlite3.connect(self.path,timeout=10);con.row_factory=sqlite3.Row
        try:
            con.execute('PRAGMA busy_timeout=10000')
            with con:yield con
        finally:con.close()
    def config(self,values=None):
        with self.connect() as con:
            row=con.execute("SELECT value FROM settings WHERE key='policy'").fetchone()
            cfg={**self.defaults,**(json.loads(row[0]) if row else {})}
            if values is not None:
                cfg.update({k:v for k,v in values.items() if k in self.defaults})
                for name in ('interval','negative_ttl','metadata_ttl','image_ttl','robots_ttl','cooldown'):cfg[name]=float(cfg[name])
                for name in ('retries','failure_threshold'):
                    if float(cfg[name])!=int(cfg[name]):raise ValueError('重试和失败次数必须为整数')
                    cfg[name]=int(cfg[name])
                if not 5<=float(cfg['interval'])<=3600:raise ValueError('全局默认间隔不得低于 5 秒')
                if not 0<=int(cfg['retries'])<=2 or not 1<=int(cfg['failure_threshold'])<=10:raise ValueError('重试或熔断设置无效')
                for name in ('negative_ttl','metadata_ttl','image_ttl','robots_ttl','cooldown'):
                    if not 1<=float(cfg[name])<=31536000:raise ValueError('缓存及冷却时间无效')
                if not isinstance(cfg['sites'],dict) or not isinstance(cfg['aliases'],dict):raise ValueError('站点配置必须是对象')
                for host,policy in cfg['sites'].items():
                    if not isinstance(host,str) or not re.fullmatch('[a-z0-9][a-z0-9.-]{0,252}',host) or not isinstance(policy,dict) or not 5<=float(policy.get('interval',5))<=86400:raise ValueError('站点名称或间隔无效；单站间隔不得低于 5 秒')
                    if 'enabled' in policy and not isinstance(policy['enabled'],bool):raise ValueError('站点开关必须是布尔值')
                    policy['interval']=float(policy.get('interval',5))
                if any(not isinstance(a,str) or not isinstance(b,str) or not re.fullmatch('[a-z0-9][a-z0-9.-]{0,252}',a) or not re.fullmatch('[a-z0-9][a-z0-9.-]{0,252}',b) for a,b in cfg['aliases'].items()):raise ValueError('服务别名无效')
                con.execute("INSERT OR REPLACE INTO settings VALUES('policy',?)",(json.dumps(cfg),))
        return cfg
    def key(self,url,method,headers,data):
        # Credentials/Referer/Range are hashed into the variant identity, never logged.
        values=[url,method,{str(k).lower():str(v) for k,v in (headers or {}).items() if str(k).lower() not in {'user-agent','host'}},data]
        return hashlib.sha256(json.dumps(values,sort_keys=True,default=str,ensure_ascii=False).encode()).hexdigest()
    def _cached(self,key,limit,allow_negative=True,owner=None):
        with self.connect() as con:row=con.execute('SELECT * FROM responses WHERE key=?',(key,)).fetchone()
        if row and row['expires_at']<=self.clock():
            health=self._health(row['site'])
            if not (200<=row['status']<300 and (health['manual_required'] or health['cooldown_until']>self.clock())):row=None
        maximum_age=CACHE_MAX_AGE.get()
        if row and row['validation'] not in {'robots','decoded_image'} and urlsplit(row['url']).path!='/robots.txt' and 200<=row['status']<300 and maximum_age is not None and self.clock()-row['fetched_at']>max(0,maximum_age):
            health=self._health(row['site'])
            if not (health['manual_required'] or health['cooldown_until']>self.clock()):row=None
        if not row:
            with self.connect() as con:negative=con.execute('SELECT 1 FROM negative_cache WHERE key=? AND expires_at>?',(key,self.clock())).fetchone()
            if negative and allow_negative:raise error('已命中资源不存在缓存（HTTP 404）',404,'not_found')
            return None
        if row['status']==404:
            if allow_negative:raise error('已命中资源不存在缓存（HTTP 404）',404,'not_found')
            return None
        if row['byte_size']>limit:raise error('缓存响应超过本次大小限制',422,'oversized')
        path=self.bodies/(row['body_hash']+'.bin')
        try:raw=path.read_bytes()
        except OSError:return None
        if len(raw)!=row['byte_size'] or hashlib.sha256(raw).hexdigest()!=row['body_hash']:
            log.warning('Network cache integrity failed key=%s',key[:12]);return None
        self.hits+=1;log.debug('Network cache hit site=%s key=%s',row['site'],key[:12])
        headers=json.loads(row['headers'])
        if owner is not None:
            observer=getattr(owner,'observe_response',None)
            if observer:observer(row['final_url'],row['status'],headers)
            observer=getattr(owner,'observe_body',None)
            if observer:observer(row['final_url'],len(raw))
        if row['status'] in {301,302,303,307,308}:return row['status'],headers,raw,row['final_url']
        return raw,headers,row['final_url']
    def invalidate(self,url):
        with self.connect() as con:
            con.execute('DELETE FROM negative_cache WHERE key IN (SELECT key FROM responses WHERE url=?)',(safe_url(url),))
            con.execute('DELETE FROM responses WHERE url=?',(safe_url(url),))
    def has_cached_url(self,url):
        with self.connect() as con:rows=con.execute('SELECT site,expires_at FROM responses WHERE url=? AND status BETWEEN 200 AND 299',(safe_url(url),)).fetchall()
        for row in rows:
            if row['expires_at']>self.clock():return True
            state=self._health(row['site'])
            if state['manual_required'] or state['cooldown_until']>self.clock():return True
        return False
    def _store(self,key,site,url,method,status,headers,body,ttl,validation,final):
        with self.cache_lock:return self._store_locked(key,site,url,method,status,headers,body,ttl,validation,final)

    def _store_locked(self,key,site,url,method,status,headers,body,ttl,validation,final):
        with self.connect() as con:
            if status==404:
                con.execute('INSERT OR REPLACE INTO negative_cache VALUES(?,?,?,?)',(key,site,self.clock()+ttl,'http_404'))
                old=con.execute('SELECT 1 FROM responses WHERE key=? AND status BETWEEN 200 AND 299',(key,)).fetchone()
                if old:return
            else:con.execute('DELETE FROM negative_cache WHERE key=?',(key,))
        digest=hashlib.sha256(body).hexdigest() if status!=404 else ''
        if digest:
            path=self.bodies/(digest+'.bin')
            if not path.exists():
                temporary=self.bodies/(digest+'.'+uuid.uuid4().hex+'.part')
                try:temporary.write_bytes(body);temporary.replace(path)
                finally:temporary.unlink(missing_ok=True)
        # Cookies and authentication response headers are never retained.
        saved={k:v for k,v in headers.items() if k.lower() in {'content-type','content-length','etag','last-modified','accept-ranges','content-range','access-control-allow-origin','location'}}
        with self.connect() as con:
            con.execute('INSERT OR REPLACE INTO responses VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (key,site,safe_url(url),method,status,json.dumps(saved),digest,len(body),self.clock(),self.clock()+ttl,validation,final))
        log.info('Network cache updated site=%s key=%s status=%s bytes=%s',site,key[:12],status,len(body))
    def _checkpoint(self,cancel):
        if getattr(self.local,'leases',None) and self.clock()-getattr(self.local,'renewed',0)>30:
            with self.connect() as con:
                for key,owner in self.local.leases:con.execute('UPDATE leases SET expires_at=? WHERE key=? AND owner=?',(self.clock()+120,key,owner))
            self.local.renewed=self.clock()
        if cancel is not None and cancel.is_set():raise error('网络任务已取消',499,'cancelled')
        from .metasources.budget_context import DEADLINE
        if DEADLINE.get() is not None and time.monotonic()>=DEADLINE.get():raise error('查询总时间预算已用完',504,'timeout')
    def _wait(self,seconds,cancel):
        end=self.clock()+seconds
        while self.clock()<end:
            self._checkpoint(cancel);step=min(.2,end-self.clock())
            if self.wait:self.wait(step)
            elif cancel is not None:cancel.wait(step)
            else:time.sleep(step)
    @contextmanager
    def lease(self,key,cancel):
        owner=self.instance+':'+uuid.uuid4().hex
        while True:
            self._checkpoint(cancel)
            with self.connect() as con:
                con.execute('BEGIN IMMEDIATE')
                row=con.execute('SELECT owner,expires_at FROM leases WHERE key=?',(key,)).fetchone()
                if not row or row['expires_at']<=self.clock():
                    con.execute('INSERT OR REPLACE INTO leases VALUES(?,?,?)',(key,owner,self.clock()+120));acquired=True
                else:acquired=False
            if acquired:break
            self._wait(.1,cancel)
        if not hasattr(self.local,'leases'):self.local.leases=[]
        self.local.leases.append((key,owner));self.local.renewed=self.clock()
        try:yield
        finally:
            self.local.leases.remove((key,owner))
            with self.connect() as con:con.execute('DELETE FROM leases WHERE key=? AND owner=?',(key,owner))
    def _health(self,site):
        with self.connect() as con:row=con.execute('SELECT * FROM health WHERE site=?',(site,)).fetchone()
        return dict(row) if row else {'site':site,'state':'normal','failures':0,'cooldown_until':0,'manual_required':0,'last_started':0,'last_error':'','status':None}
    def _update_health(self,site,**values):
        state={**self._health(site),**values,'updated_at':self.clock()}
        with self.connect() as con:con.execute('INSERT OR REPLACE INTO health VALUES(?,?,?,?,?,?,?,?,?)',tuple(state[k] for k in ('site','state','failures','cooldown_until','manual_required','last_started','last_error','status','updated_at')))
    def _available(self,host,group=None):
        policy=self.config()['sites']
        for key in dict.fromkeys((host,group or host)):
            if policy.get(key,{}).get('enabled') is False:raise error('该站已禁止自动访问',403,'robots_forbidden')
            state=self._health(key)
            if state['manual_required']:raise error('来源已暂停自动访问，需要人工核对访问规则后重新启用',state['status'] or 403,state['state'])
            if state['cooldown_until']>self.clock():
                log.info('Network cooldown host=%s site=%s remaining=%s',host,key,round(state['cooldown_until']-self.clock()))
                raise error('远程主机 '+host+' 处于冷却期，继续使用已有缓存',state['status'] or 503,'cooldown')
    @staticmethod
    def retry_after(headers,now):
        value=next((v for k,v in headers.items() if k.lower()=='retry-after'),'')
        try:return max(0,float(value))
        except (ValueError,TypeError):
            try:return max(0,parsedate_to_datetime(value).timestamp()-now)
            except (ValueError,TypeError,OverflowError):return 0
    def _failure(self,site,caught,cfg):
        status=getattr(caught,'status',502);kind=getattr(caught,'kind','network_error');state=self._health(site);count=state['failures']+1
        if kind in {'cancelled','not_found','oversized','invalid_request','cooldown','invalid_image'}:return
        if status in {401,403} or kind in {'restricted','robots_forbidden'}:
            self._update_health(site,state='robots_forbidden' if kind=='robots_forbidden' else 'restricted',manual_required=1,failures=count,status=status,last_error=str(caught));return
        if status==429:
            cooldown=max(60,self.retry_after(getattr(caught,'headers',{}),self.clock()))
            self._update_health(site,state='cooldown',cooldown_until=self.clock()+cooldown,failures=count,status=429,last_error='HTTP 429 / Retry-After');return
        self._update_health(site,state='timeout' if kind=='timeout' else 'temporary_failure',failures=count,status=status,
            cooldown_until=self.clock()+cfg['cooldown'] if count>=cfg['failure_threshold'] else 0,last_error=str(caught))
    def rules(self,owner,url,cancel=None):
        """Shared persisted robots check. Unknown rules fail closed, never allow by 200 alone."""
        cfg=self.config();site=health_key(url);group=service_key(url,cfg['aliases']);origin=urlsplit(url).scheme+'://'+urlsplit(url).netloc
        self._available(site,group)
        with self.connect() as con:row=con.execute('SELECT * FROM robots WHERE origin=?',(origin,)).fetchone()
        if not row or row['expires_at']<=self.clock():
            received=False
            try:
                raw,response_headers,_=self.request(owner,origin+'/robots.txt',262144,cancel,_robots=True)
                received=True
                if any(k.lower()=='cf-mitigated' and str(v).lower()=='challenge' for k,v in response_headers.items()):raise error('robots 返回访问验证，禁止自动采集',403,'restricted')
                text=raw.decode('utf-8-sig',errors='replace')
                if re.search(r'<(?:html|!doctype|script|title)\b',text[:4000],re.I):raise error('robots 返回验证或错误网页，禁止自动采集',403,'restricted')
                # Empty robots is valid; arbitrary error prose is not a policy.
                if text.strip() and not any(re.match(r'\s*(?:#|User-agent\s*:|Sitemap\s*:)',line,re.I) for line in text.splitlines()):raise error('robots 内容无效，暂不自动采集',502,'robots_unknown')
                state='known'
            except Exception as caught:
                if getattr(caught,'status',None)==404:text='User-agent: *\nAllow: /';state='absent'
                else:
                    # Uncertain policies get short cooldown, not a permanent "not found".
                    if getattr(caught,'kind','')=='cancelled':raise
                    from .task_errors import safe
                    failure=error('无法确认网站 robots 访问规则：'+safe(caught)[:120],getattr(caught,'status',502),getattr(caught,'kind','robots_unknown'))
                    if received:self._failure(site,failure,cfg)
                    raise failure from None
            with self.connect() as con:con.execute('INSERT OR REPLACE INTO robots VALUES(?,?,?,?,?,?)',(origin,text,state,self.clock(),self.clock()+cfg['robots_ttl'],''))
        else:text=row['text']
        from .robots_rules import merged_robot_lines,PublicRobotRules
        parser=PublicRobotRules()
        parser.parse(merged_robot_lines(text))
        owner.robots[origin]=(time.monotonic()+cfg['robots_ttl'],parser)
        delay=float(parser.crawl_delay('AVMetadata') or parser.crawl_delay('*') or 0)
        rate=parser.request_rate('AVMetadata') or parser.request_rate('*')
        if rate and rate.requests>0:delay=max(delay,rate.seconds/rate.requests)
        owner.delays[origin]=delay
        if not parser.can_fetch('AVMetadata',url):
            if not parser.can_fetch('AVMetadata',origin+'/'):
                self._update_health(site,state='robots_forbidden',manual_required=1,status=403,last_error='robots 禁止自动抓取')
            log.warning('Network robots forbidden site=%s',site)
            raise error('网站 robots 禁止自动采集此路径',403,'robots_forbidden')
        return delay
    def _validate(self,raw,headers,url,partial=False,robots=False):
        if robots or partial:return 'robots' if robots else 'bounded_probe'
        kind=next((v for k,v in headers.items() if k.lower()=='content-type'),'').lower()
        head=raw[:150000].decode('utf-8',errors='ignore')
        challenge=next((v for k,v in headers.items() if k.lower()=='cf-mitigated'),'')=='challenge'
        if challenge or re.search(r'<title>\s*(?:Just a moment|Attention Required)|id=[\"\x27](?:challenge-form|challenge-stage)|<form[^>]+(?:captcha|challenge)',head,re.I):raise error('网站返回验证码或访问验证，已暂停',403,'restricted')
        if re.search(r'Fatal error.*(?:mysqli_sql_exception|Stack trace)|Malformed file type header|<(?:title|h1)[^>]*>\s*(?:50[0234]|Internal Server Error|Service Unavailable|Bad Gateway)|^\s*(?:Internal Server Error|Service Unavailable|Database Error)\s*$',head,re.I|re.S):raise error('网站返回故障页，未作为作品不存在缓存',502,'server_error')
        if '/login' in urlsplit(url).path or re.search(r'<title>\s*(?:Log ?in|Sign ?in|ログイン)',head,re.I):raise error('来源要求登录，已暂停自动访问',403,'restricted')
        if 'json' in kind or raw.lstrip().startswith((b'{',b'[')):
            try:payload=json.loads(raw)
            except (ValueError,UnicodeError):raise error('JSON 响应无法解析，未缓存成功结果',502,'parse_error') from None
            if isinstance(payload,dict) and any(payload.get(k) for k in ('err','error')):return 'uncached_application_error'
            return 'json'
        # Wiki file-description pages end in .jpg too, but contain HTML, not pixels.
        # Only infer an image from its suffix when the server gives no specific type.
        if kind.startswith('image/') or (not kind or kind.split(';')[0].strip()=='application/octet-stream') and re.search(r'\.(?:jpe?g|png|webp|gif|avif)(?:$|\?)',url,re.I):
            from PIL import Image
            try:
                with Image.open(io.BytesIO(raw)) as picture:
                    if picture.width*picture.height>30_000_000:raise ValueError('图片尺寸过大')
                    picture.verify()
                with Image.open(io.BytesIO(raw)) as picture:picture.load()
            except Exception:raise error('图片内容无效或无法完整解码，未缓存',422,'invalid_image') from None
            return 'decoded_image'
        if not raw:raise error('响应正文为空，未缓存成功结果',502,'parse_error')
        return 'public_document'
    def request(self,owner,url,limit=2_000_000,cancel=None,headers=None,method='GET',data=None,use_cffi=None,_robots=False):
        from .metadata import public_url
        from .metasources.budget_context import CANCEL
        url=public_url(url);method=method.upper();cancel=cancel or CANCEL.get() or threading.Event()
        if method not in {'GET','POST'}:raise error('仅支持公开 GET 和查询 POST',422,'invalid_request')
        # A direct robots check must not wait on its own in-flight request.
        # It still passes the normal host lease, cooldown and HTTP validation.
        _robots=bool(_robots or method=='GET' and urlsplit(url).path=='/robots.txt')
        # Every redirected target goes through the complete policy pipeline.
        for _ in range(5):
            key=self.key(url,method,headers,data);cfg=self.config();site=service_key(url,cfg['aliases'])
            bypass=bool(REFRESH.get()) and not _robots
            with self.connect() as con:version=con.execute('SELECT fetched_at FROM responses WHERE key=?',(key,)).fetchone() if bypass else None
            baseline=version[0] if version else 0
            if not bypass:
                cached=self._cached(key,limit,owner=owner)
                if cached:
                    if len(cached)==4 and cached[0] in {301,302,303,307,308}:
                        status,response_headers,raw,final=cached
                        from urllib.parse import urljoin
                        target=public_url(urljoin(url,next((v for k,v in response_headers.items() if k.lower()=='location'),'')))
                        if urlsplit(target).netloc!=urlsplit(url).netloc:raise error('来源跨站跳转，请核对最终公开地址',403,'restricted')
                        if status==303 or method=='POST' and status in {301,302}:method='GET';data=None
                        url=target;continue
                    return cached
            with self.lock:
                future=self.inflight.get(key);leader=future is None
                if leader:future=Future();self.inflight[key]=future
                else:self.merges+=1
            if not leader:
                log.debug('Network request merged site=%s key=%s',site,key[:12])
                while True:
                    self._checkpoint(cancel)
                    try:result=future.result(timeout=.2);break
                    except FutureTimeout:continue
            else:
                try:
                    with self.lease('request:'+key,cancel):
                        result=None if bypass else self._cached(key,limit,owner=owner)
                        if bypass:
                            with self.connect() as con:newer=con.execute('SELECT 1 FROM responses WHERE key=? AND fetched_at>?',(key,baseline)).fetchone()
                            if newer:result=self._cached(key,limit,owner=owner)
                        if result is None:
                            if not _robots:self.rules(owner,url,cancel)
                            with self.lease('site:'+site,cancel):
                                self._available(health_key(url),site)
                                result=self._perform(owner,url,key,site,cfg,limit,cancel,headers,method,data,use_cffi,_robots)
                    future.set_result(result)
                except BaseException as caught:
                    future.set_exception(caught);raise
                finally:
                    with self.lock:self.inflight.pop(key,None)
            if isinstance(result,tuple) and len(result)==4:
                status,response_headers,raw,final=result
                if status in {301,302,303,307,308}:
                    from urllib.parse import urljoin
                    target=public_url(urljoin(url,next((v for k,v in response_headers.items() if k.lower()=='location'),'')))
                    if urlsplit(target).netloc!=urlsplit(url).netloc:raise error('来源跨站跳转，请核对最终公开地址',403,'restricted')
                    if status==303 or method=='POST' and status in {301,302}:method='GET';data=None
                    url=target;continue
            return result
        raise error('来源跳转过多',502,'network_error')
    def _perform(self,owner,url,key,site,cfg,limit,cancel,headers,method,data,use_cffi,robots):
        from .network import send_once
        group=site;site=health_key(url)
        origin=urlsplit(url).scheme+'://'+urlsplit(url).netloc
        minimum=max(5,float(cfg['interval']),float(cfg['sites'].get(group,{}).get('interval',5)),float(cfg['sites'].get(site,{}).get('interval',5)),float(getattr(owner,'interval',0)),float(owner.delays.get(origin,0)))
        for attempt in range(int(cfg['retries'])+1):
            self._checkpoint(cancel);self._available(site,group)
            state=self._health(group)
            if state['last_started']:
                self._wait(max(0,minimum-(self.clock()-state['last_started'])),cancel)
            self._checkpoint(cancel);self._available(site,group)
            stamp=self.clock()
            self._update_health(group,last_started=stamp)
            if site!=group:self._update_health(site,last_started=stamp)
            log.info('Network actual request site=%s method=%s key=%s attempt=%s',site,method,key[:12],attempt+1)
            try:
                from .network import WIRE_ALLOWED
                wire_token=WIRE_ALLOWED.set(True)
                try:status,response_headers,raw,final=send_once(owner,url,limit,cancel,headers,method,data,use_cffi)
                finally:WIRE_ALLOWED.reset(wire_token)
                self._checkpoint(cancel)
                if status==404:
                    self._store(key,site,url,method,404,{},b'',cfg['negative_ttl'],'http_404',final)
                    raise error('来源未找到资源（HTTP 404）',404,'not_found')
                if status in {401,403,429}:raise error('来源访问受限（HTTP '+str(status)+'）',status,'rate_limited' if status==429 else 'restricted',response_headers)
                if status>=400:raise error('来源返回 HTTP '+str(status),status,'server_error' if status>=500 else 'invalid_request',response_headers)
                if status in {301,302,303,307,308}:
                    self._store(key,site,url,method,status,response_headers,raw,3600,'redirect',final)
                    return status,response_headers,raw,final
                validation=self._validate(raw,response_headers,final,bool(getattr(owner,'probe',False)),robots)
                if validation!='uncached_application_error':
                    image=validation=='decoded_image';ttl=cfg['robots_ttl'] if robots else cfg['image_ttl'] if image else 300 if urlsplit(url).path.endswith('/translator') else cfg['metadata_ttl']
                    self._store(key,site,url,method,status,response_headers,raw,ttl,validation,final)
                if not self._health(site)['manual_required']:self._update_health(site,state='normal',failures=0,cooldown_until=0,last_error='',status=status)
                return raw,response_headers,final
            except Exception as caught:
                kind=getattr(caught,'kind','network_error');status=getattr(caught,'status',502)
                if kind in {'cancelled','not_found','invalid_request','oversized'}:raise
                self._failure(site,caught,cfg)
                log.warning('Network failed site=%s kind=%s status=%s attempt=%s',site,kind,status,attempt+1)
                retry=kind in {'network_error','timeout','server_error'} and status not in {401,403,429}
                if not retry or attempt>=cfg['retries'] or self._health(site)['cooldown_until']>self.clock():raise
                self._wait(min(30,2**(attempt+1)),cancel)
        raise error('来源查询失败')
    def status(self):
        with self.connect() as con:
            rows=[dict(r) for r in con.execute('SELECT * FROM health ORDER BY site')]
            count=con.execute('SELECT count(*) FROM responses WHERE expires_at>?',(self.clock(),)).fetchone()[0]
        return {'sites':rows,'cached_resources':count,'cache_hits':self.hits,'merged_requests':self.merges,'policy':self.config()}
    def recheck(self,site,confirmed=False):
        if not confirmed:raise ValueError('重新核对站点访问规则需要明确确认')
        # Does not grant permission: the next request must fetch and pass robots again.
        with self.connect() as con:
            for row in con.execute('SELECT origin FROM robots').fetchall():
                if site in {health_key(row[0]),service_key(row[0],self.config()['aliases'])}:
                    target=safe_url(row[0]+'/robots.txt')
                    con.execute('DELETE FROM negative_cache WHERE key IN (SELECT key FROM responses WHERE url=?)',(target,))
                    con.execute('DELETE FROM responses WHERE url=?',(target,))
                    con.execute('DELETE FROM robots WHERE origin=?',(row[0],))
            con.execute("UPDATE health SET manual_required=0,cooldown_until=0,state='recheck_required',failures=0 WHERE site=?",(site,))
            # A cached forbidden robots response cannot substitute for rechecking rules.
            con.execute("DELETE FROM responses WHERE site=? AND validation='robots'",(site,))
        return self.status()
