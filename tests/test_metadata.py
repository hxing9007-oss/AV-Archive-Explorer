import asyncio
import json
import io
from pathlib import Path
import sqlite3
import time

from fastapi.testclient import TestClient
import pytest
from PIL import Image

from app.database import Database
from app.library import Library
from app.main import create_app
from app.models import Work
from app.metadata import MetadataError,MetadataManager,PublicFetcher,parse_metadata,public_url


HTML='''<html><head><meta charset="utf-8"><script type="application/ld+json">{"@context":"https://schema.org","@type":["Movie","CreativeWork"],"name":"DEMO-001 测试作品","identifier":{"value":"DEMO-001"},"description":"公开测试简介","datePublished":"2024-03-12","image":"/poster.jpg","actor":[{"name":"测试演员"}],"director":{"name":"测试导演"},"productionCompany":{"name":"测试制作商"},"publisher":{"name":"测试发行商"},"genre":["测试分类"],"duration":"PT120M","partOfSeries":{"name":"测试系列"}}</script></head><body></body></html>'''


class FixtureFetcher:
    interval=1
    def __init__(self):self.calls=[];self.blocked=False;self.error=None
    def allowed(self,url,cancel=None):
        if self.blocked:raise MetadataError('robots 禁止采集',403)
    def fetch(self,url,limit=2000000,cancel=None):
        self.calls.append(url)
        if self.error:raise MetadataError(self.error[0],self.error[1])
        if url.endswith('/poster.jpg'):
            data=io.BytesIO();Image.new('RGB',(640,900),'#536d56').save(data,'PNG')
            return data.getvalue(),{'content-type':'image/png'},url
        if 'search' in url:
            body='<html><head><title>搜索</title></head><body><a href="/movie">DEMO-001 测试作品</a><a href="/other">DEMO-002 另一测试作品</a></body></html>'
        elif 'other' in url:body=HTML.replace('DEMO-001','DEMO-002')
        else:body=HTML
        return body.encode(),{'content-type':'text/html; charset=utf-8'},url


def seed(path):
    db=Database(path);actor=db.ensure_actor('测试演员')
    for code in ('DEMO-001','DEMO-002'):db.upsert(actor['id'],Work(code,'原有标题 '+code,'','https://example.org/'+code,source='javbus'),None)
    return db,actor


def source(client):
    response=client.post('/api/metadata/sources',json={'name':'测试资料源','base_url':'https://example.org','search_template':'https://example.org/search?q={query}','permitted':True})
    assert response.status_code==201,response.text
    return response.json()['id']


def test_jsonld_open_graph_and_json_api_mapping():
    record=parse_metadata(HTML,'https://example.org/movie')[0]
    assert record['code']=='DEMO-001' and record['description']=='公开测试简介'
    assert record['performers']==['测试演员'] and record['director']=='测试导演'
    assert record['cover_url']=='https://example.org/poster.jpg' and record['release_date']=='2024-03-12'
    og=parse_metadata('<title>DEMO-002 原文</title><meta property="og:description" content="普通简介"><meta property="og:image" content="/b.png">','https://example.org/other')[0]
    assert og['description']=='普通简介' and og['code']=='DEMO-002'
    records=parse_metadata(json.dumps({'data':{'rows':[{'number':'DEMO-003','label':'测试API标题','summary':'API简介'}]}}),'https://example.org/api',kind='json',items_path='data.rows',mapping={'title':'label','code':'number','description':'summary'})
    assert records[0]['code']=='DEMO-003' and records[0]['description']=='API简介'
    with pytest.raises(MetadataError):parse_metadata('<title>Just a moment...</title>','https://example.org/')


def test_json_utf8_without_charset_preserves_markup_and_unicode(tmp_path):
    db,_=seed(tmp_path/'library.sqlite3');manager=MetadataManager(db,Library(db),FixtureFetcher())
    raw=json.dumps({'name':'DEMO-001 测试标题','description':'<p>甲 & 乙</p>'},ensure_ascii=False).encode()
    decoded=manager.decode(raw,{'content-type':'application/json'})
    assert json.loads(decoded)['description']=='<p>甲 & 乙</p>'
    assert parse_metadata(decoded,'https://example.org/api',kind='json')[0]['description']=='甲 & 乙'


@pytest.mark.parametrize('url',['file:///secret','javascript:alert(1)','https://user:pass@example.org/','https://example.org/login','https://example.org/movie?token=secret'])
def test_private_or_authenticated_urls_rejected(url):
    with pytest.raises(MetadataError):public_url(url)


