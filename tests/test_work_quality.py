import asyncio,hashlib,io,json,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from app.main import create_app
from app.database import Database
from app.models import Work
from app.metasources.base import SourceRecord,ActorCredit,SourceError
from app.work_quality import LABELS,valid_field,install
from app.task_hub import TaskCancelled
from app.studio_common import StudioError

@pytest.fixture(scope='module')
def app_client(tmp_path_factory):
    path=tmp_path_factory.mktemp('quality')/'library.sqlite3'
    with TestClient(create_app(path)) as client:yield client

@pytest.fixture
def env(app_client,monkeypatch):
    c=app_client;s=c.app.state;db=s.db
    with db.connect() as con:
        con.execute('DELETE FROM works');con.execute('DELETE FROM actors')
    a=db.ensure_actor('公开测试演员')
    db.upsert(a['id'],Work('DEMO-001','DEMO-001','','https://example.org/work/1'),None)
    monkeypatch.setattr('app.network.send_once',Mock(side_effect=AssertionError('检测及 Mock 测试不得访问真实网络')))
    return c,s,db

def set_values(env,**values):
    with env[2].connect() as con:con.execute('UPDATE works SET '+','.join(k+'=?' for k in values)+' WHERE code=?',[*values.values(),'DEMO-001'])
def record(**values):
    return SourceRecord(code='DEMO-001',title='公開資料のテスト作品',source='jav321',source_url='https://example.org/work/1',**values)
def assess(env):return env[1].work_quality.assess('DEMO-001')
def image(env):
    url='https://example.org/DEMO-001.jpg';set_values(env,cover_url=url,large_cover_url=url)
    raw=io.BytesIO();Image.new('RGB',(64,48),'blue').save(raw,format='PNG')
    key=hashlib.sha256(('original:cover:'+url).encode()).hexdigest();path=env[2].path.parent/'images'/(key+'.img');path.write_bytes(raw.getvalue())
    env[2].save_image('DEMO-001','cover',url,url,key,'image/png')
    return path
def ctx():
    class Context:
        async def checkpoint(self):pass
        def progress(self,*args,**kwargs):pass
    return Context()
def run(env,selected):return asyncio.run(env[1].quality_enrichment.enrich_one(ctx(),'DEMO-001',selected,time.monotonic()+30))
def providers(monkeypatch,env,records):
    options=[];calls=[]
    for i,r in enumerate(records):
        key='test'+str(i);r.source=key
        options.append({'id':key,'name':key,'fields':list(LABELS),'capability_status':'parser_supported','private':False,'options':{},'order':i,'paused':False,'success_rate':None,'average_seconds':None})
    monkeypatch.setattr('app.quality_enrichment.sources',lambda *args:(env[1].multi_source.configuration(),options))
    def adapter(key,*args):
        def lookup(code):
            calls.append(key);r=records[int(key[4:])]
            if isinstance(r.description,Exception):raise r.description
            return r
        return SimpleNamespace(capabilities={'code'},lookup=lookup)
    monkeypatch.setattr(env[1].multi_source,'adapter',adapter)
    return calls

def test_complete_score_and_na(env):
    set_values(env,title_ja='公開資料のテスト作品',title_zh='公开资料测试作品',release_date='2025-01-01',duration='120',studio='制作会社',publisher='发行商',series='系列',director='导演',description='これは公開作品の説明として十分な長さを持つ資料です。',summary_original='これは公開作品の説明として十分な長さを持つ資料です。',summary_ja='これは公開作品の説明として十分な長さを持つ資料です。',summary_language='ja',summary_zh='这是一段公开作品介绍，内容用于验证资料完整性。')
    image(env)
    with env[2].connect() as con:con.execute("INSERT OR IGNORE INTO work_terms(code,kind,name) VALUES('DEMO-001','category','旅行')")
    env[1].work_quality.annotate('DEMO-001','samples','not_applicable',confirmed=True)
    assert assess(env)['score']==100

def test_missing_fields(env):
    r=assess(env);assert 'release_date' in r['needs'] and 'summary_original' in r['needs'];assert r['fields']['actors']['state']=='complete'

