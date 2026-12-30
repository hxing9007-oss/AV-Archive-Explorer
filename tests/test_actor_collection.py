import asyncio
from dataclasses import replace
import json
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.models import Work,Profile,Listing
from app.sources import CrawlError
from app.database import Database
from project_runtime import PROJECT_ROOT,DEFAULT_DATA_DIR,within_project
from storage_migration import migrate_storage,database_inventory


class CollectionCrawler:
    calls=[]
    blocked=False
    def __init__(self,settings,cancelled=None):self.settings=settings;self.cancelled=cancelled
    def close(self):pass
    def check_cancelled(self):
        from app.sources import Cancelled
        if self.cancelled and self.cancelled.is_set():raise Cancelled('已取消')
    def resolve(self,name,source):
        self.calls.append(('resolve',source,name))
        if self.blocked:raise CrawlError('robots 禁止访问')
        return [Profile(name,self.settings.base_url(source)+'/star/example' if source=='javbus' else self.settings.base_url(source)+'/actors/example',source)]
    def first_page(self,source,url):return url+'/1'
    def listing(self,source,url,page):
        self.calls.append(('page',source,page))
        w=Work('DEMO-00'+str(page),'公开作品资料 '+str(page),'',self.settings.base_url(source)+'/DEMO-00'+str(page),source)
        return Listing([w],url.rsplit('/',1)[0]+'/2' if page==1 else None,2)
    def detail(self,work):
        self.calls.append(('detail',work.code))
        return replace(work,detail_complete=True,genres=['旅行','单体作品'],director='公开导演',publisher='公开发行商',performers=['测试演员'],description='公开作品简介')


def wait(client,task):
    for _ in range(600):
        task=client.get('/api/studio/tasks/'+task['id']).json()
        if task['state'] not in {'queued','running','paused','cancelling'}:return task
        time.sleep(.01)
    raise AssertionError(task)


@pytest.fixture
def collected(tmp_path):
    CollectionCrawler.calls=[];CollectionCrawler.blocked=False
    app=create_app(tmp_path/'library.sqlite3',crawler_factory=CollectionCrawler)
    with TestClient(app) as c:
        app.state.settings.save({'sources':['javdb']})
        async def avatar(ctx,actor_id,force=False):return {'actor_id':actor_id,'state':'cached'}
        app.state.actor_avatars.fetch=avatar
        yield c,app


def test_simple_add_scans_all_pages_details_and_persists(collected):
    c,app=collected
    r=c.post('/api/studio/actors/collect',json={'name':'测试演员'})
    assert r.status_code==202,r.text
    t=wait(c,r.json());assert t['state']=='completed',t
    actor=t['result']['actor_id']
    assert t['result']['new_count']==2
    assert len([r for r in CollectionCrawler.calls if r[0]=='page'])==2
    assert len([r for r in CollectionCrawler.calls if r[0]=='detail'])==2
    work=app.state.library.work('DEMO-001')
    assert work['director']=='公开导演' and work['description']=='公开作品简介'
    assert work['publisher']=='公开发行商' and '测试演员' in work['performers']
    assert work['is_detail_fetched']==1
    assert c.get('/api/studio/actors/'+str(actor)).json()['work_count']==2
    assert list((app.state.db.path.parent/'backups').glob('*.sqlite3'))


def test_same_name_requires_selection_and_does_not_duplicate(collected):
    c,app=collected
    a=app.state.db.ensure_actor('测试演员')
    r=c.post('/api/studio/actors/collect',json={'name':'测试演员'}).json()
    assert r['requires_choice'] and r['candidates'][0]['id']==a['id']
    assert not CollectionCrawler.calls
    r=c.post('/api/studio/actors/collect',json={'name':'测试演员','actor_id':a['id']}).json()
    assert wait(c,r)['state']=='completed'
    assert len(app.state.db.actors())==1


def test_blocked_sources_report_failure_without_losing_data(collected):
    c,app=collected;CollectionCrawler.blocked=True
    a=app.state.db.ensure_actor('原演员')
    app.state.db.upsert(a['id'],Work('OLD-001','原作品','','https://example.org/old'),None)
    t=wait(c,c.post('/api/studio/actors/collect',json={'name':'测试演员'}).json())
    assert t['state']=='partial' and any('robots' in e for e in t['result']['errors'])
    assert app.state.library.work('OLD-001')['title']=='原作品'
    assert len([r for r in CollectionCrawler.calls if r[0]=='resolve'])==1
    assert not [r for r in CollectionCrawler.calls if r[0]=='page']
    CollectionCrawler.blocked=False
    retry=c.post('/api/studio/tasks/'+t['id']+'/control',json={'action':'retry'}).json()
    assert wait(c,retry)['state']=='completed'
    assert len(app.state.db.actors())==2


def test_detail_extension_preserves_personal_edits(tmp_path):
    db=Database(tmp_path/'library.sqlite3');a=db.ensure_actor('测试演员')
    w=Work('DEMO-001','资料','','https://example.org/1',detail_complete=True,description='来源简介',director='来源导演',performers=['甲'])
    db.upsert(a['id'],w,None)
    with db.connect() as con:con.execute("UPDATE works SET description='个人简介',director='个人导演' WHERE code='DEMO-001'")
    db.upsert(a['id'],replace(w,performers=['甲','乙']),None)
    with db.connect() as con:r=con.execute('SELECT * FROM works').fetchone()
    assert r['description']=='个人简介' and r['director']=='个人导演'
    assert json.loads(r['performers_json'])==['甲','乙']


