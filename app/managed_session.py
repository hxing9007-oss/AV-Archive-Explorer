"""Small requests-compatible facade for legacy public JSON/name lookups."""
import json
from urllib.parse import urlencode,urlsplit
from .metadata import PublicFetcher,MetadataError

class ManagedResponse:
    status_code=200
    def __init__(self,raw,headers,url,status=200):self.content=raw;self.headers=headers;self.url=url;self.status_code=status;self.text=raw.decode('utf-8',errors='replace')
    def json(self):return json.loads(self.content)
    def close(self):pass

class ManagedSession:
    def __init__(self,proxy='',timeout=12,cancel=None):self.proxy=proxy;self.timeout=timeout;self.cancel=cancel
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def close(self):pass
    def request(self,method,url,params=None,headers=None,data=None,json=None,timeout=None,**_):
        if params:url+=('&' if '?' in url else '?')+urlencode(params)
        if json is not None:
            data=__import__('json').dumps(json,ensure_ascii=False);headers={'Content-Type':'application/json',**(headers or {})}
        fetcher=PublicFetcher(proxy=self.proxy,proxy_hosts=(urlsplit(url).hostname,),timeout=timeout or self.timeout)
        try:raw,response_headers,final=fetcher.fetch(url,4_000_000,self.cancel,headers,method,data)
        except MetadataError as caught:
            # Legacy callers already inspect HTTP status before parsing JSON.
            # Preserve that contract while the manager retains circuit state.
            return ManagedResponse(b'{}',{},url,caught.status or 502)
        return ManagedResponse(raw,response_headers,final)
    def get(self,url,**kwargs):return self.request('GET',url,**kwargs)
    def post(self,url,**kwargs):return self.request('POST',url,**kwargs)
