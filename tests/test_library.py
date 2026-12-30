import json
import sqlite3
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, SettingsStore, connection_info, normalize_proxy
from app.crawler import Crawler, REQUIRED_COOKIES
from app.database import Database, now
from app.jobs import BusyError, JobManager
from app.main import create_app
from app.models import Listing, Profile, Work
from app.sources import Cancelled, ChallengeError, CrawlError, HTTPStatusError, JavBus, JavDB, extract_code


@pytest.fixture(autouse=True)
def legacy_parser_configuration(tmp_path):
    # 本文件使用 JavBus 格式的离线页面验证旧版解析器；与产品默认在线来源无关。
    SettingsStore(tmp_path).save({'sources':['javbus']})


def work(code, source='javbus', complete=False, genres=None, **kwargs):
    return Work(code, code + ' 测试资料标题', 'https://images.example.test/cover.jpg',
                f'https://example.test/{source}/v/{code}', source=source,
                release_date=kwargs.pop('release_date', '2026-10-01'),
                genres=genres or [], detail_complete=complete, **kwargs)


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / 'library.sqlite3')


def seed(db, actor, works):
    db.save_job({'id':'seed', 'mode':'deep', 'state':'completed', 'created_at':now(), 'new_count':0})
    for item in works:
        db.upsert(actor['id'], item, 'seed')


def page(source, name, items, next_page=None):
    return Listing(items, f'https://example.test/{source}/star/{quote(name)}?page={next_page}' if next_page else None, next_page or 1)


def factory_for(pages, detail_errors=()):
    calls, details, resolves = [], [], []

    class FakeCrawler:
        def __init__(self, settings, cancelled):
            self.settings, self.cancelled = settings, cancelled

        def check_cancelled(self):
            if self.cancelled.is_set():
                raise Cancelled('任务已取消')

        def resolve(self, name, source):
            resolves.append((source,name))
            return [Profile(name, f'https://example.test/{source}/star/{quote(name)}', source)]

        def first_page(self, source, url):
            return url + '?page=1'

        def listing(self, source, url, number):
            self.check_cancelled()
            name = unquote(urlsplit(url).path.rsplit('/',1)[-1])
            calls.append((source,name,number))
            result = pages[(source,name,number)]
            if isinstance(result, Exception):
                raise result
            return result

        def detail(self, item):
            self.check_cancelled()
            details.append((item.source,item.code))
            if (item.source,item.code) in detail_errors:
                raise detail_errors[(item.source,item.code)] if isinstance(detail_errors,dict) else CrawlError('详情暂时不可用')
            return replace(item, detail_complete=True, genres=item.genres or ['类别A'],
                           series=item.series or '系列A', studio=item.studio or '制作商A', large_cover_url='https://images.example.test/large.jpg')

        def close(self):
            pass

    return FakeCrawler, calls, details, resolves


def run_job(manager, mode, actor_id=None):
    manager.start(mode,actor_id)
    manager.thread.join(30)
    assert not manager.thread.is_alive()
    return manager.status()


def test_upsert_and_source_taxonomy_union(db):
    actor = db.ensure_actor('演员')
    seed(db,actor,[work('DEMO-001',complete=True,genres=['原站类别A'],series='主源系列',studio='主源制作商')])
    first = db.works(actor['id'])['items'][0]
    other = work('DEMO-001','javdb',True,['原站类别B'],series='次源系列')
    assert not db.upsert(actor['id'],other,'seed')
    saved = db.works(actor['id'])['items'][0]
    assert db.stats()['works'] == 1
    assert saved['first_seen_at'] == first['first_seen_at']
    assert set(saved['genres']) == {'原站类别A','原站类别B'}
    assert saved['series'] == '主源系列' and set(saved['series_all']) == {'主源系列','次源系列'}
    assert {row['source'] for row in saved['sources']} == {'javbus','javdb'}
    db.upsert(actor['id'],work('DEMO-001',complete=True,genres=['更新类别']),'seed')
    assert set(db.works(actor['id'])['items'][0]['genres']) == {'更新类别','原站类别B'}


