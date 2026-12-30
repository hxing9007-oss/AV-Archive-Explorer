import asyncio,json,time
import pytest
from app.models import Work
from app.metasources.base import SourceRecord,ActorCredit,SourceError
from app.metasources.quality import valid,assess,DEFAULT
from app.metasources.service import MultiSource
from app.task_hub import TaskCancelled
from test_work_management import manager,finish

def record(code,source,title='原始标题',cover='',date='2026-01-01',actors=True):
    return SourceRecord(code,title=title,cover_url=cover,release_date=date,actors=[ActorCredit('演员甲',source=source)] if actors else [],genres=['旅行'],source=source,source_url='https://example.org/'+source)

def test_safe_merge_preserves_conflicting_values_and_tracks_sources():
    first=record('DEMO-001','one');second=record('DEMO-001','two',title='候选标题',cover='https://example.org/cover.jpg',date='2025-01-01')
    result=MultiSource.merge('DEMO-001',[first,second])
    assert result['title']=='原始标题' and result['release_date']=='2026-01-01'
    assert result['field_sources']['cover_url']['source']=='two'
    assert len(result['actors'])==1 and result['genres']==['旅行']
    assert {r['field'] for r in result['conflicts']} >= {'title','release_date'}
    with pytest.raises(SourceError):MultiSource.merge('DEMO-002',[first])
    assert valid('duration',0) and valid('anything',False)
    assert not valid('title','unknown') and not valid('release_date','2026-99-31')

def setup_providers(app,monkeypatch,keys,callback):
    class Provider:
        capabilities={'code'}
        def __init__(self,key):self.key=key
        def lookup(self,code):return callback(self.key,code)
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,*_:Provider(key))

def test_smart_fills_missing_cover_quick_stops_and_cache_avoids_requests(manager,monkeypatch):
    c,app,_,keys=manager;calls=[]
    def lookup(key,code):calls.append(key);return record(code,key,cover='https://example.org/cover.jpg' if key==keys[1] else '')
    setup_providers(app,monkeypatch,keys,lookup)
    quick=finish(c,c.post('/api/studio/work-lookup',json={'code':'DEMO-001','query_mode':'quick'}).json())
    assert calls==[keys[0]] and not quick['complete']
    calls.clear();smart=finish(c,c.post('/api/studio/work-lookup',json={'code':'DEMO-001','query_mode':'smart'}).json())
    assert calls==keys and smart['complete'] and smart['quality']['satisfied']
    calls.clear();cached=finish(c,c.post('/api/studio/work-lookup',json={'code':'DEMO-001','query_mode':'smart'}).json());assert cached['cached'] and not calls
    stats=c.get('/api/studio/public-sources').json()['items'];second=next(r for r in stats if r['id']==keys[1])
    assert second['statistics']['fields']['cover_url']==1

def test_complete_application_record_avoids_network_and_keeps_data(manager,monkeypatch):
    c,app,_,keys=manager;a=app.state.db.ensure_actor('演员甲');app.state.db.upsert(a['id'],Work('DEMO-001','可信本地标题','https://example.org/cover.jpg','https://example.org/local',source='local',release_date='2026-01-01',genres=['旅行'],detail_complete=True),None)
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:(_ for _ in ()).throw(AssertionError('network should not be consulted')))
    result=finish(c,c.post('/api/studio/work-lookup',json={'code':'DEMO-001'}).json())
    assert result['found'] and result['local_only'] and result['title']=='可信本地标题'
    assert result['attempted_sources']==[],result['quality']