def test_local_private_network_not_fetched():
    with pytest.raises(MetadataError):PublicFetcher().fetch('http://127.0.0.1/private')
    with pytest.raises(MetadataError):PublicFetcher().fetch('http://[::1]/private')


def test_search_url_preview_confirmation_cache_no_silent_overwrite(tmp_path):
    path=tmp_path/'library.sqlite3';seed(path);fetcher=FixtureFetcher()
    with TestClient(create_app(path,metadata_fetcher=fetcher)) as client:
        sid=source(client)
        for mode,query in [('code','DEMO-001'),('title','测试作品')]:
            result=client.post('/api/metadata/search',json={'code':'DEMO-001','query':query,'source_id':sid,'mode':mode})
            assert result.status_code==200 and result.json()['items']
        body={'code':'DEMO-001','url':'https://example.org/movie','confirmed':False}
        assert client.post('/api/metadata/preview',json=body).status_code==428
        body['confirmed']=True;preview=client.post('/api/metadata/preview',json=body).json()
        assert preview['match']=='exact' and preview['description']=='公开测试简介'
        assert client.get('/api/library/works/DEMO-001').json()['description']==''
        calls=len(fetcher.calls);cached=client.post('/api/metadata/preview',json=body).json();assert cached['id']==preview['id'] and len(fetcher.calls)==calls
        url='/api/metadata/previews/'+preview['id']+'/apply'
        assert client.post(url,json={}).status_code==428
        data={'confirmed':True,'include_cover':False,'edits':{'description':'手动核对后的简介'}}
        result=client.post(url,json=data);assert result.status_code==200 and result.json()['work']['description']=='手动核对后的简介'
        assert client.post(url,json=data).json()['already_applied']
        mismatch=client.post('/api/metadata/preview',json={**body,'url':'https://example.org/other','force':True}).json()
        assert mismatch['mismatch']
        assert client.post('/api/metadata/previews/'+mismatch['id']+'/apply',json={'confirmed':True,'include_cover':False}).status_code==409


def test_error_and_cancelled_sites_do_not_write_metadata(tmp_path):
    path=tmp_path/'library.sqlite3';seed(path);fetcher=FixtureFetcher()
    with TestClient(create_app(path,metadata_fetcher=fetcher)) as client:
        body={'code':'DEMO-001','url':'https://example.org/movie','confirmed':True,'force':True}
        for message,status in [('需要验证',403),('不存在',404),('限流',429),('离线',502)]:
            fetcher.error=(message,status);response=client.post('/api/metadata/preview',json=body);assert response.status_code==status
        fetcher.error=None;fetcher.blocked=True
        assert client.post('/api/metadata/preview',json=body).status_code==403
        assert client.get('/api/library/works/DEMO-001').json()['description']==''
        assert client.get('/api/openlist/sources').status_code==410
        assert client.get('/').status_code==200


def test_metadata_only_retains_personal_fields_and_blocks_streaming(tmp_path):
    path=tmp_path/'library.sqlite3';db,_=seed(path)
    with TestClient(create_app(path)) as client:
        assert client.post('/api/library/videos/local',json={'path':'unused'}).status_code==410
        assert client.put('/api/library/works/DEMO-001/favorite',json={'favorite':True}).status_code==200
        value=client.put('/api/library/works/DEMO-001',json={'title':'核对标题','description':'本地简介','performers':['甲演员'],'genres':['新类别'],'studio':'本地制作商'}).json()
        assert value['favorite'] and value['description']=='本地简介' and value['summary_zh']=='本地简介'
        assert '新类别' in value['genres'] and client.get('/works/DEMO-001').status_code==200


def test_batch_pending_pause_cancel_and_failures(tmp_path):
    path=tmp_path/'library.sqlite3';seed(path);fetcher=FixtureFetcher()
    with TestClient(create_app(path,metadata_fetcher=fetcher)) as client:
        sid=source(client);job=client.post('/api/metadata/tasks',json={'codes':['DEMO-001','DEMO-002'],'source_id':sid}).json()
        for _ in range(100):
            data=client.get('/api/metadata/tasks/'+job['id']).json()
            if data['state']=='completed':break
            time.sleep(.02)
        assert data['done']==2 and data['success']==2
        assert all(row['state']=='pending' for row in data['items'])
        assert client.get('/api/library/works/DEMO-001').json()['description']==''
        fetcher.error=('离线',502)
        job=client.post('/api/metadata/tasks',json={'codes':['DEMO-001'],'source_id':sid}).json()
        for _ in range(100):
            data=client.get('/api/metadata/tasks/'+job['id']).json()
            if data['state']=='completed':break
            time.sleep(.02)
        assert data['failed']==1 and data['items'][0]['error']=='离线'


