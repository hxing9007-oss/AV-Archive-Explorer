from __future__ import annotations

import random
import re
import time
from threading import Event, Lock, local
from urllib.parse import urlsplit

from curl_cffi import requests

from .config import Settings, connection_info
from .models import Listing, Profile, Work
from .access_rules import AccessRules,USER_AGENT
from .sources import ADAPTERS, Cancelled, ChallengeError, CrawlError, HTTPStatusError, extract_code

REQUIRED_COOKIES = {'existmag': 'all'}


class Crawler:
    def __init__(self, settings: Settings, cancelled: Event | None = None):
        self.settings = settings
        self.cancelled = cancelled or Event()
        self.pause_gate=Event();self.pause_gate.set()
        self.local = local()
        self.lock = Lock()
        self.sessions = []
        self.next_request = 0.0
        self.request_lock = Lock()
        self.blocked_hosts = {}
        self.access_rules=AccessRules(settings,self.cancelled)
        self.adapters = {source: ADAPTERS[source](settings.base_url(source), self) for source in settings.sources}

    def check_cancelled(self):
        while not self.pause_gate.wait(.2):
            if self.cancelled.is_set():raise Cancelled('任务已取消，已有资料保留')
        if self.cancelled.is_set():
            raise Cancelled('任务已取消，已入库作品和未完成详情均已保留')

    def session(self):
        if not hasattr(self.local, 'session'):
            self.local.session = requests.Session(
                impersonate='chrome120', cookies=REQUIRED_COOKIES,
                proxy=self.settings.proxy or None, trust_env=not bool(self.settings.proxy),
                headers={'Accept-Language': 'zh-CN,zh;q=0.9,zh-TW;q=0.8,en;q=0.6'},
                use_thread_local_curl=False,
            )
            with self.lock:
                self.sessions.append(self.local.session)
        return self.local.session

    def fetch(self, url: str) -> tuple[str, str]:
        self.check_cancelled()
        host=urlsplit(url).netloc
        if (urlsplit(url).hostname or '').removeprefix('www.')=='javbus.com' or host==urlsplit(self.settings.javbus_base_url).netloc:
            raise CrawlError('JavBus 已停用，不再请求该来源；原有资料保留')
        from .metadata import PublicFetcher,MetadataError
        from .network import fetch_response
        fetcher=PublicFetcher(interval=max(5,self.settings.delay_min),proxy=self.settings.proxy,proxy_hosts=(urlsplit(url).hostname,),timeout=self.settings.request_timeout,retries=0)
        from .request_manager import REFRESH
        token=REFRESH.set(REFRESH.get() or bool(getattr(self,'network_refresh',False) and not getattr(self.local,'detail_request',False)))
        try:
            raw,headers,final=fetch_response(fetcher,url,4_000_000,self.cancelled)
            self.check_cancelled()
            from bs4 import BeautifulSoup
            return str(BeautifulSoup(raw,'html.parser')),final
        except MetadataError as caught:
            if caught.kind=='cancelled':raise Cancelled(str(caught)) from None
            if caught.status in {401,403,429}:raise ChallengeError(str(caught)) from None
            if caught.status and caught.status>=400:raise HTTPStatusError(caught.status,str(caught)) from None
            raise CrawlError(str(caught)) from None
        finally:REFRESH.reset(token)

    def resolve(self, name: str, source: str) -> list[Profile]:
        return self.adapters[source].resolve(name)

    def first_page(self, source: str, url: str) -> str:
        return self.adapters[source].first_page(url)

    def listing(self, source: str, url: str, page: int) -> Listing:
        return self.adapters[source].listing(url, page)

    def detail(self, work: Work) -> Work:
        previous=getattr(self.local,'detail_request',False)
        self.local.detail_request=True
        try: return self.adapters[work.source].detail(work)
        finally: self.local.detail_request=previous

    def lookup(self,code: str,source: str):
        previous=getattr(self.local,'detail_request',False)
        self.local.detail_request=True
        try: return self.adapters[source].lookup(code)
        finally: self.local.detail_request=previous

    def close(self):
        for session in self.sessions:
            session.close()
