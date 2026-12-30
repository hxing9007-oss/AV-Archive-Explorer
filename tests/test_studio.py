import asyncio,json,sqlite3,time,zipfile,hashlib
from pathlib import Path
import httpx,pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.database import Database
from app.models import Work
from app.studio_catalog import SearchFilters
from app.studio_common import StudioError
from app.actor_center import parse_people
from app.metadata import MetadataError


def seed(path):
    db=Database(path);a=db.ensure_actor('公开测试演员');b=db.ensure_actor('另一测试演员')
    for i,(year,tags) in enumerate([(2024,['旅行','自然']),(2025,['旅行','城市']),(2026,['城市'])],1):
        db.upsert(a['id'],Work(f'DEMO-00{i}',f'测试作品 {i}','','https://example.org/movie/'+str(i),release_date=f'{year}-01-01',genres=tags,detail_complete=True),None)
    db.upsert(b['id'],Work('DEMO-002','测试作品 2','','https://example.org/movie/2',release_date='2025-01-01',genres=['旅行','城市'],detail_complete=True),None)
    with db.connect() as con:con.execute("UPDATE works SET description='旅行自然风光与公开职业资料' WHERE code='DEMO-001'")
    return db,a,b


def ollama(request):
    path=request.url.path;data=json.loads(request.content) if request.content else {}
    if path=='/api/tags':return httpx.Response(200,json={'models':[{'name':'qwen2.5:3b','size':2_000_000,'capabilities':['completion']},{'name':'bge-m3:latest','size':2_000_000,'capabilities':['embedding']},{'name':'bad:cloud','size':2_000_000,'remote_host':'cloud'}]})
    if path=='/api/show':return httpx.Response(200,json={'capabilities':['embedding'] if 'bge' in data['model'] else ['completion']})
    if path=='/api/version':return httpx.Response(200,json={'version':'fixture'})
    if path=='/api/chat':return httpx.Response(200,json={'message':{'content':json.dumps({'favorite':True,'year_min':2025})}})
    if path=='/api/embed':return httpx.Response(200,json={'embeddings':[[1,1 if '自然' in t else 0,0,0,0,0,0,0] for t in data['input']]})
    raise AssertionError(path)


class PublicFixture:
    interval=.8
    def __init__(self):self.calls=[];self.blocked=False;self.failure=None
    def allowed(self,url,cancel=None):
        if self.blocked:raise MetadataError('robots 禁止访问',403)
    def fetch(self,url,limit=2_000_000,cancel=None):
        self.calls.append(url)
        if self.failure:raise MetadataError(*self.failure)
        if '/catalog/' in url:
            data={'items':[{'title':'无编号条目'}, {'code':'DEMO-001','title':'在线已有资料','url':'https://example.org/movie/1'},{'code':'DEMO-004','title':'在线新作品','url':'https://example.org/movie/4'}],'has_next':False}
        else:data={'name':'公开测试演员','id':'actor-public-1','alternateName':['测试别名'],'description':'公开职业简介','jobTitle':'演员','publicActivities':'公开演出','url':'https://example.org/person/1','birthDate':'不应导入','email':'不应导入'}
        return json.dumps(data,ensure_ascii=False).encode(),{'content-type':'application/json'},url


@pytest.fixture
def studio(tmp_path):
    db,a,b=seed(tmp_path/'library.sqlite3');fetcher=PublicFixture();app=create_app(db.path,metadata_fetcher=fetcher,ollama_transport=httpx.MockTransport(ollama))
    with TestClient(app) as c:yield c,app,db,a,b,fetcher


def finished(c,task,engine='managed'):
    assert 'id' in task,task
    for _ in range(300):
        d=c.get('/api/studio/tasks/'+task['id']+'?engine='+engine).json()
        if d['state'] not in ('running','queued','paused','cancelling'):return d
        time.sleep(.01)
    raise AssertionError('任务未结束')


