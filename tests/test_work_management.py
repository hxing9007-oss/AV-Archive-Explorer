import io,json,time
from urllib.parse import urlsplit,parse_qs
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from app.main import create_app
from app.models import Work
from app.metadata import MetadataError


class Pages:
    def __init__(self):self.calls=[];self.block_first=False
    def allowed(self,url):
        if self.block_first and urlsplit(url).hostname=='a.example.org':raise MetadataError('来源限制自动访问',403)
    def fetch(self,url,limit=4_000_000,request_headers=None,**kwargs):
        self.calls.append(url);p=urlsplit(url);second=p.hostname=='b.example.org'
        if p.path.endswith('.jpg'):
            image=io.BytesIO();Image.new('RGB',(300,420),'#335533').save(image,'JPEG');return image.getvalue(),{'content-type':'image/jpeg'},url
        actor={'name':'测试演员甲','id':'person-b' if second else 'person-a','url':'https://'+p.hostname+'/person','aliases':['测试别名']}
        def work(code):
            return {'code':code,'title':('来源乙' if second else '来源甲')+'作品资料','actors':[actor['name']],
                'cover_url':'https://b.example.org/'+code+'.jpg' if second else '', 'release_date':'2026-01-01',
                'genres':['补充标签' if second else '原始标签'],'publisher':'发行商','studio':'补齐制作商' if second else '', 'duration':'120'}
        if p.path=='/actors':data={'actors':[actor]}
        elif p.path.startswith('/actor/'):
            page=int(parse_qs(p.query).get('page',['1'])[0])
            data={'items':[work('DEMO-002' if second and page==2 else 'DEMO-001')],'has_more':second and page==1,'total':2 if second else 1}
        elif p.path.startswith('/movie/'):data=work(p.path.rsplit('/',1)[1])
        else:raise MetadataError('测试来源没有此公开资源',404)
        return json.dumps(data,ensure_ascii=False).encode(),{'content-type':'application/json'},url


def finish(c,t):
    for _ in range(700):
        result=c.get('/api/studio/tasks/'+t['id']).json()
        if result['state'] not in {'running','queued','paused','cancelling'}:
            assert result['state']=='completed',result
            return result['result']
        time.sleep(.01)
    raise AssertionError('任务未完成')


@pytest.fixture
def manager(tmp_path):
    pages=Pages();app=create_app(tmp_path/'library.sqlite3',source_fetcher=pages)
    with TestClient(app) as c:
        app.state.settings.save({'download_images':True})
        multi=app.state.multi_source;config=json.loads(multi.path.read_text('utf-8'))
        for value in config['sources'].values():value['enabled']=False
        multi.path.write_text(json.dumps(config),'utf-8')
        keys=[]
        for label,host in [('甲','a.example.org'),('乙','b.example.org')]:
            r=c.post('/api/studio/metadata-sources',json={'name':'自定义来源'+label,'base_url':'https://'+host,'kind':'json','permitted':True,
                'lookup_template':'https://'+host+'/movie/{code}','actor_search_template':'https://'+host+'/actors?q={query}',
                'catalog_template':'https://'+host+'/actor/{actor_id}?page={page}','actor_items_path':'actors'})
            assert r.status_code==201,r.text
            keys.append(next(s['id'] for s in r.json()['items'] if s['name']=='自定义来源'+label))
        for key in keys:
            options=multi.configuration()['sources'][key]
            multi.save_query_test(key,options,'code',{'status':'available','success':True})
        yield c,app,pages,keys


def lookup(c):return finish(c,c.post('/api/studio/work-lookup',json={'code':'demo_001'}).json())