@pytest.mark.parametrize('field,value',[('studio','未知'),('title_ja','DEMO-001'),('duration','99999'),('release_date','2025-99-99'),('title_en','N/A')])
def test_invalid_placeholders(field,value):assert not valid_field(field,value)

def test_na_normalizes_score(env):
    before=assess(env)['score'];env[1].work_quality.annotate('DEMO-001','samples','not_applicable',confirmed=True)
    assert assess(env)['score']>before

def test_assessment_no_network(env):
    c=env[0];assert c.get('/api/studio/works/DEMO-001/quality').json()['local_only'];assert c.post('/api/studio/quality/list',json={}).json()['total']==1

def test_keep_valid_and_record_conflict(env):
    set_values(env,studio='本地制作商')
    env[1].quality_enrichment.merge('DEMO-001',record(studio='来源不同制作商'),{'studio'})
    r=assess(env);assert r['fields']['studio']['value']=='本地制作商';assert r['fields']['studio']['state']=='pending'

def test_manual_protected(env):
    set_values(env,studio='未知',metadata_overrides=json.dumps({'studio':'未知'}))
    env[1].quality_enrichment.merge('DEMO-001',record(studio='来源制作商'),{'studio'})
    assert assess(env)['fields']['studio']['value']=='未知'


def test_summary_original_does_not_replace_an_existing_translation(env):
    original='这是人工校对的中文简介，用于确认补全原文时仍保留我的译文。'
    set_values(env,summary_zh=original,metadata_overrides=json.dumps({'summary_zh':original}))
    source=record(description_ja='これは作品の背景を解説する公開された紹介文です。')
    env[1].quality_enrichment.merge('DEMO-001',source,{'summary_original'})
    with env[2].connect() as con:
        row=con.execute("SELECT summary_zh,summary_original FROM works WHERE code='DEMO-001'").fetchone()
        assert tuple(row)==(original,source.description_ja)

def test_multiple_sources_fill_only_missing(env):
    e=env[1].quality_enrichment
    e.merge('DEMO-001',record(studio='制作会社'),{'studio','duration'})
    e.merge('DEMO-001',record(studio='制作会社',duration='120'),{'duration'})
    r=assess(env);assert r['fields']['studio']['state']=='complete';assert r['fields']['duration']['value']=='120'

def test_wrong_identity_rejected(env):
    r=record(studio='错误资料');r.code='DEMO-002'
    with pytest.raises(SourceError):env[1].quality_enrichment.merge('DEMO-001',r,{'studio'})
    assert not assess(env)['fields']['studio']['value']

def test_padding_identity_mapping():
    from app.sample_identity import display_matches
    assert display_matches('IPX-535','ipx00535');assert not display_matches('IPX-535','ipx00536')

def test_existing_english_only_translates_locally(env,monkeypatch):
    raw='This is a public description of the documentary and its production background.'
    set_values(env,description=raw,summary_original=raw,summary_language='en')
    calls=providers(monkeypatch,env,[record()]);translate=Mock(return_value={'summary_zh':'公开纪录片资料介绍'})
    monkeypatch.setattr(env[1].multi_source.summaries,'refresh',translate)
    run(env,['summary_zh']);assert not calls;translate.assert_called_once();assert translate.call_args.kwargs['fetch'] is False

def test_existing_cover_not_downloaded(env,monkeypatch):
    image(env);calls=providers(monkeypatch,env,[record(cover_url='https://example.org/other.jpg')]);run(env,['cover']);assert calls==[]

def test_corrupt_cover_detected(env):
    path=image(env);path.write_bytes(b'broken');assert assess(env)['fields']['cover']['state']=='invalid'

def test_image_url_not_complete(env):
    set_values(env,cover_url='https://example.org/test.jpg');assert assess(env)['fields']['cover']['state']=='pending'

def test_existing_stills_not_downloaded(env,monkeypatch):
    q=env[1].work_quality;old=q.assess
    def report(code):
        r=old(code);r['fields']['samples'].update(state='complete',value=1);r['needs']=[f for f in r['needs'] if f!='samples'];return r
    monkeypatch.setattr(q,'assess',report);calls=providers(monkeypatch,env,[record()]);run(env,['samples']);assert not calls