def test_listing_update_preserves_completed_detail(db):
    actor = db.ensure_actor('演员')
    seed(db,actor,[work('DEMO-001',complete=True,genres=['类别A'],series='系列A',large_cover_url='https://example.test/full.jpg')])
    db.upsert(actor['id'],work('DEMO-001'),'seed')
    item = db.works(actor['id'])['items'][0]
    assert item['is_detail_fetched'] and item['genres'] == ['类别A'] and item['series'] == '系列A'
    assert item['large_cover_url']


def test_multidimensional_filter_and_release_sort(db):
    actor = db.ensure_actor('演员')
    seed(db,actor,[work('DEMO-001',complete=True,genres=['类别A','类别B'],series='系列A',studio='商A'),
                   work('DEMO-002',complete=True,genres=['类别A'],series='系列B',release_date='2026-11-01'),
                   work('DEMO-003',complete=True,genres=['类别B'],series='系列A')])
    assert db.works(actor['id'],genres=['类别A','类别B'])['total'] == 1
    assert db.works(actor['id'],genres=['类别A','类别B'],genre_mode='or')['total'] == 3
    assert db.works(actor['id'],genres=['类别A'],series=['系列A'],studios=['商A'])['total'] == 1
    assert db.works(actor['id'])['items'][0]['code'] == 'DEMO-002'
    assert db.works(actor['id'],sort='code',page_size=1)['items'][0]['code'] == 'DEMO-001'
    assert db.works(actor['id'],query="' OR 1=1 --")['total'] == 0
    terms = db.terms(actor['id'])
    assert terms[0]['count'] >= terms[-1]['count']
    assert {row['kind'] for row in terms} == {'genre','series','studio','prefix'}


def test_actor_normalization_shared_codes_and_pending(db):
    first = db.ensure_actor(' Ａ演员 ')
    assert db.ensure_actor('A演员')['id'] == first['id']
    second = db.ensure_actor('第二演员')
    seed(db,first,[work('DEMO-001',complete=True)])
    seed(db,second,[work('DEMO-001','javdb')])
    assert db.stats()['works'] == 1
    assert db.statuses(second['id'],'javdb') == {'DEMO-001':False}
    assert len(db.pending(second['id'],'javdb')) == 1


def test_quick_scans_all_pages_skips_complete_and_resumes_missing(db,tmp_path):
    actor = db.ensure_actor('演员')
    seed(db,actor,[work('DEMO-001',complete=True),work('DEMO-003')])
    fake,calls,details,resolves = factory_for({('javbus','演员',1):page('javbus','演员',[work('DEMO-001')],2),
        ('javbus','演员',2):page('javbus','演员',[work('DEMO-002')])})
    manager = JobManager(db,SettingsStore(tmp_path),fake)
    result = run_job(manager,'quick',actor['id'])
    assert result['state'] == 'completed' and result['new_count'] == 1
    assert len(calls) == 2 and set(details) == {('javbus','DEMO-002'),('javbus','DEMO-003')}
    assert result['detail_total'] == result['detail_done'] == 2 and result['skipped_details'] == 1
    new = db.works(actor['id'],batch_id=result['id'])['items']
    assert {item['code'] for item in new if item['is_new']} == {'DEMO-002'}
    result = run_job(manager,'quick',actor['id'])
    assert result['new_count'] == 0 and result['detail_total'] == 0
    assert len(resolves) == 1


def test_deep_refetches_existing_details(db,tmp_path):
    actor = db.ensure_actor('演员')
    seed(db,actor,[work('DEMO-001',complete=True,genres=['旧分类'])])
    fake,_,details,_ = factory_for({('javbus','演员',1):page('javbus','演员',[work('DEMO-001',genres=['新分类'])])})
    result = run_job(JobManager(db,SettingsStore(tmp_path),fake),'deep',actor['id'])
    assert result['state'] == 'completed' and details == [('javbus','DEMO-001')]
    assert db.works(actor['id'])['items'][0]['genres'] == ['新分类']