def source(c,permitted=True):
    r=c.post('/api/studio/actor-sources',json={'name':'允许公开资料 fixture','base_url':'https://example.org','kind':'json','search_template':'https://example.org/search?q={query}','catalog_template':'https://example.org/catalog/{actor_id}?page={page}','permitted':permitted})
    assert r.status_code==201,r.text
    return r.json()['id']


def profile(c,sid,actor_id=None):
    t=finished(c,c.post('/api/studio/actor-preview',json={'source_id':sid,'url':'https://example.org/person/1','actor_id':actor_id}).json())
    assert t['state']=='completed',t
    return t['result']['preview_id']


def test_schema9_backup_and_legacy_rows_unchanged(tmp_path):
    path=tmp_path/'library.sqlite3';db,a,b=seed(path)
    with db.connect() as con:
        before={name:[tuple(r) for r in con.execute('SELECT * FROM '+name+' ORDER BY 1,2')] for name in ('works','actors','actor_works','work_sources','source_terms')}
        con.execute('PRAGMA user_version=8')
    migrated=Database(path)
    backup=path.with_name('library.v8-backup.sqlite3');assert backup.is_file()
    with migrated.connect() as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==9
        for name,rows in before.items():assert [tuple(r) for r in con.execute('SELECT * FROM '+name+' ORDER BY 1,2')]==rows
        assert not con.execute('PRAGMA foreign_key_check').fetchall()
    with sqlite3.connect(backup) as con:assert con.execute('PRAGMA user_version').fetchone()[0]==8


def test_advanced_filters_saved_queries_and_local_file(studio,tmp_path):
    c,app,db,a,b,_=studio
    c.patch('/api/studio/works/DEMO-002/preference',json={'rating':8.5,'favorite':True,'watch_state':'want','notes':'测试私人备注'})
    q={'actor_ids':[a['id'],b['id']],'actor_mode':'all','include_tags':['旅行','城市'],'exclude_tags':['自然'],'year_min':2025,'favorite':True,'rating_min':8,'watch_state':'want'}
    r=c.post('/api/studio/search',json={'filters':q}).json();assert [w['code'] for w in r['items']]==['DEMO-002']
    assert c.post('/api/studio/search',json={'filters':{**q,'exclude_tags':['城市']}}).json()['total']==0
    assert c.post('/api/studio/search',json={'filters':{'q':"' OR 1=1 --"}}).json()['total']==0
    s=c.post('/api/studio/searches',json={'name':'我的组合','filters':q}).json();assert c.get('/api/studio/searches').json()[0]['filters']['rating_min']==8
    assert c.delete('/api/studio/searches/'+str(s['id'])).status_code==428
    assert c.delete('/api/studio/searches/'+str(s['id'])+'?confirmed=true').status_code==200
    video=tmp_path/'DEMO-002.mp4';video.write_bytes(b'fake-media-fixture')
    app.state.library.register_local(str(video),'DEMO-002')
    assert c.post('/api/studio/search',json={'filters':{'has_local':True}}).json()['total']==1
    video.unlink();assert c.post('/api/studio/search',json={'filters':{'has_local':True}}).json()['total']==0


def test_feedback_preference_history_and_bidirectional_links(studio):
    c,app,db,a,b,_=studio
    for action in ('interested','want','favorite','watched','not_interested'):
        assert c.post('/api/studio/works/DEMO-001/feedback',json={'action':action}).status_code==200
    p=c.get('/api/studio/works/DEMO-001/preference').json();assert p['favorite'] and p['watch_state']=='watched' and p['interested']==-1 and p['watched_at']
    c.patch('/api/studio/works/DEMO-001/preference',json={'rating':9,'notes':'保留备注'})
    assert c.delete('/api/studio/works/DEMO-001/history').status_code==428
    p=c.delete('/api/studio/works/DEMO-001/history?confirmed=true').json();assert p['watch_state']=='unwatched' and p['rating']==9 and p['notes']=='保留备注'
    assert c.post('/api/studio/works/DEMO-001/actors',json={'actor_id':b['id']}).status_code==428
    for _ in range(2):assert c.post('/api/studio/works/DEMO-001/actors',json={'actor_id':b['id'],'confirmed':True}).status_code==200
    rows=c.get('/api/studio/actors/'+str(b['id'])+'/works').json()['items'];assert {r['code'] for r in rows}=={'DEMO-001','DEMO-002'}
    assert len(c.get('/api/library/works/DEMO-001').json()['actors'])==2
    assert c.post('/api/studio/works/DEMO-001/actors',json={'actor_id':b['id'],'remove':True,'confirmed':True}).status_code==200