def test_one_page_for_multiple_fields(env,monkeypatch):
    calls=providers(monkeypatch,env,[record(studio='制作会社',duration='120')]);run(env,['studio','duration']);assert calls==['test0']

def test_cached_source_used(env,monkeypatch):
    r=record(studio='制作会社',duration='120');calls=providers(monkeypatch,env,[r]);env[1].quality_enrichment.store('DEMO-001',r,{'studio','duration'})
    run(env,['studio','duration']);assert calls==[];assert assess(env)['fields']['studio']['value']=='制作会社'

def test_source_cooldown_skipped(env,monkeypatch):
    calls=providers(monkeypatch,env,[record(studio='制作会社')]);import app.quality_enrichment as module
    base=module.sources;monkeypatch.setattr(module,'sources',lambda *args:(base(*args)[0],[{**p,'paused':True} for p in base(*args)[1]]))
    run(env,['studio']);assert not calls;assert assess(env)['fields']['studio']['state']=='failed'

def test_timeout_failure_preserves_old(env,monkeypatch):
    set_values(env,title_ja='元のタイトルです');r=record();r.description=SourceError('timeout','请求超时');providers(monkeypatch,env,[r]);run(env,['studio'])
    assert assess(env)['fields']['title_ja']['value']=='元のタイトルです';assert assess(env)['fields']['studio']['state']=='failed'

def test_batch_scan_local_only(env):
    c=env[0];task=c.post('/api/studio/quality/scan',json={}).json()
    for _ in range(100):
        result=c.get('/api/studio/tasks/'+task['id']).json()
        if result['state'] not in {'running','queued'}:break
        time.sleep(.02)
    assert result['state']=='completed';assert result['result']['local_only']
    assert result['result']['abnormal']==1
    assert 'release_date' in result['result']['items'][0]['fillable']

def test_enrichment_requires_confirmation(env):
    response=env[0].post('/api/studio/quality/enrich',json={'codes':['DEMO-001'],'fields':['studio']});assert response.status_code==428


@pytest.mark.parametrize('found', [True, False])
def test_managed_route_only_uses_matching_official_then_verified_fallback(env,monkeypatch,found):
    from app.work_route import WorkRoute
    calls=[]
    e=env[1].quality_enrichment
    options={'database_path':'dummy','base_url':'https://example.org'}
    cfg={**env[1].multi_source.configuration(),'sources':{'r18local':options}}
    def provider(key,fields):
        return {'id':key,'name':key,'fields':fields,'options':options,'order':0,'private':key=='r18local','paused':False}
    rows=[provider('jav321',['duration']),provider('moodyz',['studio']),provider('r18local',['studio','duration']),
          provider('s1',['studio']),provider('unchecked',['duration'])]
    monkeypatch.setattr('app.quality_enrichment.sources',lambda *args:(cfg,rows))
    monkeypatch.setattr(WorkRoute,'manufacturer',lambda *args:('s1','测试证据'))
    monkeypatch.setattr(WorkRoute,'network',lambda *args:[{**row,'stage':2 if row['id']=='s1' else 3}
                          for row in rows if row['id'] in {'s1','jav321'}])
    def local(*args):
        calls.append('r18local')
        if not found:return []
        item=record(studio='R18 Maker');item.source='r18local';return [item]
    monkeypatch.setattr(WorkRoute,'r18',local)
    def adapter(key,*args):
        def lookup(code):
            calls.append(key)
            item=record(**({'duration':'120'} if key=='jav321' else {'studio':'S1'}))
            item.source=key
            return item
        return SimpleNamespace(capabilities={'code'},lookup=lookup)
    monkeypatch.setattr(WorkRoute,'lookup',lambda self,item,*_:adapter(item['id']).lookup(self.code))
    result=asyncio.run(e.enrich_one(ctx(),'DEMO-001',['studio','duration'],time.monotonic()+30,routed=True))
    assert calls==(['r18local','jav321'] if found else ['r18local','s1','jav321'])
    assert {row['source']:row['state'] for row in result['sources']}['moodyz']=='skipped'
    assert set(result['changed'])=={'studio','duration'}