def test_merge_source_completion_is_independent(db,tmp_path):
    actor = db.ensure_actor('演员')
    seed(db,actor,[work('DEMO-001',complete=True,genres=['主源标签'])])
    store = SettingsStore(tmp_path)
    store.save({'sources':['javbus','javdb']})
    fake,_,details,_ = factory_for({('javbus','演员',1):page('javbus','演员',[work('DEMO-001')]),
        ('javdb','演员',1):page('javdb','演员',[work('DEMO-001','javdb',genres=['次源标签'])])})
    result = run_job(JobManager(db,store,fake),'quick',actor['id'])
    assert result['state'] == 'completed' and result['new_count'] == 0
    assert details == [('javdb','DEMO-001')]
    assert set(db.works(actor['id'])['items'][0]['genres']) == {'主源标签','次源标签'}


def test_one_source_blocked_keeps_other_source_results(db,tmp_path):
    actor = db.ensure_actor('演员')
    store = SettingsStore(tmp_path); store.save({'sources':['javbus','javdb']})
    fake,_,_,_ = factory_for({('javbus','演员',1):page('javbus','演员',[work('DEMO-001')]),
        ('javdb','演员',1):ChallengeError('Cloudflare 验证拦截')})
    result = run_job(JobManager(db,store,fake),'quick',actor['id'])
    assert result['state'] == 'partial' and db.stats()['works'] == 1


def test_detail_failure_keeps_flag_false_then_retries(db,tmp_path):
    actor = db.ensure_actor('演员')
    pages = {('javbus','演员',1):page('javbus','演员',[work('DEMO-001')])}
    fake,_,_,_ = factory_for(pages,{('javbus','DEMO-001')})
    result = run_job(JobManager(db,SettingsStore(tmp_path),fake),'quick',actor['id'])
    assert result['state'] == 'partial' and not db.works(actor['id'])['items'][0]['is_detail_fetched']
    fake,_,details,_ = factory_for(pages)
    result = run_job(JobManager(db,SettingsStore(tmp_path),fake),'quick',actor['id'])
    assert result['state'] == 'completed' and result['new_count'] == 0 and details
    assert db.works(actor['id'])['items'][0]['is_detail_fetched']


def test_cancel_and_busy(db,tmp_path):
    entered = threading.Event()

    class SlowCrawler:
        def __init__(self,settings,cancelled): self.settings,self.cancelled = settings,cancelled
        def check_cancelled(self):
            if self.cancelled.is_set(): raise Cancelled('任务已取消')
        def resolve(self,name,source):
            entered.set(); self.cancelled.wait(3); self.check_cancelled()
        def close(self): pass

    actor = db.ensure_actor('演员'); manager = JobManager(db,SettingsStore(tmp_path),SlowCrawler)
    job = manager.start('quick',actor['id']); assert entered.wait(2)
    with pytest.raises(BusyError): manager.start('deep',actor['id'])
    assert manager.cancel(job['id']); manager.thread.join(3)
    assert manager.status()['state'] == 'cancelled'


def test_detail_challenge_is_failure_not_user_cancellation(db,tmp_path):
    actor = db.ensure_actor('演员')
    items = [work(f'DEMO-{i:03d}') for i in range(1,20)]
    fake,_,_,_ = factory_for({('javbus','演员',1):page('javbus','演员',items)},
                            {('javbus','DEMO-001'):ChallengeError('Cloudflare 验证拦截')})
    result = run_job(JobManager(db,SettingsStore(tmp_path),fake),'quick',actor['id'])
    assert result['state'] == 'failed'
    assert any('Cloudflare' in error for error in result['errors'])
    assert db.stats()['works'] == 19


def test_repeated_pagination_remains_incomplete(db,tmp_path):
    actor = db.ensure_actor('演员')
    fake,_,_,_ = factory_for({('javbus','演员',1):page('javbus','演员',[work('DEMO-001')],2),
                            ('javbus','演员',2):page('javbus','演员',[work('DEMO-001')],3)})
    result = run_job(JobManager(db,SettingsStore(tmp_path),fake),'quick',actor['id'])
    assert result['state'] == 'partial' and db.get_actor(actor['id'])['scan_complete'] == 0
    assert any('重复页面' in error for error in result['errors'])