def test_add_work_existing_new_actor_and_repeated_add_are_atomic(manager):
    c,app,pages,keys=manager;p=lookup(c)
    assert p['cover_url'] and p['title'].startswith('来源甲') and p['studio']=='补齐制作商'
    assert c.post('/api/studio/works/add',json={'preview_id':p['id'],'actor_name':'测试演员甲'}).status_code==428
    added=c.post('/api/studio/works/add',json={'preview_id':p['id'],'actor_name':'测试演员甲','confirmed':True})
    assert added.status_code==201,added.text
    a=added.json();assert a['actor_created'] and a['work_created'] and a['linked']
    for _ in range(2):
        again=c.post('/api/studio/works/add',json={'preview_id':p['id'],'actor_id':a['actor_id'],'confirmed':True})
        assert again.status_code==201 and not again.json()['linked'] and not again.json()['work_created']
    duplicate=c.post('/api/studio/works/add',json={'preview_id':p['id'],'actor_name':'测试演员甲','confirmed':True})
    assert duplicate.status_code==409
    assert c.get('/api/studio/actors').json()['total']==1
    assert c.get('/api/studio/actors/'+str(a['actor_id'])+'/works').json()['total']==1
    with app.state.db.connect() as con:assert not con.execute('PRAGMA foreign_key_check').fetchall()


def test_source_order_catalog_union_and_missing_cover_fields_are_supplemented(manager):
    c,app,pages,keys=manager;a=app.state.db.ensure_actor('测试演员甲')
    result=finish(c,c.post(f"/api/studio/actors/{a['id']}/sync-works",json={'mode':'deep'}).json())
    assert result['missing_count']==2 and result['works_imported']==0
    assert [s['source'] for s in result['reports']]==keys
    assert result['reports'][1]['pages']==2
    assert c.get(f"/api/studio/actors/{a['id']}/works").json()['total']==0
    result=finish(c,c.post(f"/api/studio/actors/{a['id']}/catalog-import",json={'preview_id':result['preview_id'],'codes':['DEMO-001','DEMO-002'],'confirmed':True}).json())
    assert result['new_count']==2 and not result['failed']
    rows=c.get(f"/api/studio/actors/{a['id']}/works").json();assert rows['total']==2
    work=app.state.library.work('DEMO-001')
    assert work['title'].startswith('来源甲') and work['studio']=='补齐制作商' and work['cover_url'].startswith('https://b.example.org/')
    with app.state.db.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM work_sources WHERE code='DEMO-001'").fetchone()[0]==2
        assert con.execute("SELECT COUNT(*) FROM source_terms WHERE code='DEMO-001'").fetchone()[0]==2
        assert con.execute('SELECT COUNT(*) FROM actor_works').fetchone()[0]==2
    again=finish(c,c.post(f"/api/studio/actors/{a['id']}/sync-works",json={'mode':'quick'}).json())
    assert again['missing_count']==0 and c.get(f"/api/studio/actors/{a['id']}/works").json()['total']==2
    assert c.get('/api/library/works/DEMO-001/cover').headers['content-type']=='image/jpeg'


def test_restricted_source_falls_back_and_configuration_validates(manager):
    c,app,pages,keys=manager;pages.block_first=True
    p=lookup(c);assert p['found'] and p['sources'][0]['id']==keys[1] and p['errors'][0]['kind']=='restricted'
    assert c.post('/api/studio/metadata-sources',json={'name':'坏模板','base_url':'https://example.org','lookup_template':'https://other.example.org/{code}'}).status_code==422
    assert c.post('/api/studio/metadata-sources',json={'name':'内网','base_url':'http://127.0.0.1','lookup_template':'http://127.0.0.1/{code}'}).status_code==422
    assert c.put('/api/studio/metadata-sources/order',json={'priority':[keys[0],keys[0]]}).status_code==410
    sources=c.get('/api/studio/public-sources').json();assert 'priority' not in sources


