import json
import pytest
from app.metasources.base import SourceError
from app.metasources.libredmm import LibreDMM
from app.metasources.javlibrary import JavLibrary
from app.metasources.javdb import JavDBPublic
from app.metasources.tokyohot import TokyoHot
from app.metasources.aventertainment import AVEntertainment
from app.metasources.dlgetchu import DLGetchu
from app.metasources.javstash import JAVStash

@pytest.mark.parametrize('provider,code',[(JavDBPublic,'DEMO-001'),(TokyoHot,'N-1234'),(AVEntertainment,'DEMO-001')])
def test_independent_labeled_html_parsers_and_mismatch(provider,code):
    raw=f'<html><h1>公开元数据示例</h1><h2 class="title">公开元数据示例</h2><dl><dt>品番</dt><dd>{code}</dd><dt>Release Date</dt><dd>2026-01-01</dd><dt>出演者</dt><dd><a href="/actors/a">演员甲</a></dd><dt>ジャンル</dt><dd><a>旅行</a></dd></dl><img class="video-cover" src="/jacket.jpg"><div id="PlayerCover"><img src="/jacket.jpg"></div></html>'
    source=provider({'base_url':'https://example.org'},None);record=source.parse(raw,'https://example.org/detail',code)
    assert record.title and record.actors and record.release_date=='2026-01-01'
    with pytest.raises(SourceError):source.parse(raw,'https://example.org/detail','OTHER-999')

def test_javlibrary_exact_page_identity_and_labels():
    source=JavLibrary({'base_url':'https://example.org'},None)
    raw='<div id="video_id"><span class="text">DEMO-001</span></div><div id="video_title"><h3>公开资料</h3></div><div id="video_cast"><a href="?s=a">演员甲</a></div><div id="video_date"><span class="text">2026-01-01</span></div><img id="video_jacket_img" src="/cover.jpg">'
    assert source.parse(raw,'https://example.org/cn/?v=a','DEMO-001').actors[0].name=='演员甲'
    with pytest.raises(SourceError):source.parse('<title>Just a moment</title>','https://example.org/','DEMO-001')

def test_libredmm_json_contract_and_pending_not_success():
    class Client:
        data={'normalized_id':'DEMO-001','title':'公开资料','date':'2026-01-01','volume':6000,'cover_image_url':'/cover.jpg','actresses':[{'name':'演员甲'}],'genres':['旅行']}
        def get(self,url):return json.dumps(self.data).encode(),{},url
    client=Client();source=LibreDMM({'base_url':'https://example.org'},client)
    record=source.lookup('DEMO-001');assert record.duration=='100' and record.actors
    client.data={'err':'processing'}
    with pytest.raises(SourceError) as error:source.lookup('DEMO-001')
    assert error.value.kind=='pending'

def test_dlgetchu_requires_its_own_verified_id_not_arbitrary_code():
    source=DLGetchu({'base_url':'https://example.org'},None)
    with pytest.raises(SourceError):source.lookup('SSIS-001')
    record=source.parse('<h1>公开资料</h1><p>作品ID：12345</p><img src="/data/item_img/a/12345top.jpg">','https://example.org/i/item12345','GETCHU-12345','12345')
    assert record.code=='GETCHU-12345'

def test_javstash_missing_key_no_request_and_matching_scene_required():
    class NoNetwork:
        def post_json(self,*args,**kwargs):raise AssertionError('no authorization')
    with pytest.raises(SourceError) as error:JAVStash({'base_url':'https://example.org','_credentials':{}},NoNetwork()).lookup('DEMO-001')
    assert error.value.kind=='credentials_required'
    class API:
        def post_json(self,url,data,headers):
            assert headers['ApiKey']=='test-only'
            return json.dumps({'data':{'searchScene':[{'id':'x','code':'OTHER-001','title':'不匹配'},{'id':'y','code':'DEMO-001','title':'公开资料','duration':600,'performers':[{'performer':{'id':'a','name':'演员甲'}}]}]}}).encode(),{},url
    record=JAVStash({'base_url':'https://example.org','_credentials':{'javstash_key':'test-only'}},API()).lookup('DEMO-001')
    assert record.code=='DEMO-001' and record.duration=='10'