BUS_LIST = '''<div id="waterfall"><a class="movie-box" href="/DEMO-001"><div class="photo-frame"><img src="/thumb.jpg" title="完整资料标题"></div><div class="photo-info"><span>完整资料标题<br><date>DEMO-001</date><date>2026-10-01</date></span></div></a></div><ul class="pagination"><li><a href="/star/test/1">1</a></li><li><a href="/star/test/2">2</a></li><li><a id="next" href="/star/test/2">下一頁</a></li></ul>'''
BUS_DETAIL = '''<h3>DEMO-001 完整详情标题</h3><a class="bigImage" href="https://images.example.test/large.jpg"><img src="/full.jpg"></a><div class="info"><p><span class="header">識別碼:</span><span>DEMO-001</span></p><p><span class="header">發行日期:</span>2026-10-01</p><p><span class="header">長度:</span>120分鐘</p><p><span class="header">製作商:</span><a href="/studio/st">制作商A</a></p><p><span class="header">系列:</span><a href="/series/se">系列A</a></p><p><span class="header">類別:</span></p><p><span class="genre"><a href="/genre/a">类别A</a></span><span class="genre"><a href="/genre/b">类别B</a></span></p></div><aside><a href="/genre/wrong">导航标签</a></aside>'''
DB_LIST = '''<div class="movie-list"><div class="item"><a class="box" href="/v/randomid"><div class="cover"><img data-src="/thumb.jpg"></div><div class="video-title"><strong>DEMO-001</strong><span>完整资料标题</span></div><div class="meta">2026-10-01</div></a></div></div><nav class="pagination"><a class="pagination-next" href="?page=2">Next</a></nav>'''
DB_DETAIL = '''<h2 class="title">DEMO-001 完整详情标题</h2><img class="video-cover" src="https://images.example.test/full.jpg"><div class="movie-panel-info"><div class="panel-block"><strong>番號:</strong><span class="value">DEMO-001</span></div><div class="panel-block"><strong>日期:</strong><span class="value">2026-10-01</span></div><div class="panel-block"><strong>片商:</strong><span class="value"><a>制作商B</a></span></div><div class="panel-block"><strong>系列:</strong><span class="value"><a>系列B</a></span></div><div class="panel-block"><strong>類別:</strong><span class="value"><a href="/tags?c=a">类别A</a>,<a href="/tags?c=b">类别B</a></span></div></div><nav><a href="/tags?c=nav">导航标签</a></nav>'''


@pytest.mark.parametrize(('adapter','html','url'),[(JavBus,BUS_LIST,'https://example.test/star/test/1'),(JavDB,DB_LIST,'https://example.test/actors/test?page=1')])
def test_listing_parsers(adapter,html,url):
    listing = adapter.parse_listing(html,url,1)
    assert listing.works[0].code == 'DEMO-001'
    assert listing.works[0].release_date == '2026-10-01' and listing.works[0].cover_url.startswith('https://example.test/')
    assert listing.next_url and listing.total_pages == 2


@pytest.mark.parametrize(('adapter','html'),[(JavBus,BUS_DETAIL),(JavDB,DB_DETAIL)])
def test_detail_parsers_full_metadata_excludes_nav(adapter,html):
    item = adapter.parse_detail(html,'https://example.test/detail',work('DEMO-001',adapter.key))
    assert item.detail_complete and item.genres == ['类别A','类别B']
    assert item.series and item.studio and item.large_cover_url
    assert item.title == 'DEMO-001 完整详情标题'
    with pytest.raises(CrawlError): adapter.parse_detail(html,'https://example.test/detail',work('DEMO-999',adapter.key))