def test_actor_recycle_bin_pagination_restore_and_relationships(studio):
    c,app,db,a,b,_=studio
    with db.connect() as con:
        before=[tuple(row) for row in con.execute('SELECT * FROM actor_works ORDER BY actor_id,code')]
    # Active actors must not consume pages in the recycle bin.
    for i in range(26):db.ensure_actor(f'AAA active actor {i:02}')
    db.delete_actor(a['id']);db.delete_actor(b['id'])
    first=c.get('/api/studio/actors?deleted_only=true&page_size=1').json()
    second=c.get('/api/studio/actors?deleted_only=true&page_size=1&page=2').json()
    assert first['total']==second['total']==2
    assert {first['items'][0]['id'],second['items'][0]['id']}=={a['id'],b['id']}
    assert all(row['deleted_at'] for row in first['items']+second['items'])
    assert c.get('/api/studio/actors?include_deleted=true').json()['total']==28
    assert c.get('/api/studio/actors').json()['total']==26
    assert c.get('/api/studio/actors',params={'deleted_only':True,'q':a['name']}).json()['total']==1
    assert c.post(f"/api/studio/actors/{a['id']}/restore",json={}).status_code==428
    for _ in range(2):
        restored=c.post(f"/api/studio/actors/{a['id']}/restore",json={'confirmed':True})
        assert restored.status_code==200 and restored.json()['deleted_at'] is None
    assert c.get('/api/studio/actors?deleted_only=true').json()['total']==1
    assert c.get('/api/studio/actors').json()['total']==27
    assert c.get(f"/api/studio/actors/{a['id']}/works").json()['total']==3
    with db.connect() as con:
        assert before==[tuple(row) for row in con.execute('SELECT * FROM actor_works ORDER BY actor_id,code')]


def test_actor_purge_requires_recycle_bin_and_confirmation_and_preserves_works(studio):
    c,app,db,a,b,_=studio;endpoint=f"/api/studio/actors/{a['id']}/purge"
    assert c.post(endpoint,json={}).status_code==428
    assert c.post(endpoint,json={'confirmed':True}).status_code==409
    sid=source(c);stamp='2026-01-01T00:00:00';key='a'*64;group=db.save_group('保留分组')
    image=db.path.parent/'images'/(key+'.img');image.parent.mkdir(exist_ok=True);image.write_bytes(b'avatar-fixture')
    c.patch('/api/studio/works/DEMO-002/preference',json={'rating':8,'favorite':True,'notes':'保留作品备注'})
    with db.connect() as con:
        con.execute('UPDATE actor_profiles SET avatar_key=?,favorite=1,followed=1,notes=? WHERE actor_id=?',(key,'删除演员备注',a['id']))
        con.execute('INSERT INTO actor_identities VALUES(?,?,?,?,?,?)',(a['id'],sid,'external-id','https://example.org/person/1','{}',stamp))
        con.execute('INSERT INTO metadata_actor_identities VALUES(?,?,?,?,?)',('fixture','external-id',a['id'],'https://example.org/person/1',stamp))
        con.execute('INSERT INTO actor_online_works VALUES(?,?,?,?,?,?)',(a['id'],sid,'DEMO-001','{}',stamp,stamp))
        con.execute('INSERT INTO actor_catalog_pages VALUES(?,?,?,?,?,?)',(a['id'],sid,1,'{}',time.time(),time.time()+60))
        con.execute('INSERT INTO actor_notifications VALUES(?,?,?,?,?,?)',('notice',a['id'],'update','{}',stamp,None))
        con.execute('INSERT INTO actor_group_members VALUES(?,?)',(a['id'],group['id']))
        before={name:[tuple(r) for r in con.execute('SELECT * FROM '+name+' ORDER BY 1,2')] for name in ('works','work_sources','work_terms','work_preferences')}
    app.state.actor_avatars.save_status(a['id'],state='complete')
    db.delete_actor(a['id']);r=c.post(endpoint,json={'confirmed':True})
    assert r.status_code==200,r.text
    result=r.json();assert result['deleted'] and not result['recoverable'] and result['removed_links']==3
    assert not image.exists()
    assert c.get(f"/api/studio/actors/{a['id']}").status_code==404
    assert c.post(f"/api/studio/actors/{a['id']}/restore",json={'confirmed':True}).status_code==404
    with db.connect() as con:
        for name,rows in before.items():assert rows==[tuple(r) for r in con.execute('SELECT * FROM '+name+' ORDER BY 1,2')]
        for name in ('actor_works','actor_sources','actor_aliases','actor_group_members','actor_profiles','actor_online_works','actor_identities','metadata_actor_identities','actor_notifications','actor_catalog_pages'):
            assert con.execute('SELECT COUNT(*) FROM '+name+' WHERE actor_id=?',(a['id'],)).fetchone()[0]==0
        assert not con.execute('PRAGMA foreign_key_check').fetchall()
        assert con.execute('SELECT COUNT(*) FROM actor_works WHERE actor_id=?',(b['id'],)).fetchone()[0]==1
        assert not con.execute('SELECT 1 FROM studio_settings WHERE key=?',('actor-avatar:'+str(a['id']),)).fetchone()
    assert result['safety_backup'] is None
    assert c.get('/api/studio/actors?deleted_only=true').json()['total']==0