def test_manufacturer_evidence_exact_ambiguous_and_historical(tmp_path):
    from app.quality_routing import identify
    from app.cinema_mappings import source_stamp
    source=tmp_path/'r18.db';source.touch()
    options={'database_path':str(source)}
    analysis=tmp_path/'cinema_r18_analysis.json'
    makers={'1':{'id':1,'name':'アイデアポケット','name_en':'Idea Pocket','prefixes':[['IPX',200],['IPZZ',44]],
                 'prefix_decades':{'IPX':{'202':200}}},
            '2':{'id':2,'name':'Historical Company','name_en':'','prefixes':[['IPX',5],['IPZZ',42]],
                 'prefix_decades':{'IPX':{'201':5}}}}
    analysis.write_text(json.dumps({'version':1,'source':source_stamp(source),'items':makers}),encoding='utf-8')
    assert identify('IPX-99999',[],tmp_path,options,'2025')[0]=='ideapocket'
    assert identify('IPX-99999',[],tmp_path,options,'2012')[0] is None
    assert identify('IPZZ-99999',[],tmp_path,options)[0] is None
    assert identify('UNKNOWN-01',[],tmp_path,options)[0] is None
    assert identify('IPZZ-99999',[record(studio='S1')],tmp_path,options)[0]=='s1'
    assert identify('IPX-99999',[record(studio='S1'),record(studio='MOODYZ')],tmp_path,options)[0] is None


def test_source_events_keep_batch_progress(env,monkeypatch):
    from app.task_errors import ItemContext
    batch=Mock()
    item=ItemContext(batch)
    item.progress(1,2,'正在核对来源',source_activity={'code':'DEMO-001','sources':[]},phase='ignored')
    batch.progress.assert_called_once_with(message='正在核对来源',source_activity={'code':'DEMO-001','sources':[]})

def test_live_score_updates(env):
    before=assess(env)['score'];set_values(env,release_date='2025-01-01');assert assess(env)['score']>before

def test_csv_export_and_ui_hook(env):
    c=env[0];r=c.post('/api/studio/quality/export',json={});assert r.status_code==200 and 'DEMO-001' in r.text
    assert 'work-quality.js' in c.get('/works/DEMO-001').text
    assert 'checkSelected([...state.selected])' in Path('static/studio.js').read_text('utf-8')

def test_atomic_rollback(env,monkeypatch):
    import app.quality_enrichment as module
    monkeypatch.setattr(module,'audit',Mock(side_effect=RuntimeError('模拟事务失败')))
    with pytest.raises(RuntimeError):env[1].quality_enrichment.merge('DEMO-001',record(studio='制作会社'),{'studio'})
    assert not assess(env)['fields']['studio']['value']

def test_backup_before_schema(tmp_path):
    db=Database(tmp_path/'db.sqlite3');calls=[]
    install(db,lambda reason:calls.append(reason));assert calls==['before-work-quality-v1']
    install(db,lambda reason:calls.append(reason));assert len(calls)==1

def test_pause_resume_cancel(env):
    from app.task_hub import TaskContext
    async def check():
        context=TaskContext(env[1].task_hub,{});context.gate.clear();task=asyncio.create_task(context.checkpoint());await asyncio.sleep(0);assert not task.done();context.gate.set();await task
        context.cancelled=True
        with pytest.raises(TaskCancelled):await context.checkpoint()
    asyncio.run(check())

def test_unknown_source_capability_not_assumed(env):
    from app.quality_capabilities import sources
    _,items=sources(env[1].multi_source,'DEMO-001')
    assert all('fields' in p and 'capability_status' in p for p in items)

def test_actor_tag_unique_merge(env):
    with env[2].connect() as con:con.execute("DELETE FROM actor_works WHERE code='DEMO-001'")
    set_values(env,performers_json='[]')
    r=record(actors=[ActorCredit(name='公开测试演员'),ActorCredit(name='新增测试演员')],genres=['旅行','旅行'])
    e=env[1].quality_enrichment;e.merge('DEMO-001',r,{'actors','genres'});e.merge('DEMO-001',r,{'actors','genres'})
    with env[2].connect() as con:
        assert con.execute("SELECT COUNT(*) FROM actor_works WHERE code='DEMO-001'").fetchone()[0]==2
        assert con.execute("SELECT COUNT(*) FROM work_terms WHERE code='DEMO-001' AND name='旅行'").fetchone()[0]==1