def test_profile_search_and_ambiguity():
    html = '<a class="avatar-box" href="/star/abc"><div class="photo-info"><span>石川 澪</span></div></a>'
    assert JavBus.parse_profiles(html,'https://example.test/searchstar/test','石川澪')[0].url.endswith('/star/abc')
    html = '<a href="/actors/a"><strong>演员A</strong></a><a href="/actors/b"><strong>演员B</strong></a>'
    assert JavDB.parse_profiles(html,'https://example.test/search?q=a','演员B')[0].url.endswith('/actors/b')
    with pytest.raises(CrawlError,match='多个候选'): JavDB.parse_profiles(html,'https://example.test/search?q=a','演员')


def test_profile_name_excludes_censorship_label_and_matches_exact_candidate():
    html = '''<a class="avatar-box" href="/star/a"><div class="photo-info"><span>测试演员A<button disabled>有碼</button></span></div></a>
    <a class="avatar-box" href="/star/b"><div class="photo-info"><span>测试演员B<button disabled>有碼</button></span></div></a>'''
    result = JavBus.parse_profiles(html,'https://example.test/searchstar/test','测试演员B')
    assert len(result) == 1 and result[0].name == '测试演员B' and result[0].url.endswith('/star/b')


def test_javbus_name_search_404_explains_original_name_requirement():
    class Client:
        def fetch(self,url):
            raise HTTPStatusError(404,'请求失败（HTTP 404）')
    with pytest.raises(CrawlError,match='中文译名') as error:
        JavBus('https://example.test',Client()).resolve('测试译名')
    assert '测试译名' in str(error.value)


def test_javbus_search_does_not_mislabel_verification_as_name_failure():
    class Client:
        def fetch(self,url):
            raise ChallengeError('Cloudflare 验证拦截')
    with pytest.raises(ChallengeError):
        JavBus('https://example.test',Client()).resolve('测试演员')


def test_unknown_pages_and_disabled_pagination():
    with pytest.raises(CrawlError): JavBus.parse_listing('<h1>验证中</h1>','https://example.test/star/a',1)
    result = JavBus.parse_listing(BUS_LIST.replace('<a id="next"','<a aria-disabled="true" id="next"').replace('<a href="/star/test/2">2</a>','<a class="disabled" href="/star/test/2">2</a>'),'https://example.test/star/test/1',1)
    assert result.next_url is None
    assert JavBus.parse_listing('<p>沒有找到相關影片</p>','https://example.test/star/a',1).works == []


@pytest.mark.parametrize(('raw','expected'),[('fc2-ppv-1234567','FC2-PPV-1234567'),('300MIUM-123','300MIUM-123'),('demo-001','DEMO-001'),('010123_001','010123-001')])
def test_codes(raw,expected): assert extract_code(raw) == expected


def test_session_cookies_forced_even_after_server_changes_cookie(monkeypatch):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path=='/robots.txt':
                self.send_response(200);self.end_headers();self.wfile.write(b'User-agent: *\nAllow: /');return
            received.append(self.headers.get('Cookie',''))
            self.send_response(200); self.send_header('Set-Cookie','existmag=mag; Path=/'); self.end_headers(); self.wfile.write(b'<html>ok</html>')
        def log_message(self,*args): pass

    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread = threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    monkeypatch.setenv('NO_PROXY','127.0.0.1')
    client = Crawler(Settings(delay_min=0,delay_max=0,request_retries=0))
    try:
        for _ in range(2): client.fetch(f'http://127.0.0.1:{server.server_port}/')
        for header in received:
            assert 'existmag=all' in header and 'existmag=mag' not in header
            assert all(f'{name}={value}' in header for name,value in REQUIRED_COOKIES.items())
        assert len(client.sessions) == 1
    finally:
        client.close(); server.shutdown(); server.server_close()


def test_cloudflare_and_network_errors(monkeypatch):
    class Cookies:
        jar = []
    class Session:
        cookies = Cookies()
        def get(self,*args,**kwargs):
            return type('Response',(),{'status_code':403,'headers':{'cf-mitigated':'challenge'},'text':'verification'})()
    client = Crawler(Settings(request_retries=0,delay_min=0,delay_max=0))
    monkeypatch.setattr(client,'session',lambda:Session())
    with pytest.raises(ChallengeError,match='Cloudflare'): client.fetch('https://example.test')


