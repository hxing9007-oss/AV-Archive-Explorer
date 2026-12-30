from dataclasses import replace
from types import SimpleNamespace
from threading import Event
from uuid import uuid4
import pytest
from app.config import Settings
from app.access_rules import AccessRules
from app.sources import CrawlError,ChallengeError

def session(status=200,text='User-agent: *\nDisallow: /private',headers=None):
    calls=[]
    def get(url,**kwargs):calls.append(url);return SimpleNamespace(status_code=status,text=text,headers=headers or {})
    return SimpleNamespace(cookies=SimpleNamespace(jar=[]),get=get),calls

@pytest.fixture
def shared_rules(tmp_path,monkeypatch):
    from app.request_manager import RequestManager
    from test_request_manager import Clock
    clock=Clock();manager=RequestManager(tmp_path/'network',clock.now,clock.sleep)
    monkeypatch.setattr('app.request_manager._active',manager)
    return manager

def test_legacy_robots_denied_unknown_challenge_and_cache(shared_rules,monkeypatch):
    for status,text,error in [(200,'User-agent: *\nDisallow: /',CrawlError),(403,'Forbidden',CrawlError),(503,'Unavailable',CrawlError),(200,'<html>login</html>',CrawlError),(403,'Just a moment',ChallengeError)]:
        url='https://'+uuid4().hex+'.example.org/private';s,calls=session(status,text)
        def send(owner,target,*args):calls.append(target);return status,headers or {},text.encode(),target
        headers={}
        monkeypatch.setattr('app.network.send_once',send)
        with pytest.raises(error):AccessRules(Settings(),Event()).allowed(s,url,{})
        assert len(calls)<=2 and all(c.endswith('/robots.txt') for c in calls)
    s,calls=session(404,'missing');g=AccessRules(Settings(),Event());url='https://'+uuid4().hex+'.example.org/movie'
    def absent(owner,target,*args):calls.append(target);return 404,{},b'',target
    monkeypatch.setattr('app.network.send_once',absent)
    g.allowed(s,url,{});g.allowed(s,url,{})
    assert len(calls)==1

def test_public_source_honors_declared_frequency_and_rejects_html_rules(shared_rules,monkeypatch):
    from app.metadata import PublicFetcher,MetadataError
    fetcher=PublicFetcher()
    monkeypatch.setattr('app.network.send_once',lambda owner,url,*a:(200,{},b'User-agent: *\nAllow: /\nCrawl-delay: 2\nRequest-rate: 2/60',url))
    fetcher.allowed('https://example.org/person')
    assert fetcher.delays['https://example.org']==30
    monkeypatch.setattr('app.network.send_once',lambda owner,url,*a:(200,{},b'<html><title>Just a moment</title></html>',url))
    with pytest.raises(MetadataError):fetcher.allowed('https://another.example.org/person')