def test_no_field_does_not_mean_network_failure(env,monkeypatch):
    calls=providers(monkeypatch,env,[record()]);run(env,['studio']);assert calls==['test0'];assert assess(env)['fields']['studio']['state']=='not_provided'
    run(env,['studio']);assert calls==['test0']

def test_active_task_coalesced(env):
    async def check():
        from app.task_hub import TaskHub
        e=env[1].quality_enrichment;original=e.hub;hub=TaskHub(env[2]);e.hub=hub;gate=asyncio.Event()
        async def handler(context,args):await gate.wait();return {}
        hub.register('quality_enrich',handler)
        try:
            first=await e.start(['DEMO-001'],['studio'],True);second=await e.start(['DEMO-001'],['studio'],True)
            assert first['id']==second['id'];gate.set();await hub.tasks[first['id']]
        finally:e.hub=original;e.active.clear()
    asyncio.run(check())

def test_sample_bytes_identity_and_partial(env):
    s=env[1];urls=['https://example.org/demo-001-1.jpg','https://example.org/demo-001-2.jpg'];rows=s.samples.add('DEMO-001',urls,'jav321','https://example.org/work/1',{'record_code':'DEMO-001','record_id':'https://example.org/work/1','sample_urls':urls})
    raw=io.BytesIO();Image.new('RGB',(64,48),'green').save(raw,format='PNG');body=raw.getvalue();folder=s.samples.root/'DEMO-001';folder.mkdir(exist_ok=True);(folder/'verified.img').write_bytes(body)
    with s.db.connect() as con:con.execute("UPDATE work_samples SET state='complete',cache_name='verified.img',sha256=?,diagnostics_json=? WHERE code='DEMO-001' AND position=?",(hashlib.sha256(body).hexdigest(),json.dumps({'identity_status':'verified','identity_basis':'测试已核对的作品记录'}),rows[0]['position']))
    r=assess(env)['fields']['samples'];assert r['value']==1;assert r['state']=='pending'
    (folder/'verified.img').write_bytes(b'broken');assert assess(env)['fields']['samples']['value']==0

def test_chinese_title_translated_locally(env,monkeypatch):
    set_values(env,title='公開資料のテスト作品',title_ja='公開資料のテスト作品',title_zh='')
    calls=providers(monkeypatch,env,[record()]);localizer=env[1].multi_source.bilingual
    monkeypatch.setattr(localizer,'configured',lambda:True)
    translator=Mock(side_effect=lambda units:[(units[0],'公开资料测试作品','')]);monkeypatch.setattr(localizer,'translate_batch',translator)
    result=run(env,['title_zh']);assert not calls;assert 'title_zh' in result['changed'];assert assess(env)['fields']['title_zh']['value']=='公开资料测试作品'

def test_japanese_in_chinese_title_invalid():
    assert not valid_field('title_zh','まだ日本語のタイトルです')

def test_english_is_translation_input_only(env,monkeypatch):
    raw='A documentary about a journey across the islands'
    set_values(env,title='DEMO-001',title_zh='',title_ja='',summary_original='',summary_language='',description='')
    initial=assess(env)
    set_values(env,title=raw,title_zh='',title_ja='',summary_original=raw,summary_language='en')
    english=assess(env)
    assert english['score']==initial['score']
    assert {'title_en','summary_en'}.isdisjoint(english['fields'])
    localizer=env[1].multi_source.bilingual
    monkeypatch.setattr(localizer,'configured',lambda:True)
    monkeypatch.setattr(localizer,'translate_batch',lambda units:[(units[0],'岛屿之旅纪录片','')])
    translator=Mock(return_value='島々を巡る旅のドキュメンタリー')
    monkeypatch.setattr('app.local_translation.translate_local',translator)
    result=env[0].post('/api/studio/works/DEMO-001/translate-title')
    assert result.status_code==200
    assert result.json()=={'title_zh':'岛屿之旅纪录片','title_ja':'島々を巡る旅のドキュメンタリー'}
    assert translator.call_args.args[:2]==(raw,'ja')
    assert env[0].post('/api/studio/works/DEMO-001/translate-title').json()==result.json()
    translator.assert_called_once()