def test_actor_purge_keeps_shared_avatar_and_never_reuses_deleted_ids(studio):
    c,app,db,a,b,_=studio;key='b'*64
    image=db.path.parent/'images'/(key+'.img');image.parent.mkdir(exist_ok=True);image.write_bytes(b'shared-avatar')
    with db.connect() as con:con.execute('UPDATE actor_profiles SET avatar_key=?',(key,))
    db.delete_actor(b['id'])
    assert c.post(f"/api/studio/actors/{b['id']}/purge",json={'confirmed':True}).status_code==200
    assert image.read_bytes()==b'shared-avatar'
    fresh=db.ensure_actor('新演员');assert fresh['id']>b['id']
    db.delete_actor(fresh['id'])
    assert c.post(f"/api/studio/actors/{fresh['id']}/purge",json={'confirmed':True}).status_code==200
    created=c.post('/api/studio/actors',json={'name':'手动新增演员','confirmed':True}).json()
    assert created['id']>fresh['id']


def test_actor_purge_blocks_ongoing_multi_actor_tasks(studio):
    from types import SimpleNamespace
    c,app,db,a,b,_=studio;db.delete_actor(a['id'])
    app.state.task_hub.contexts['purge-guard']=SimpleNamespace(data={'id':'purge-guard','kind':'actor_avatars','args':{'actor_ids':[a['id'],b['id']]},'state':'running'})
    app.state.task_hub.tasks['purge-guard']=SimpleNamespace(done=lambda:False)
    try:
        r=c.post(f"/api/studio/actors/{a['id']}/purge",json={'confirmed':True})
        assert r.status_code==409 and db.get_actor(a['id'])
    finally:
        app.state.task_hub.contexts.pop('purge-guard')
        app.state.task_hub.tasks.pop('purge-guard')


