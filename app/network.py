"""公开元数据传输；所有请求由持久化缓存和单站访问保护管理器调度。"""
import ipaddress,logging,random,socket,ssl,threading,time
from urllib.parse import urlsplit,urljoin
import requests as plain_requests
from requests.adapters import HTTPAdapter
from urllib3 import HTTPConnectionPool,HTTPSConnectionPool
from curl_cffi import requests as curl_requests,CurlOpt
from .metadata import MetadataError,public_url
from contextvars import ContextVar
WIRE_ALLOWED=ContextVar('public_http_lease_held',default=False)
STANDARD_HTTP=ContextVar('public_metadata_standard_http',default=False)
log=logging.getLogger('av.online')

_lock=threading.Lock();_last=0.0
COOKIES={}

def connection_error(error,routed,receiving):
    from requests import exceptions as exc
    code=getattr(error,'code',None)
    if isinstance(error,exc.SSLError) or code in {35,51,58,60,77,83,90}:
        return MetadataError('TLS 握手或证书验证失败',502,'tls_error')
    if isinstance(error,exc.ProxyError) or code in {5,97}:
        return MetadataError('配置的网络代理连接或转发失败',502,'proxy_error')
    if isinstance(error,exc.ConnectTimeout):
        return MetadataError('连接'+('代理服务器' if routed else '远程主机')+'超时',504,'timeout')
    if isinstance(error,exc.ReadTimeout) or code==28:
        return MetadataError('读取响应超时' if receiving else '等待响应头超时'+('（经配置代理）' if routed else ''),504,'timeout')
    if code==6 or 'NameResolutionError' in str(error):
        return MetadataError('远程主机 DNS 解析失败',502,'dns_error')
    # urllib3 wraps socket read timeouts while iterating a response body.
    if receiving and 'Read timed out' in str(error):
        return MetadataError('读取响应体超时',504,'timeout')
    return MetadataError('代理转发或远程连接失败' if routed else '远程主机连接失败',502,'network_error')

def pace(cancel,minimum=.8):
    global _last
    with _lock:
        remaining=max(minimum,random.uniform(.8,1.5))-(time.monotonic()-_last)
        if remaining>0 and cancel.wait(remaining):raise MetadataError('采集已取消')
        _last=time.monotonic()

class PinnedAdapter(HTTPAdapter):
    def __init__(self,hostname,address,port,scheme):
        super().__init__();self.pool=HTTPSConnectionPool(address,port=port,server_hostname=hostname,assert_hostname=hostname,cert_reqs=ssl.CERT_REQUIRED,ca_certs=plain_requests.certs.where()) if scheme=='https' else HTTPConnectionPool(address,port=port)
    def get_connection_with_tls_context(self,request,verify,proxies=None,cert=None):return self.pool
    def get_connection(self,url,proxies=None):return self.pool
    def close(self):self.pool.close();super().close()

def fetch_response(owner,url,limit=2_000_000,cancel=None,request_headers=None,method='GET',data=None,use_cffi=None):
    from .request_manager import get_manager
    manager=getattr(owner,'request_manager',None) or get_manager()
    return manager.request(owner,url,limit,cancel,request_headers,method,data,use_cffi)