def test_project_storage_migration_and_path_bounds(tmp_path):
    source=tmp_path/'old';target=tmp_path/'new';source.mkdir()
    db=Database(source/'library.sqlite3');a=db.ensure_actor('测试演员')
    db.upsert(a['id'],Work('DEMO-001','资料','','https://example.org/1'),None)
    (source/'webview').mkdir();(source/'webview'/'preferences').write_text('窗口与浏览器状态','utf-8')
    before=database_inventory(db.path)
    result=migrate_storage(source,target)
    assert result and database_inventory(target/'library.sqlite3')==before
    assert (target/'webview/preferences').read_text('utf-8')=='窗口与浏览器状态'
    assert db.path.exists() and not migrate_storage(source,target)
    assert DEFAULT_DATA_DIR.is_relative_to(PROJECT_ROOT)
    with pytest.raises(ValueError):within_project('C:/outside-data/test')


def test_removed_task_page_redirects_and_actor_add_is_scoped_to_actor_center(collected):
    c,app=collected
    assert c.get('/center/tasks',follow_redirects=False).status_code==307
    page=c.get('/center/home').text
    assert 'id="studio-add-actor"' not in page and '查看我的演员' not in page
    js=c.get('/static/studio.js').text
    assert "['tasks','↻','爬虫任务中心']" not in js


def test_uncertain_source_identity_requires_choice(collected,monkeypatch):
    c,app=collected
    def resolve(self,name,source):
        return [Profile('相近演员甲',self.settings.base_url(source)+'/star/a',source),Profile('相近演员乙',self.settings.base_url(source)+'/star/b',source)]
    monkeypatch.setattr(CollectionCrawler,'resolve',resolve)
    t=wait(c,c.post('/api/studio/actors/collect',json={'name':'测试演员'}).json())
    assert t['result']['requires_choice']
    assert not [r for r in CollectionCrawler.calls if r[0]=='detail']
    invalid=c.post('/api/studio/actors/collect-choice',json={'task_id':t['id'],'candidate':9})
    assert invalid.status_code==422
    chosen=c.post('/api/studio/actors/collect-choice',json={'task_id':t['id'],'candidate':1})
    assert wait(c,chosen.json())['result']['new_count']==2
    assert app.state.db.profiles(t['args']['actor_id'])[0]['profile_url'].endswith('/star/b')


def test_disabled_javbus_is_never_requested(collected,monkeypatch):
    original=CollectionCrawler.resolve
    def resolve(self,name,source):
        if source=='javbus':raise CrawlError('来源禁止自动访问')
        return original(self,name,source)
    monkeypatch.setattr(CollectionCrawler,'resolve',resolve)
    c,app=collected
    t=wait(c,c.post('/api/studio/actors/collect',json={'name':'测试演员'}).json())
    assert t['state']=='completed' and t['result']['new_count']==2
    assert not any(r[1]=='javbus' for r in CollectionCrawler.calls)
    assert len(app.state.db.profiles(t['args']['actor_id'],'javdb'))==1


def test_cancel_stops_underlying_collection(collected,monkeypatch):
    from threading import Event
    entered=Event();release=Event();original=CollectionCrawler.listing
    def listing(self,source,url,page):
        entered.set();release.wait(5);self.check_cancelled()
        return original(self,source,url,page)
    monkeypatch.setattr(CollectionCrawler,'listing',listing)
    c,app=collected
    t=c.post('/api/studio/actors/collect',json={'name':'测试演员'}).json()
    assert entered.wait(3)
    r=c.post('/api/studio/tasks/'+t['id']+'/control',json={'action':'cancel'})
    assert r.status_code==200
    release.set()
    assert wait(c,t)['state']=='cancelled'
    assert app.state.jobs.status()['state']=='cancelled'


def test_full_detail_parsers_preserve_director_publisher_cast():
    from app.sources import JavBus,JavDB
    work=Work('DEMO-001','示例','','https://example.org/DEMO-001')
    bus='''<div class="container"><h3>公开作品</h3><div class="info"><p><span class="header">識別碼:</span>DEMO-001</p><p><span class="header">導演:</span>导演甲</p><p><span class="header">發行商:</span>发行甲</p><a href="/star/a">演员甲</a><a href="/genre/g">旅行</a></div></div><div class="movie-description">真实简介</div>'''
    result=JavBus.parse_detail(bus,work.detail_url,work)
    assert result.director=='导演甲' and result.publisher=='发行甲' and result.performers==['演员甲'] and result.description=='真实简介'
    db='''<h2 class="title">公开作品</h2><div class="movie-panel-info"><div class="panel-block"><strong>番號:</strong><span class="value">DEMO-001</span></div><div class="panel-block"><strong>導演:</strong><span class="value">导演乙</span></div><div class="panel-block"><strong>發行:</strong><span class="value">发行乙</span></div><div class="panel-block"><strong>演員:</strong><span class="value"><a href="/actors/a">演员乙</a></span></div></div>'''
    result=JavDB.parse_detail(db,work.detail_url,replace(work,source='javdb'))
    assert result.director=='导演乙' and result.publisher=='发行乙' and result.performers==['演员乙']


def test_rate_limited_host_is_not_requested_again():
    from types import SimpleNamespace
    from app.crawler import Crawler
    from app.config import Settings
    from app.sources import HTTPStatusError,ChallengeError
    calls=[]
    def get(url,**kwargs):
        calls.append(url)
        return SimpleNamespace(status_code=429,headers={},text='',url=url)
    crawler=Crawler(replace(Settings(),delay_min=0,delay_max=0))
    crawler.session=lambda:SimpleNamespace(cookies=SimpleNamespace(jar=[]),get=get)
    crawler.access_rules.allowed=lambda *args:None
    with pytest.raises(HTTPStatusError):crawler.fetch('https://example.org/one')
    with pytest.raises(ChallengeError):crawler.fetch('https://example.org/two')
    assert len(calls)==1