def test_legacy_database_migration_preserves_data(tmp_path):
    path = tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as con:
        con.executescript('''CREATE TABLE works(code TEXT PRIMARY KEY,title TEXT NOT NULL,cover_url TEXT NOT NULL,detail_url TEXT NOT NULL,duration TEXT NOT NULL,first_seen_at TEXT NOT NULL,last_synced_at TEXT NOT NULL,detail_synced_at TEXT);
        INSERT INTO works VALUES('DEMO-001','旧资料','','https://example.test/detail','','2026-01-01','2026-01-01','2026-01-01');''')
    migrated = Database(path)
    with migrated.connect() as con:
        assert con.execute('SELECT title,is_detail_fetched FROM works').fetchone()['title'] == '旧资料'
        assert con.execute("SELECT source FROM work_sources").fetchone()[0] == 'legacy'
    assert path.with_name('old.v1-backup.sqlite3').exists()


def test_settings_validation_migration_and_credentials(tmp_path,monkeypatch):
    assert normalize_proxy('7890') == 'http://127.0.0.1:7890'
    with pytest.raises(ValueError): normalize_proxy('99999')
    (tmp_path/'settings.json').write_text(json.dumps({'base_url':'https://old.example.test/cn','request_delay':0.5}),encoding='utf-8')
    store = SettingsStore(tmp_path)
    assert store.get().sources == ('javdb',) and store.get().delay_min == 0.5
    with pytest.raises(ValueError): store.save({'sources':[]})
    with pytest.raises(ValueError): store.save({'delay_min':2,'delay_max':1})
    info = connection_info(replace(store.get(),proxy='http://user:secret@127.0.0.1:7892'))
    assert 'secret' not in info['label'] and '7892' in info['label']


def test_api_workflow_filters_profiles_and_write_protection(tmp_path):
    fake,_,_,_ = factory_for({('javbus','测试演员',1):page('javbus','测试演员',[work('DEMO-001',genres=['类别A','类别B'])])})
    with TestClient(create_app(tmp_path/'api.sqlite3',fake)) as client:
        assert client.get('/').status_code == 200
        actor = client.post('/api/actors',json={'name':'测试演员'}).json()
        response = client.post('/api/refresh',json={'actor_id':actor['id'],'mode':'quick','site_token':site_permission(client)})
        assert response.status_code == 428
        internal_job=client.app.state.jobs.start('quick',actor['id'])
        for _ in range(100):
            job = client.get('/api/jobs/'+internal_job['id']).json()
            if job['state'] not in {'queued','running'}: break
            time.sleep(0.01)
        assert job['state'] == 'completed'
        params = [('actor_id',actor['id']),('genre','类别A'),('genre','类别B'),('series','系列A')]
        result = client.get('/api/works',params=params).json()
        assert result['total'] == 1 and result['items'][0]['is_detail_fetched']
        assert client.get('/api/actors/'+str(actor['id'])+'/profiles').json()
        assert client.put('/api/actors/'+str(actor['id'])+'/profiles',json={'source':'javbus','url':'https://external.test/star/a'}).status_code == 422
        assert client.post('/api/actors',json={'name':'外部'},headers={'Origin':'https://external.test'}).status_code == 403
        assert client.get('/api/works',params={'actor_id':actor['id'],'page':0}).status_code == 422
        assert client.get('/api/works',params={'actor_id':999}).status_code == 404
        assert client.get('/api/connection').status_code == 200


def site_permission(client,sources=None):
    sources=sources or client.get('/api/settings').json()['sources']
    plan=client.get('/api/workflow/sites',params={'source':'merge' if len(sources)>1 else sources[0]}).json()
    return client.post('/api/workflow/sites/confirm',json={'sources':sources,'confirmed':True,'fingerprint':plan[0]['fingerprint']}).json()['site_token']
