import json,sqlite3,time
import pytest
from contextlib import closing
from fastapi.testclient import TestClient
from app.main import create_app
from app.database import Database
from app.models import Work
from app.database_browser import DatabaseBrowser
from test_private_sources import private_file

@pytest.fixture
def viewer(tmp_path,private_file):
 path=tmp_path/'library.sqlite3';db=Database(path);actor=db.ensure_actor('公开测试演员')
 for i in range(1,47):db.upsert(actor['id'],Work(f'DEMO-{i:03d}',f'测试作品 {i}','','https://example.org/work',genres=['旅行'],detail_complete=True),None)
 with db.connect() as con:
  con.execute("UPDATE works SET description=? WHERE code='DEMO-001'",('文字'*6000,))
  con.execute("INSERT OR REPLACE INTO studio_settings VALUES('sensitive_test_token','DO_NOT_EXPOSE')")
 app=create_app(path)
 with TestClient(app) as client:
  client.put('/api/studio/private-source',json={'database_path':str(private_file),'enabled':False})
  yield client,app,private_file

def test_overview_two_databases_and_schema_hide_credentials(viewer):
 client,app,private=viewer;before=private.read_bytes();data=client.get('/api/studio/database-browser').json()
 assert [d['id'] for d in data['items']]==['library','r18'] and all(d['available'] for d in data['items'])
 local,r18=data['items'];assert local['statistics'][0]['count']==46 and r18['statistics'][0]['count']==2 and local['statistics'][2]['count']==1
 assert {t['name'] for t in local['tables']}=={'works','actors','work_terms','actor_works','work_sources','actor_profiles','work_preferences'}
 assert 'DO_NOT_EXPOSE' not in json.dumps(data) and private.read_bytes()==before
 assert r18['read_only'] and len(r18['tables'])>=10

def test_keyset_pages_bounded_payload_no_duplicates_and_safe_record(viewer):
 client,app,_=viewer;base='/api/studio/database-browser/library'
 first=client.get(base+'/rows',params={'table':'works'}).json();assert len(first['items'])==20 and first['has_more']
 second=client.get(base+'/rows',params={'table':'works','cursor':first['next_cursor']}).json()
 third=client.get(base+'/rows',params={'table':'works','cursor':second['next_cursor']}).json()
 assert len(second['items'])==20 and len(third['items'])==6 and not third['has_more']
 assert len({r['row_id'] for r in first['items']+second['items']+third['items']})==46
 detail=client.get(base+'/record',params={'table':'works','row_id':first['items'][0]['row_id']}).json()
 description=next(f for f in detail['fields'] if f['name']=='description');assert description['truncated'] and len(description['value'])==4000
 assert len(client.get(base+'/rows',params={'table':'works'}).content)<30000
 assert client.get(base+'/rows',params={'table':'works','page_size':1000}).status_code==422
 assert client.get(base+'/record',params={'table':'works','row_id':999999}).status_code==404

def test_first_library_page_skips_all_statistics_and_private_database(viewer,monkeypatch):
 from contextlib import contextmanager
 client,app,_=viewer;browser=app.state.database_browser
 read=browser.read
 completed=[]
 @contextmanager
 def traced(path,search=False):
  assert path==browser.db.path.resolve()
  with read(path,search) as con:
   con.set_trace_callback(completed.append)
   yield con
 monkeypatch.setattr(browser,'read',traced)
 response=client.get('/api/studio/database-browser',params={'identity':'library','statistics':False})
 assert response.is_success
 library,=response.json()['items']
 assert library['available'] and library['statistics']==[]
 assert all(t['count'] is None for t in library['tables'])
 response=client.get('/api/studio/database-browser/library/rows',params={'table':'works'})
 assert response.is_success and len(response.json()['items'])==20
 assert not any('COUNT(' in sql for sql in completed)

def test_only_real_search_timeout_suggests_shorter_keywords(viewer):
 from app.studio_common import StudioError
 _,app,_=viewer;browser=app.state.database_browser
 def interrupt(*_):raise sqlite3.OperationalError('interrupted')
 with pytest.raises(StudioError,match='本地数据库读取暂时超时'):
  with browser.read(browser.db.path):interrupt()
 with pytest.raises(StudioError,match='请缩短查询词'):
  with browser.read(browser.db.path,search=True):interrupt()