def send_once(owner,url,limit=2_000_000,cancel=None,request_headers=None,method='GET',data=None,use_cffi=None):
    """Only physical HTTP transport. Called exclusively under the shared site lease."""
    if not WIRE_ALLOWED.get():raise MetadataError('公开网络请求必须经过统一调度器',403,'restricted')
    from .metasources.budget_context import DEADLINE,CANCEL
    from threading import Event
    cancel=cancel or CANCEL.get() or Event();url=public_url(url)
    p=urlsplit(url);host=p.hostname or '';port=p.port or (443 if p.scheme=='https' else 80);origin=p.scheme+'://'+p.netloc
    if host.removeprefix('www.')=='javbus.com' and not getattr(owner,'allow_javbus',False):raise MetadataError('JavBus 已停用；封面专用通道另行检查访问规则',403,'restricted')
    routed=bool(owner.proxy and any(host==h or host.endswith('.'+h) for h in owner.proxy_hosts))
    address=''
    if not routed:
        try:addresses={r[4][0] for r in socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)}
        except OSError:raise MetadataError('远程主机 DNS 解析失败',502,'dns_error') from None
        if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):raise MetadataError('公开采集不访问本机、内网和保留地址',403,'restricted')
        address=sorted(addresses)[0]
    cffi=not STANDARD_HTTP.get() and (use_cffi if use_cffi is not None else host=='avgood.com' or host.endswith('.avgood.com'))
    headers={'User-Agent':'AVMetadata/2.0 (+local metadata library)','Accept':'text/html,application/json,image/*;q=0.8',**(request_headers or {})}
    cookies=next((v for h,v in COOKIES.items() if host==h or host.endswith('.'+h)),{})
    receiving=False
    try:
        if cffi:
            pin=f'{host}:{port}:[{address}]' if ':' in address else f'{host}:{port}:{address}'
            session=curl_requests.Session(impersonate='chrome120',trust_env=False,proxy=owner.proxy if routed else None,curl_options={CurlOpt.RESOLVE:[pin.encode()]} if address else {})
        else:
            session=plain_requests.Session();session.trust_env=False
            if routed:session.proxies={'http':owner.proxy,'https':owner.proxy}
            else:session.mount(origin+'/',PinnedAdapter(host,address,port,p.scheme));headers['Host']=p.netloc
        with session:
            remaining=DEADLINE.get()-time.monotonic() if DEADLINE.get() is not None else owner.timeout
            if remaining<=0:raise MetadataError('查询总时间预算已用完',504,'timeout')
            timeout=max(.1,min(20,owner.timeout,remaining));started=time.monotonic()
            response=session.request(method,url,headers=headers,cookies=cookies,timeout=timeout,allow_redirects=False,stream=True,**({'data':data} if method=='POST' else {}))
            receiving=True
            try:
                status=response.status_code;response_headers=dict(response.headers)
                observer=getattr(owner,'observe_response',None)
                if observer:observer(url,status,response_headers)
                # Error/status handling belongs to RequestManager, which needs Retry-After.
                if status>=300:return status,response_headers,b'',url
                if int(response.headers.get('content-length','0') or 0)>limit and not getattr(owner,'probe',False):raise MetadataError('响应超过大小限制',422,'oversized')
                body=bytearray()
                for chunk in response.iter_content(chunk_size=512 if getattr(owner,'probe',False) else 65536):
                    if cancel.is_set():raise MetadataError('采集已取消',499,'cancelled')
                    if time.monotonic()-started>timeout:raise MetadataError('响应读取超时',504,'timeout')
                    if getattr(owner,'probe',False):chunk=chunk[:max(0,limit-len(body))]
                    body.extend(chunk)
                    body_observer=getattr(owner,'observe_body',None)
                    if body_observer:body_observer(url,len(body))
                    if len(body)>limit:raise MetadataError('响应超过大小限制',422,'oversized')
                    if getattr(owner,'probe',False) and len(body)>=limit:break
                return status,response_headers,bytes(body),url
            finally:response.close()
    except MetadataError:raise
    except (plain_requests.RequestException,curl_requests.RequestsError) as caught:
        error=connection_error(caught,routed,receiving)
        log.info('Network transport host=%s route=%s stage=%s kind=%s',host,'proxy' if routed else 'direct','body' if receiving else 'connect_or_headers',error.kind)
        raise error from None

def fetch_html(url,use_cffi=False):
    from .metadata import PublicFetcher
    from .config import SettingsStore,database_path
    from bs4 import BeautifulSoup
    settings=SettingsStore(database_path().parent).get();host=urlsplit(url).hostname
    fetcher=PublicFetcher(proxy=settings.proxy,proxy_hosts=(host,),retries=0)
    fetcher.allowed(url);raw,_,_=fetch_response(fetcher,url,use_cffi=use_cffi or host=='avgood.com' or host.endswith('.avgood.com'))
    return str(BeautifulSoup(raw,'html.parser'))
