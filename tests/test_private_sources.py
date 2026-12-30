import json,sqlite3
from pathlib import Path
import pytest
from app.config import PROJECT_ROOT
from app.metasources.r18local import R18Local
from app.private_sources import read_r18
from test_work_management import manager,finish


@pytest.fixture
def private_file(tmp_path):
    path=tmp_path/'private.sqlite3'
    con=sqlite3.connect(path)
    con.executescript('''
    CREATE TABLE derived_video(content_id TEXT,dvd_id TEXT,title_ja TEXT,title_en TEXT,release_date TEXT,runtime_mins INTEGER,maker_id INTEGER,label_id INTEGER,series_id INTEGER,jacket_full_url TEXT,jacket_thumb_url TEXT,comment_ja TEXT,comment_en TEXT,service_code TEXT);
    CREATE TABLE derived_actress(id INTEGER,name_kanji TEXT,name_kana TEXT,name_romaji TEXT,image_url TEXT);
    CREATE TABLE derived_actor(id INTEGER,name_kanji TEXT,name_kana TEXT);
    CREATE TABLE derived_category(id INTEGER,name_ja TEXT,name_en TEXT);
    CREATE TABLE derived_video_actress(content_id TEXT,actress_id INTEGER);
    CREATE TABLE derived_video_actor(content_id TEXT,actor_id INTEGER);
    CREATE TABLE derived_video_category(content_id TEXT,category_id INTEGER);
    CREATE TABLE derived_maker(id INTEGER,name_ja TEXT,name_en TEXT);
    CREATE TABLE derived_label(id INTEGER,name_ja TEXT,name_en TEXT);
    CREATE TABLE derived_series(id INTEGER,name_ja TEXT,name_en TEXT);
    INSERT INTO derived_actress VALUES(1,'演员甲','かな','Actor A','actor.jpg');
    INSERT INTO derived_actor VALUES(1,'演员乙','か');
    INSERT INTO derived_category VALUES(1,'旅行','Travel');
    INSERT INTO derived_maker VALUES(1,'制作商','Studio');
    INSERT INTO derived_label VALUES(1,'发行商','Publisher');
    INSERT INTO derived_series VALUES(1,'系列','Series');
    INSERT INTO derived_video VALUES('demo00001','DEMO-001','离线原始作品','Offline title','2026-01-01',100,1,1,1,'digital/video/demo00001/demo00001pl','','原始简介','','digital');
    INSERT INTO derived_video VALUES('demo00002','DEMO-002','离线作品二','Offline title two','2026-02-01',90,1,1,1,'digital/video/demo00002/demo00002pl','','','','digital');
    INSERT INTO derived_video_actress VALUES('demo00001',1);
    INSERT INTO derived_video_actress VALUES('demo00002',1);
    INSERT INTO derived_video_actor VALUES('demo00001',1);
    INSERT INTO derived_video_category VALUES('demo00001',1);
    INSERT INTO derived_video_category VALUES('demo00002',1);
    ''');con.commit();con.close()
    return path


def test_read_only_adapter_lookup_actor_catalog_and_title(private_file):
    before=private_file.read_bytes();adapter=R18Local({'database_path':str(private_file)})
    record=adapter.lookup('DEMO-001')
    assert record.complete() and record.title=='离线原始作品' and record.description=='原始简介'
    assert record.studio=='制作商' and record.series=='系列' and record.genres==['旅行']
    assert record.source_url.startswith('private-r18://')
    assert {a.external_id for a in record.actors}=={'actress:1','actor:1'}
    actor=adapter.actor_search('Actor A')['actors'][0]
    assert actor.name=='演员甲' and actor.external_id=='actress:1'
    catalog=adapter.actor_catalog(actor.external_id,[actor.name,*actor.aliases])
    assert catalog['total']==2 and catalog['items'][0]['dvd_id']=='DEMO-002'
    assert adapter.catalog_detail(catalog['items'][0]).code=='DEMO-002'
    assert adapter.search('离线')['records']
    with read_r18(private_file) as con:
        with pytest.raises(sqlite3.OperationalError):con.execute('DELETE FROM derived_video')
    assert private_file.read_bytes()==before


def test_private_settings_and_existing_query_flow_leave_public_config_and_library_unchanged(manager,private_file):
    client,app,pages,_=manager
    public=app.state.multi_source.path.read_bytes();source_bytes=private_file.read_bytes()
    assert client.get('/api/studio/private-source').json()['state']=='unconfigured'
    response=client.put('/api/studio/private-source',json={'name':'我的私库','database_path':str(private_file),'enabled':True})
    assert response.status_code==200,response.text
    assert response.json()['read_only'] and response.json()['works']==2
    assert client.post('/api/studio/private-source/check').json()['state']=='available'
    result=finish(client,client.post('/api/studio/work-lookup',json={'code':'DEMO-001'}).json())
    assert result['found'] and result['sources'][0]['id']=='r18local' and result['title']=='离线原始作品'
    assert result['description']=='原始简介' and result['field_sources']['description']['source']=='r18local'
    assert pages.calls and all(url.endswith('/DEMO-001') for url in pages.calls)
    actors=finish(client,client.post('/api/studio/work-lookup',json={'mode':'actor','q':'Actor A'}).json())
    assert actors['found'] and actors['actors'][0]['name']=='演员甲'
    assert client.get('/api/studio/actors').json()['total']==0
    assert app.state.multi_source.path.read_bytes()==public and private_file.read_bytes()==source_bytes
    options=app.state.multi_source.catalog_configuration()['sources']['r18local']
    actor=app.state.db.ensure_actor('演员甲')
    resolved,credit=app.state.actor_work_tools.resolve(app.state.actor_work_tools.actor(actor['id']),'r18local',options)
    assert credit.external_id=='actress:1'
    result=finish(client,client.post(f"/api/studio/actors/{actor['id']}/catalog-scan",json={}).json())
    assert result['missing_count']==2 and not result['works_imported']
    assert client.get(f"/api/studio/actors/{actor['id']}/works").json()['total']==0
    assert client.put('/api/studio/private-source',json={'name':'我的私库','database_path':str(private_file),'enabled':False}).status_code==200
    assert 'r18local' not in app.state.multi_source.catalog_configuration()['sources']
    assert app.state.multi_source.path.read_bytes()==public


def test_private_settings_reject_formal_or_incompatible_paths(manager,tmp_path):
    client,app,_,_=manager
    assert client.put('/api/studio/private-source',json={'database_path':str(app.state.db.path),'enabled':True}).status_code==422
    assert client.put('/api/studio/private-source',json={'database_path':'C:/Windows/system.ini','enabled':True}).status_code==422
    assert client.put('/api/studio/private-source',json={'database_path':str(tmp_path/'missing.db'),'enabled':True}).status_code==404
    assert not (tmp_path/'missing.db').exists()