def seed_delete(app):
    db=app.state.db;a=db.ensure_actor('删除测试演员');b=db.ensure_actor('共享演员')
    for code,tags in [('ABC-001',['タグ甲']),('ABC-002',['保留标签']),('DEF-003',[])]:
        db.upsert(a['id'],Work(code,'作品 '+code,'','https://example.org/'+code,genres=tags,detail_complete=True),None)
    db.upsert(b['id'],Work('ABC-001','共享作品','','https://example.org/ABC-001',genres=['タグ甲'],detail_complete=True),None)
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO term_labels VALUES('タグ甲','中文甲','local')")
        con.execute("INSERT OR IGNORE INTO managed_tags(name) VALUES('自定义标签')")
        con.execute("INSERT OR IGNORE INTO work_custom_tags VALUES('DEF-003','自定义标签')")
    app.state.catalog.refresh_text()
    return a,b


def test_include_exclude_delete_preview_and_video_retention(manager,tmp_path):
    c,app,pages,keys=manager;a,b=seed_delete(app)
    include=c.post('/api/studio/works/delete-preview',json={'kind':'tags','mode':'include','tags':['中文甲']}).json()
    assert include['count']==1 and include['actor_count']==2
    assert c.post('/api/studio/works/delete-preview',json={'kind':'tags','mode':'include','tags':['中文甲','保留标签']}).json()['count']==2
    assert c.post('/api/studio/works/delete-preview',json={'kind':'tags','mode':'exclude','tags':['中文甲','保留标签']}).json()['count']==1
    exclude=c.post('/api/studio/works/delete-preview',json={'kind':'tags','mode':'exclude','tags':['保留标签']}).json()
    assert exclude['count']==2
    custom=c.post('/api/studio/works/delete-preview',json={'kind':'tags','tags':['自定义标签']}).json();assert custom['count']==1
    assert c.post('/api/studio/works/delete-preview',json={'kind':'tags','tags':[]}).status_code==422
    assert c.post('/api/studio/works/delete-preview/'+exclude['id']+'/apply',json={}).status_code==428
    video=tmp_path/'ABC-001.mp4';video.write_bytes(b'local-video-preserved')
    record=app.state.library.register_local(str(video),'ABC-001');assert record['code']=='ABC-001'
    exclude=c.post('/api/studio/works/delete-preview',json={'kind':'tags','mode':'exclude','tags':['保留标签']}).json()
    result=c.post('/api/studio/works/delete-preview/'+exclude['id']+'/apply',json={'confirmed':True})
    assert result.status_code==200,result.text
    assert result.json()['deleted']==2 and result.json()['video_files_preserved'] and video.exists()
    assert c.get('/api/library/works/ABC-001').status_code==404 and c.get('/api/library/works/ABC-002').status_code==200
    assert c.get('/api/studio/actors').json()['total']==2
    with app.state.db.connect() as con:
        assert con.execute('SELECT COUNT(*) FROM video_files').fetchone()[0]==0
        assert not con.execute('PRAGMA foreign_key_check').fetchall()
    assert c.post('/api/studio/works/delete-preview/'+exclude['id']+'/apply',json={'confirmed':True}).status_code==409


def test_prefix_deletion_and_stale_preview_guard(manager):
    c,app,pages,keys=manager;a,b=seed_delete(app)
    assert c.post('/api/studio/works/delete-preview',json={'kind':'prefix','prefix':'%'}).status_code==422
    preview=c.post('/api/studio/works/delete-preview',json={'kind':'prefix','prefix':'abc_'}).json();assert preview['count']==2
    c.patch('/api/studio/works/ABC-001/preference',json={'rating':9})
    assert c.post('/api/studio/works/delete-preview/'+preview['id']+'/apply',json={'confirmed':True}).status_code==409
    preview=c.post('/api/studio/works/delete-preview',json={'kind':'prefix','prefix':'abc-'}).json()
    r=c.post('/api/studio/works/delete-preview/'+preview['id']+'/apply',json={'confirmed':True})
    assert r.status_code==200 and r.json()['deleted']==2
    assert c.get('/api/library/works/DEF-003').status_code==200