def test_actor_identity_preview_confirmation_and_no_implicit_works(studio):
    c,app,db,a,b,f=studio;sid=source(c);pid=profile(c,sid,a['id'])
    assert not any('/catalog/' in url for url in f.calls)
    p=c.get('/api/studio/previews/'+pid).json()['payload'];assert p['candidates'][0]['match']=='name_or_alias_needs_confirmation'
    assert 'birthDate' not in p and 'email' not in p
    assert c.post('/api/studio/actor-previews/'+pid+'/apply',json={'confirmed':True,'cache_avatar':False}).status_code==409
    r=c.post('/api/studio/actor-previews/'+pid+'/apply',json={'actor_id':a['id'],'confirmed':True,'cache_avatar':False}).json();assert r['actor']['id']==a['id'] and not r['works_fetched']
    assert c.get('/api/studio/actors/'+str(a['id'])).json()['work_count']==3
    assert c.get('/api/studio/actors/'+str(a['id'])+'/online').json()['total']==0
    assert not any('/catalog/' in url for url in f.calls)
    pid2=profile(c,sid);assert c.post('/api/studio/actor-previews/'+pid2+'/apply',json={'actor_id':b['id'],'confirmed':True,'cache_avatar':False}).status_code==409
    result=c.patch('/api/studio/actors/'+str(a['id']),json={'favorite':True,'followed':True,'rating':9,'notes':'演员备注'}).json();assert result['favorite'] and result['followed'] and result['rating']==9


def test_online_catalog_explicit_cache_normalization_and_import(studio):
    c,app,db,a,b,f=studio;sid=source(c);pid=profile(c,sid)
    c.post('/api/studio/actor-previews/'+pid+'/apply',json={'actor_id':a['id'],'confirmed':True,'cache_avatar':False})
    url='/api/studio/actors/'+str(a['id'])+'/online';t=finished(c,c.post(url,json={'source_id':sid}).json());assert t['state']=='completed',t
    r=t['result'];assert [x['code'] for x in r['items']]==['DEMO-001','DEMO-004'];assert r['items'][0]['source_url'].endswith('/movie/1')
    assert c.post('/api/studio/search',json={'filters':{}}).json()['total']==3
    calls=len(f.calls);assert finished(c,c.post(url,json={'source_id':sid}).json())['result']['cached'];assert len(f.calls)==calls
    assert c.post(url+'/import',json={'source_id':sid,'codes':['DEMO-004']}).status_code==428
    assert c.post(url+'/import',json={'source_id':sid,'codes':['DEMO-001','DEMO-004'],'confirmed':True}).json()['added']==1
    assert c.get('/api/library/works/DEMO-001').json()['title']=='测试作品 1'
    assert c.post(url+'/import',json={'source_id':sid,'codes':['DEMO-004'],'confirmed':True}).json()['added']==0
    assert c.get(url).json()['items'][0].get('source_id')==sid


def test_unpermitted_robots_and_failed_sources_preserve_data(studio):
    c,app,db,a,b,f=studio;sid=source(c,False)
    assert c.post('/api/studio/actor-search',json={'source_id':sid,'query':'公开测试演员'}).status_code==428
    assert not f.calls
    sid=source(c);f.blocked=True;t=finished(c,c.post('/api/studio/actor-search',json={'source_id':sid,'query':'公开测试演员'}).json());assert t['state']=='failed' and 'robots' in t['message'];assert not f.calls
    assert c.post('/api/studio/search',json={'filters':{}}).json()['total']==3
    assert c.get('/api/studio/actors').json()['total']==2


def test_tags_preview_conflict_confirmation_and_future_crawl(studio):
    c,app,db,a,b,_=studio
    p=c.post('/api/studio/tags/preview',json={'operation':'merge','names':['旅行','自然'],'target':'旅行'}).json();assert p['names']==['自然']
    assert c.post('/api/studio/tags/previews/'+p['id']+'/apply',json={}).status_code==428
    assert c.post('/api/studio/tags/previews/'+p['id']+'/apply',json={'confirmed':True}).json()['backup']
    with db.connect() as con:assert con.execute("SELECT COUNT(*) FROM source_terms WHERE name='自然'").fetchone()[0]==1
    db.upsert(a['id'],Work('DEMO-001','重爬资料','','https://example.org/1',genres=['自然'],detail_complete=True),None)
    assert c.get('/api/library/works/DEMO-001').json()['genres']==['旅行']
    c.post('/api/studio/tags',json={'name':'私有分类','category':'个人','confirmed':True})
    p=c.post('/api/studio/tags/preview',json={'operation':'assign','names':['私有分类'],'codes':['demo-001']}).json();assert p['codes']==['DEMO-001']
    c.post('/api/studio/tags/previews/'+p['id']+'/apply',json={'confirmed':True})
    assert '私有分类' in c.get('/api/library/works/DEMO-001').json()['genres']
    p=c.post('/api/studio/tags/preview',json={'operation':'category','names':['旅行'],'category':'测试'}).json()
    with db.connect() as con:con.execute("UPDATE managed_tags SET category='并发更新' WHERE name='旅行'")
    assert c.post('/api/studio/tags/previews/'+p['id']+'/apply',json={'confirmed':True}).status_code==409


