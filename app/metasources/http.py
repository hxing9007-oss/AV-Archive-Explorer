from __future__ import annotations
from concurrent.futures import Future
from threading import RLock
from urllib.parse import urlsplit
import time,hashlib,json,logging
from ..metadata import PublicFetcher,MetadataError,public_url
from .base import SourceError,document
from .budget_context import DEADLINE,CANCEL


class SourceHTTP:
    """Public metadata transport: deduplicated requests, bounded cache, shared rate limits."""
    def __init__(self,fetcher=None,proxy='',hosts=(),timeout=10,interval=1.2,allow_javbus=False):
        self.fetcher=fetcher or PublicFetcher(interval=interval,proxy=proxy,proxy_hosts=hosts,timeout=timeout,retries=0)
        if allow_javbus:self.fetcher.allow_javbus=True
        self.blocked={};self.cache={};self.failures={};self.inflight={};self.lock=RLock()
        self.cache_entries=128;self.cache_bytes=24_000_000

    def get(self,url,limit=4_000_000,headers=None):
        return self.request('GET',url,limit,headers)

    def post(self,url,data,limit=4_000_000,headers=None):
        if not isinstance(data,dict) or len(data)>10 or any(not isinstance(k,str) or not isinstance(v,str) or len(v)>1000 for k,v in data.items()):raise SourceError('invalid_request','搜索表单内容无效')
        return self.request('POST',url,limit,headers,data)

    def post_json(self,url,data,limit=4_000_000,headers=None):
        body=json.dumps(data,ensure_ascii=False)
        if len(body)>200000:raise SourceError('invalid_request','JSON 查询内容过大')
        return self.request('POST',url,limit,{'Content-Type':'application/json',**(headers or {})},body)

    def invalidate(self,url):
        if isinstance(self.fetcher,PublicFetcher):self.fetcher.request_manager.invalidate(url)
        with self.lock:
            for key in [key for key in self.cache if key[1]==url]:self.cache.pop(key,None)

    def _store(self,key,result):
        moment=time.monotonic()
        for old in [k for k,v in self.cache.items() if v[0]<=moment]:self.cache.pop(old,None)
        if len(result[0])>self.cache_bytes:return
        self.cache.pop(key,None)
        self.cache[key]=(moment+300,result)
        total=sum(len(v[1][0]) for v in self.cache.values())
        while self.cache and (len(self.cache)>self.cache_entries or total>self.cache_bytes):
            oldest=next(iter(self.cache));total-=len(self.cache.pop(oldest)[1][0])

    def request(self,method,url,limit,headers=None,data=None):
        if CANCEL.get() is not None and CANCEL.get().is_set():raise SourceError('cancelled','查询已取消')
        if DEADLINE.get() is not None and time.monotonic()>=DEADLINE.get():raise SourceError('timeout','查询总时间预算已用完')
        url=public_url(url);parts=urlsplit(url);host=parts.netloc
        if isinstance(self.fetcher,PublicFetcher):
            try:
                result=self.fetcher.fetch(url,limit,request_headers=headers,method=method,data=data)
                kind=result[1].get('content-type',result[1].get('Content-Type','')).lower()
                if 'text/html' in kind or result[0].lstrip().lower().startswith((b'<!doctype',b'<html')):document(result[0])
                return result
            except MetadataError as caught:raise SourceError(caught.kind or 'network_error',str(caught),caught.status) from None
        cache_key=(method,url,limit,hashlib.sha256(json.dumps([headers or {},data or {}],sort_keys=True).encode()).hexdigest())
        logger=logging.getLogger('av.online');target=parts.scheme+'://'+host+parts.path
        with self.lock:
            moment=time.monotonic()
            blocked=self.blocked.get(host)
            if blocked and blocked[0]>moment:raise blocked[1]
            cached=self.cache.get(cache_key)
            if cached and cached[0]>moment:
                self.cache.pop(cache_key);self.cache[cache_key]=cached
                return cached[1]
            failed=self.failures.get(cache_key)
            if failed and failed[0]>moment:raise failed[1]
            future=self.inflight.get(cache_key);leader=future is None
            if leader:future=Future();self.inflight[cache_key]=future
        if not leader:return future.result()
        try:
            self.fetcher.allowed(url)
            with self.lock:
                blocked=self.blocked.get(host)
                if blocked and blocked[0]>time.monotonic():raise blocked[1]
            logger.info('HTTP request %s %s',method,target)
            if method=='POST':raw,response_headers,final=self.fetcher.fetch(url,limit,request_headers=headers,method='POST',data=data)
            else:raw,response_headers,final=self.fetcher.fetch(url,limit,request_headers=headers) if headers else self.fetcher.fetch(url,limit)
            kind=response_headers.get('content-type',response_headers.get('Content-Type','')).lower()
            if 'text/html' in kind or raw.lstrip().lower().startswith((b'<!doctype',b'<html')):document(raw)
            result=(raw,response_headers,final)
            logger.info('HTTP response OK %s bytes=%d',target,len(raw))
            with self.lock:self._store(cache_key,result)
            future.set_result(result)
            return result
        except BaseException as caught:
            error=caught
            if isinstance(caught,MetadataError):
                kind=getattr(caught,'kind','') or ({401:'invalid_credentials',402:'quota_required',403:'restricted',404:'not_found',429:'rate_limited'}.get(caught.status,'network_error' if caught.status>=500 else 'parse_error'))
                error=SourceError(kind,str(caught),caught.status)
            if isinstance(error,SourceError):
                logger.warning('HTTP failed %s kind=%s status=%s',target,error.kind,error.status)
                with self.lock:
                    if error.status in {401,403,429} or error.kind in {'restricted','rate_limited'}:
                        self.blocked[host]=(time.monotonic()+600,error)
                    elif error.kind in {'not_found','network_error','server_error'}:
                        self.failures[cache_key]=(time.monotonic()+(30 if error.kind=='not_found' else 10),error)
                        while len(self.failures)>64:self.failures.pop(next(iter(self.failures)))
            future.set_exception(error)
            raise error from None
        finally:
            with self.lock:self.inflight.pop(cache_key,None)

    def fetch(self,url):
        raw,_,final=self.get(url)
        return raw.decode('utf-8',errors='replace'),final