def test_source_budget_stops_and_local_partial_survives_all_failures(manager,monkeypatch):
    c,app,_,keys=manager;calls=[]
    config=app.state.multi_source.configuration();config['enrichment']={'max_sources':1};app.state.multi_source.path.write_text(json.dumps(config),'utf-8')
    def lookup(key,code):calls.append(key);return record(code,key,cover='')
    setup_providers(app,monkeypatch,keys,lookup)
    result=finish(c,c.post('/api/studio/work-lookup',json={'code':'DEMO-001'}).json())
    assert calls==[keys[0]] and result['stop_reason']=='source_budget'
    a=app.state.db.ensure_actor('演员甲');app.state.db.upsert(a['id'],Work('DEMO-002','可信的缺图资料','','https://example.org/local',source='local',genres=['旅行']),None)
    def fail(key,code):raise SourceError('network_error','来源连接失败',502)
    setup_providers(app,monkeypatch,keys,fail)
    result=finish(c,c.post('/api/studio/work-lookup',json={'code':'DEMO-002'}).json());assert result['found'] and result['title']=='可信的缺图资料'

def test_time_budget_and_cancellation_stop_worker_result_use(manager):
    c,app,_,_=manager
    class Context:
        async def checkpoint(self):pass
    async def scenario():
        with pytest.raises(SourceError) as error:await app.state.multi_source.invoke(Context(),lambda:time.sleep(.1),time.monotonic()+.01)
        assert error.value.kind=='timeout'
        class Cancelled:
            async def checkpoint(self):raise TaskCancelled()
        with pytest.raises(TaskCancelled):await app.state.multi_source.invoke(Cancelled(),lambda:time.sleep(.1),time.monotonic()+1)
    asyncio.run(scenario())

def test_addition_checks_duplicate_before_network_and_checks_real_metadata(manager):
    c,app,pages,keys=manager;before=app.state.multi_source.path.read_bytes()
    dup=finish(c,c.post('/api/studio/public-sources/check-add',json={'source':{'name':'重复来源','base_url':'https://www.a.example.org'},'query':'DEMO-001'}).json())
    assert dup['duplicate'] and not pages.calls and app.state.multi_source.path.read_bytes()==before
    values={'name':'新增网站','base_url':'https://c.example.org','kind':'json','lookup_template':'https://c.example.org/movie/{code}','permitted':True}
    checked=finish(c,c.post('/api/studio/public-sources/check-add',json={'source':values,'query':'DEMO-001'}).json())
    assert checked['success'] and app.state.multi_source.path.read_bytes()==before
    assert c.post('/api/studio/public-sources/add',json={'preview_id':checked['preview_id'],'confirmed':False}).status_code==428
    added=c.post('/api/studio/public-sources/add',json={'preview_id':checked['preview_id'],'confirmed':True});assert added.status_code==201,added.text
    assert c.post('/api/studio/public-sources/add',json={'preview_id':checked['preview_id'],'confirmed':True}).status_code==409
    with app.state.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==0

def test_candidate_access_restrictions_cannot_be_enabled_and_legacy_add_deduplicates(manager):
    c,app,pages,keys=manager
    duplicate=c.post('/api/studio/metadata-sources',json={'name':'同站','base_url':'https://a.example.org','lookup_template':'https://a.example.org/movie/{code}','permitted':True})
    assert duplicate.status_code==409
    pages.block_first=True
    values={'name':'新受限来源','base_url':'https://blocked.example.org','lookup_template':'https://blocked.example.org/movie/{code}','kind':'json','permitted':True}
    original=pages.allowed
    def restricted(url):
        if 'blocked.example.org' in url:
            from app.metadata import MetadataError
            raise MetadataError('来源拒绝自动查询',403,'restricted')
        return original(url)
    pages.allowed=restricted
    checked=finish(c,c.post('/api/studio/public-sources/check-add',json={'source':values,'query':'DEMO-001'}).json())
    assert not checked['success'] and checked['status']=='restricted'
    assert c.post('/api/studio/public-sources/add',json={'preview_id':checked['preview_id'],'confirmed':True,'enabled':True}).status_code==422
    added=c.post('/api/studio/public-sources/add',json={'preview_id':checked['preview_id'],'confirmed':True,'enabled':False});assert added.status_code==201
    assert not next(s for s in added.json()['items'] if s['name']=='新受限来源')['enabled']