def test_code_actor_search_and_sql_injection_are_read_only(viewer):
 client,app,private=viewer;before=private.read_bytes()
 response=client.get('/api/studio/database-browser/library/rows',params={'table':'works','q':'demo_020'}).json()
 assert response['items'][0]['values']['code']=='DEMO-020'
 actors=client.get('/api/studio/database-browser/r18/rows',params={'table':'derived_actress','q':'演员甲'}).json();assert len(actors['items'])==1
 raw=client.get('/api/studio/database-browser/r18/rows',params={'table':'derived_video','q':'demo001'}).json();assert raw['items'][0]['values']['dvd_id']=='DEMO-001'
 for table in ['studio_settings','managed_tasks','works; DROP TABLE works;--','sqlite_master']:
  assert client.get('/api/studio/database-browser/library/rows',params={'table':table}).status_code==404
 assert client.get('/api/studio/database-browser/arbitrary/rows',params={'table':'works'}).status_code==422
 assert client.post('/api/studio/database-browser/library/rows',json={'sql':'DELETE FROM works'}).status_code==405
 assert client.get('/api/studio/database-browser/library/rows',params={'table':'actors','q':"' OR 1=1 --"}).json()['items']==[]
 assert private.read_bytes()==before
 with app.state.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==46

def test_unconfigured_private_db_does_not_break_personal_browser(tmp_path):
 with TestClient(create_app(tmp_path/'library.sqlite3')) as client:
  data=client.get('/api/studio/database-browser').json();assert data['items'][0]['available'] and not data['items'][1]['available']
  assert client.get('/api/studio/database-browser/library/rows',params={'table':'works'}).json()['items']==[]

def test_read_connection_cannot_write_or_load_extensions(viewer):
 _,app,private=viewer;browser=app.state.database_browser;path,_=browser.target('r18')
 with browser.read(path) as con:
  assert con.execute('PRAGMA cache_size').fetchone()[0]==-1024
  with pytest.raises(sqlite3.OperationalError):con.execute('DELETE FROM derived_video')
  with pytest.raises(sqlite3.OperationalError):con.execute("SELECT load_extension('not-allowed')")

def test_navigation_keeps_existing_health_actions_and_loads_browser(viewer):
 client,_,_=viewer
 base='/center/epoch/theater/database-health'
 assert base in client.get('/center/epoch/theater').text
 for old,suffix in [('health',''),('media-health',''),('private','?view=private'),('health&view=private','?view=private')]:
  redirect=client.get('/center/settings?tab='+old,follow_redirects=False)
  assert redirect.status_code==307 and redirect.headers['location']==base+suffix
 html=client.get(base).text
 assert '/static/database-browser.css?v=' in html
 assert 'database-browser.js?v=' in html and 'private-source.js?v=' in html
 assert 'database-browser.css' not in client.get('/center/settings').text
 assert "['health','数据库体检']" not in client.get('/static/studio.js').text
 script=client.get('/static/database-health.js').text
 assert 'DatabaseBrowserUI.render' in script and 'PrivateSourceUI.render' in script
 assert 'media-health-panel' in script and '/api/studio/media-health' in script and 'health-private' in script

def test_media_health_reuses_snapshot_and_refreshes_on_request_or_db_change(viewer,monkeypatch):
 client,app,_=viewer;health=app.state.health_check
 original=health.scan_media
 scans=[]
 def scan():
  scans.append(time.perf_counter())
  return original()
 monkeypatch.setattr(health,'scan_media',scan)
 def report(**params):
  response=client.get('/api/studio/media-health',params=params)
  assert response.is_success,response.text
  return response.json()
 initial=report(page_size=5)
 assert initial['work_count']==46
 assert initial['total']==46
 assert initial['items']!=report(kind='cover',page=2,page_size=5)['items']
 assert report(kind='stills')['total']==46
 assert len(scans)==1
 assert report(refresh=True,page_size=5)==initial
 assert len(scans)==2
 with app.state.db.connect() as con:
  con.execute("UPDATE works SET title='Changed' WHERE code='DEMO-001'")
 assert report(page_size=5)['items'][0]['title']=='Changed'
 assert len(scans)==3

def test_malformed_optional_import_statistics_fall_back_to_real_counts(private_file):
 with sqlite3.connect(private_file) as con:
  con.executescript("CREATE TABLE __preview_schema(table_name TEXT,row_count TEXT);INSERT INTO __preview_schema VALUES('derived_video','invalid');INSERT INTO __preview_schema VALUES('derived_actress','-1');")
 from types import SimpleNamespace
 class Private:
  def config(self):return {'database_path':str(private_file)}
 browser=DatabaseBrowser(SimpleNamespace(path=private_file.parent/'formal.sqlite3'),Private())
 overview=browser.catalog('r18')
 assert [item['count'] for item in overview['statistics']]==[2,1,1]