def test_removed_ai_is_unavailable_without_altering_collection(studio):
    c,app,db,a,b,_=studio
    assert not hasattr(app.state,'intelligence')
    for method,path in [('get','status'),('get','config'),('post','chat'),('post','index')]:
        assert getattr(c,method)('/api/studio/ai/'+path).status_code==410
    assert c.get('/api/studio/works/DEMO-001/similar').status_code==410
    assert c.post('/api/studio/search',json={'filters':{}}).json()['total']==3
    assert c.get('/api/studio/actors').json()['total']==2
    assert c.get('/center/ai',follow_redirects=False).headers['location']=='/center/home'


def test_health_is_readonly_backup_restore_and_stale_request_protection(studio):
    c,app,db,a,b,_=studio
    t=finished(c,c.post('/api/studio/health/scan').json());assert t['state']=='completed'
    report=c.get('/api/studio/health').json();assert report['counts']['missing_description']==2 and not report['links_checked_online']
    c.patch('/api/studio/works/DEMO-001/preference',json={'rating':8,'notes':'备份备注'})
    t=finished(c,c.post('/api/studio/backups',json={'include_images':False}).json());backup=t['result']['id']
    assert c.get('/api/studio/backups/'+backup+'/download').status_code==200
    application=app.state.application_backups
    project=db.path.parent/'test-app-restore';venv=project/'.venv/Scripts';venv.mkdir(parents=True);(venv/'pythonw.exe').touch()
    application.project=project;application.versions=project/'data/app_versions'
    c.patch('/api/studio/works/DEMO-001/preference',json={'rating':2})
    p=c.post('/api/studio/backups/'+backup+'/preview').json()
    assert 'app/main.py' in p['manifest']['files'] and 'static/studio.js' in p['manifest']['files']
    assert 'library.sqlite3' not in p['manifest']['files']
    assert c.post('/api/studio/backups/restore',json={'preview_id':p['preview_id'],'confirmed':True,'phrase':'wrong'}).status_code==428
    r=c.post('/api/studio/backups/restore',json={'preview_id':p['preview_id'],'confirmed':True,'phrase':'恢复应用界面'});assert r.status_code==200,r.text
    assert c.get('/api/studio/works/DEMO-001/preference').json()['rating']==2
    assert c.patch('/api/studio/works/DEMO-001/preference',json={'rating':3}).status_code==409
    selected=json.loads((application.versions/'selected.json').read_text())['version']
    assert (application.versions/selected/'static/studio.js').read_bytes()==(application.source/'static/studio.js').read_bytes()


def test_backup_rejects_path_traversal_and_corruption(studio):
    c,app,db,a,b,_=studio
    app_backups=app.state.application_backups
    bad=app_backups.root/('a'*32+'.zip')
    with zipfile.ZipFile(bad,'w') as z:z.writestr('../oops','bad');z.writestr('manifest.json','{}')
    assert c.post('/api/studio/backups/'+bad.name+'/preview').status_code==422
    b=app_backups.create();path=app_backups.path(b['id'])
    with zipfile.ZipFile(path,'a') as z:z.writestr('library.sqlite3',b'broken')
    assert c.post('/api/studio/backups/'+b['id']+'/preview').status_code==422


