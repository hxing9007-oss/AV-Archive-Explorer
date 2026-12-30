import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
import pytest
from app.main import create_app
from app.database import Database
from app.display_settings import DetailCoverSettings
from app.metasources.http import SourceHTTP
from app.metasources.base import SourceError
from app.metadata import MetadataError


def test_detail_default_validation_persistence_and_other_settings_untouched(tmp_path):
    path=tmp_path/'library.sqlite3'
    with TestClient(create_app(path)) as client:
        assert client.get('/api/studio/detail-cover-settings').json()=={'hidden':True,'version':0,'updated_at':None}
        db=client.app.state.db
        with db.connect() as con:before=dict(con.execute('SELECT key,value FROM studio_settings'))
        assert client.put('/api/studio/detail-cover-settings',json={'hidden':'false'}).status_code==422
        assert client.put('/api/studio/detail-cover-settings',json={'hidden':False,'imagesHidden':False}).status_code==422
        saved=client.put('/api/studio/detail-cover-settings',json={'hidden':False}).json()
        assert saved['hidden'] is False and saved['version']==1
        with db.connect() as con:after=dict(con.execute('SELECT key,value FROM studio_settings'))
        after.pop(DetailCoverSettings.key)
        assert after==before
    with TestClient(create_app(path)) as client:
        assert client.get('/api/studio/detail-cover-settings').json()==saved
        assert client.put('/api/studio/detail-cover-settings',json={'hidden':True}).json()['version']==2


def test_live_subscribers_receive_latest_global_setting_and_close(tmp_path):
    settings=DetailCoverSettings(Database(tmp_path/'library.sqlite3'))
    class Request:
        async def is_disconnected(self):return False
    async def scenario():
        streams=[settings.events(Request()),settings.events(Request())]
        for stream in streams:assert json.loads((await anext(stream)).removeprefix('data: '))['hidden']
        first=await settings.update(False)
        second=await settings.update(True)
        assert second['version']==first['version']+1
        for stream in streams:assert json.loads((await anext(stream)).removeprefix('data: '))==second
        await settings.close()
        for stream in streams:
            with pytest.raises(StopAsyncIteration):await anext(stream)
        assert not settings.subscribers
    asyncio.run(scenario())


def test_overlapping_requests_share_one_fetch_and_failures_can_retry(monkeypatch):
    entered=threading.Event();release=threading.Event()
    class Fetcher:
        calls=0;fail=False
        def allowed(self,url):pass
        def fetch(self,url,limit):
            self.calls+=1;entered.set();assert release.wait(5)
            if self.fail:raise MetadataError('不可访问',403,'restricted')
            return b'{"ok":true}',{'Content-Type':'application/json'},url
    fetcher=Fetcher();client=SourceHTTP(fetcher);url='https://example.org/metadata'
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures=[pool.submit(client.get,url) for _ in range(8)]
        assert entered.wait(5);release.set()
        assert all(f.result()[0]==b'{"ok":true}' for f in futures)
    assert fetcher.calls==1 and not client.inflight
    fetcher.fail=True
    with pytest.raises(SourceError):client.get(url+'/blocked')
    with pytest.raises(SourceError):client.get(url+'/different')
    assert fetcher.calls==2
    client.blocked.clear();fetcher.fail=False
    assert client.get(url+'/blocked')[0]==b'{"ok":true}'


def test_cache_respects_size_limit_lru_and_failure_cooldown():
    class Fetcher:
        calls=0
        def allowed(self,url):pass
        def fetch(self,url,limit):
            self.calls+=1
            if url.endswith('missing'):raise MetadataError('不存在',404,'not_found')
            return b'1234',{},url
    fetcher=Fetcher();client=SourceHTTP(fetcher);client.cache_entries=2;client.cache_bytes=8
    for suffix in ['a','b','a','c']:client.get('https://example.org/'+suffix)
    assert fetcher.calls==3 and len(client.cache)==2
    client.get('https://example.org/b');assert fetcher.calls==4
    for _ in range(2):
        with pytest.raises(SourceError):client.get('https://example.org/missing')
    assert fetcher.calls==5
    client.get('https://example.org/a',limit=100)
    assert fetcher.calls==6


def test_global_network_pacing_retains_random_delay_and_robots_minimum(monkeypatch):
    from app import network
    waits=[]
    class Cancel:
        def wait(self,duration):waits.append(duration);return False
    monkeypatch.setattr(network,'_last',100.)
    monkeypatch.setattr(network.time,'monotonic',lambda:100.)
    monkeypatch.setattr(network.random,'uniform',lambda low,high:1.2)
    network.pace(Cancel());network.pace(Cancel(),minimum=3.)
    assert waits==[1.2,3.]