def test_cache_cleanup_keeps_database_covers_and_video(tmp_path):
    db,_=seed(tmp_path/'library.sqlite3');lib=Library(db);images=tmp_path/'images';images.mkdir();cover=images/'kept.img';cover.write_bytes(b'cover')
    previews=tmp_path/'previews';previews.mkdir();old=previews/'old.img';old.write_bytes(b'temp')
    import os
    os.utime(old,(time.time()-100000,time.time()-100000))
    plan=lib.clear_cache();assert plan['temporary_images']==1 and cover.exists() and db.path.exists() and not old.exists()


def test_desktop_data_migration_preserves_source_and_does_not_overwrite(tmp_path):
    from desktop import migrate_legacy
    source_path=tmp_path/'old';source_path.mkdir();db,_=seed(source_path/'library.sqlite3');(source_path/'settings.json').write_text('{"sources":["javbus"]}')
    target=tmp_path/'new';assert migrate_legacy(source_path,target)
    with sqlite3.connect(target/'library.sqlite3') as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==2
    assert db.path.exists() and not migrate_legacy(source_path,target)


def test_cover_import_cache_and_crawler_keeps_confirmed_overrides(tmp_path):
    path=tmp_path/'library.sqlite3';db,actor=seed(path);fetcher=FixtureFetcher()
    with TestClient(create_app(path,metadata_fetcher=fetcher)) as client:
        assert client.put('/api/library/works/DEMO-001/cover',json={'content':'bm90IGFuIGltYWdl'}).status_code==422
        preview=client.post('/api/metadata/preview',json={'code':'DEMO-001','url':'https://example.org/movie','confirmed':True}).json()
        cover_url='/api/metadata/previews/'+preview['id']+'/cover'
        assert client.get(cover_url).content.startswith(b'\x89PNG')
        calls=len(fetcher.calls);assert client.get(cover_url).status_code==200 and len(fetcher.calls)==calls
        result=client.post('/api/metadata/previews/'+preview['id']+'/apply',json={'confirmed':True}).json()
        assert not result['warning'] and client.get('/api/library/works/DEMO-001/cover').content.startswith(b'\x89PNG')
        db.upsert(actor['id'],Work('DEMO-001','站点后来修改的标题','','https://example.org/DEMO-001',source='javbus'),None)
        assert client.get('/api/library/works/DEMO-001').json()['title']=='DEMO-001 测试作品'
        assert client.get('/guide').status_code==200


def test_metadata_only_deprecates_video_binding_routes(tmp_path):
    path=tmp_path/'library.sqlite3';seed(path)
    with TestClient(create_app(path)) as client:
        for endpoint in ['/api/library/videos/1/stream','/api/videos/files','/play/DEMO-001']:
            assert client.get(endpoint).status_code==410


def test_batch_pause_cancel_retry_and_completed_control(tmp_path):
    import threading
    path=tmp_path/'library.sqlite3';seed(path)
    class Slow(FixtureFetcher):
        def __init__(self):super().__init__();self.entered=threading.Event();self.release=threading.Event()
        def fetch(self,*args):
            self.entered.set();self.release.wait(3)
            return super().fetch(*args)
    fetcher=Slow()
    with TestClient(create_app(path,metadata_fetcher=fetcher)) as client:
        sid=source(client);job=client.post('/api/metadata/tasks',json={'codes':['DEMO-001','DEMO-002'],'source_id':sid}).json()
        assert fetcher.entered.wait(2)
        endpoint='/api/metadata/tasks/'+job['id']
        assert client.post(endpoint+'/control',json={'action':'pause'}).json()['state']=='paused'
        fetcher.release.set();time.sleep(.15)
        data=client.get(endpoint).json();assert data['state']=='paused' and data['done']<=1
        assert client.post(endpoint+'/control',json={'action':'resume'}).status_code==200
        assert client.post(endpoint+'/control',json={'action':'cancel'}).status_code==200
        for _ in range(100):
            data=client.get(endpoint).json()
            if data['state'] in {'cancelled','completed'}:break
            time.sleep(.02)
        assert data['state'] in {'cancelled','completed'}
        assert client.post(endpoint+'/control',json={'action':'resume'}).status_code==422