def test_task_pause_cancel_retry_and_access_guards(studio):
    c,app,db,a,b,_=studio
    async def slow(ctx,args):
        for i in range(30):await ctx.checkpoint();await asyncio.sleep(.02);ctx.progress(i+1,30,'测试本地任务')
        return {'finished':True}
    app.state.task_hub.register('health_scan',slow)
    t=c.post('/api/studio/health/scan').json();url='/api/studio/tasks/'+t['id']+'/control'
    assert c.post(url,json={'action':'pause'}).json()['state']=='paused'
    assert c.post('/api/studio/backups/restore',json={'confirmed':True,'phrase':'恢复当前资料','preview_id':'none'}).status_code==409
    assert c.post(url,json={'action':'resume'}).json()['state']=='running'
    assert c.post(url,json={'action':'cancel'}).status_code==200
    assert finished(c,t)['state']=='cancelled'
    retry=c.post(url,json={'action':'retry'}).json();assert retry['id']!=t['id'];assert finished(c,retry)['state']=='completed'
    assert c.get('/api/studio/actors',headers={'Origin':'https://attacker.example'}).status_code==403
    assert c.post('/api/studio/health/scan',headers={'Origin':'https://attacker.example'}).status_code==403


def test_new_pages_and_existing_detail_integrations(studio):
    c,app,db,a,b,_=studio
    for page in ('home','works','actors','ai','tags','favorites','tasks','settings','actors/'+str(a['id'])):
        r=c.get('/center/'+page);assert r.status_code==200 and '/static/studio.js?' in r.text
    assert 'studio-navigation' in c.get('/center/home').text
    assert '个人记录' in c.get('/static/video.js').text
    assert 'location.assign(candidate?.actor_id' in c.get('/static/workflow.js').text
    assert c.get('/api/studio/works/DOES-NOT-EXIST/preference').status_code==404


def test_failed_restore_rolls_back_and_retains_safety_backup(studio,monkeypatch):
    c,app,db,a,b,_=studio
    settings=db.path.parent/'settings.json';settings.write_text('{"old":true}',encoding='utf-8')
    backup=app.state.backups.create(False)
    c.patch('/api/studio/works/DEMO-001/preference',json={'rating':9,'notes':'恢复前记录'})
    settings.write_text('{"current":true}',encoding='utf-8');p=app.state.backups.preview(backup['id'])
    original=Path.replace;failed=[False]
    def reject_once(self,target):
        if self.name=='settings.json' and '.restore-' in str(self) and not failed[0]:failed[0]=True;raise OSError('模拟配置替换失败')
        return original(self,target)
    monkeypatch.setattr(Path,'replace',reject_once)
    with pytest.raises(StudioError,match='已回退'):app.state.backups.restore(p['preview_id'],True,'恢复当前资料')
    assert app.state.catalog.preference('DEMO-001')['rating']==9
    assert settings.read_text(encoding='utf-8')=='{"current":true}'
    assert any(i['manifest']['reason']=='before-restore' for i in app.state.backups.list())


def test_offline_rollback_preview_and_confirm(tmp_path,monkeypatch,capsys):
    import manage_db,sys
    path=tmp_path/'library.sqlite3';db,a,b=seed(path);backup=tmp_path/'old.sqlite3'
    with db.connect() as con:
        target=sqlite3.connect(backup);con.backup(target);target.close()
        con.execute("UPDATE works SET title='回滚前标题' WHERE code='DEMO-001'")
    argv=['manage_db.py','--database',str(path),'--rollback-from',str(backup)]
    monkeypatch.setattr(sys,'argv',argv);manage_db.main();assert '仅预览' in capsys.readouterr().out
    with db.connect() as con:assert con.execute("SELECT title FROM works WHERE code='DEMO-001'").fetchone()[0]=='回滚前标题'
    monkeypatch.setattr(sys,'argv',argv+['--confirm-rollback']);manage_db.main();assert json.loads(capsys.readouterr().out)['rolled_back']
    with db.connect() as con:assert con.execute("SELECT title FROM works WHERE code='DEMO-001'").fetchone()[0]=='测试作品 1'
    assert list(tmp_path.glob('library.before-rollback-*.sqlite3'))
