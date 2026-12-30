import json
import sqlite3

from fastapi.testclient import TestClient

from app.database import Database
from app.actor_work_tools import ActorWorkTools
from app.main import create_app
from app.models import Work
from app.metasources.base import ActorCredit
from test_work_management import finish


def test_identity_is_reversible_in_library_search_and_cinema(tmp_path):
    app=create_app(tmp_path/'library.sqlite3')
    with TestClient(app,base_url='http://127.0.0.1') as client:
        db=app.state.db
        a,b,c,d,e=[db.ensure_actor(name)['id'] for name in ('海星','潮汐','星原','沙洲','远山')]
        for actor,code in [(a,'IPX-001'),(b,'IPX-002'),(a,'IPZ-008'),(b,'IPZ-008'),
                           (c,'IPZ-008'),(c,'ABP-001'),(d,'IPX-009'),(d,'IPZ-014'),(e,'MIDV-080')]:
            db.upsert(actor,Work(code,'测试作品','','',release_date='2025-01-18'),None)
        with db.connect() as con:
            con.execute("INSERT INTO metadata_actor_identities VALUES('r18local','actress:20',?,'','')",(b,))
            con.execute("INSERT INTO actor_profiles(actor_id,avatar_key,notes) VALUES(?,'portrait-key','原始备注')",(b,))
        root=f'/api/studio/actors/{a}'
        cinema='/api/studio/cinema'
        client.put(cinema+'/shelf',json={'actor_ids':[a,b]})
        body={'add':[b,c],'name':'海潮','portrait_id':b}
        assert client.put(root+'/fusion',json=body).status_code==428
        assert len(client.get(cinema+'/universe').json()['actors'])==5
        fused=client.put(root+'/fusion',json={**body,'confirmed':True})
        assert fused.status_code==200,fused.text
        members=fused.json()['members']
        assert [row['id'] for row in members]==[a,b,c]
        assert members[1]['source_ids']==[{'source':'r18local','external_id':'actress:20'}]
        assert client.get(root).json()['avatar_key']=='portrait-key'
        assert client.get(root).json()['display_name_zh']=='海潮'
        assert client.get(f'/api/studio/actors/{b}').json()['id']==a
        assert client.get('/api/studio/actors?q=星原').json()['items'][0]['id']==a
        assert client.get(cinema+'/search?q=潮汐').json()['actors'][0]['id']==a
        assert client.get(root+'/works').json()['total']==4
        assert [x['code'] for x in db.works(b,sort='code')['items']]==['ABP-001','IPX-001','IPX-002','IPZ-008']
        assert len(client.get(cinema+f'/actors/{a}/timeline').json()['items'])==4
        assert client.get(cinema+f'/universe/{a}/relations').json()=={'shared':[]}
        universe=client.get(cinema+'/universe').json()
        assert [row['id'] for row in universe['actors']]==[a,d,e]
        assert '潮汐' in universe['actors'][0]['aliases']
        assert [(row['a'],row['b'],row['shared']) for row in universe['edges']]==[(a,d,0)]
        client.put(cinema+'/shelf',json={'actor_ids':[a]})
        assert client.put(root+'/fusion',json={'remove':[b,c],'confirmed':True}).status_code==200
        assert [row['id'] for row in client.get(cinema+'/shelf').json()]==[a,b]
        assert client.get(f'/api/studio/actors/{b}').json()['notes']=='原始备注'
        assert client.get(f'/api/studio/actors/{b}/works').json()['total']==2
        relations=client.get(cinema+f'/universe/{a}/relations').json()['shared']
        assert [row['id'] for row in relations[0]['actors']]==[b,c]
        assert any(edge['shared']==1 for edge in client.get(cinema+'/universe').json()['edges'])


def test_fused_scan_preserves_member_of_new_credits(tmp_path,monkeypatch):
    app=create_app(tmp_path/'library.sqlite3')
    with TestClient(app,base_url='http://127.0.0.1') as client:
        db=app.state.db
        a,b=[db.ensure_actor(name)['id'] for name in ('镜湖','暮雪')]
        root=f'/api/studio/actors/{a}'
        assert client.put(root+'/fusion',json={'add':[b],'confirmed':True}).status_code==200
        workspace=app.state.actor_workspace
        source=app.state.multi_source
        options={'enabled':True,'name':'本地测试','base_url':'https://metadata.example.org'}
        monkeypatch.setattr(source,'catalog_configuration',lambda:{'sources':{'test':options},'priority':['test']})
        calls=[]
        class Adapter:
            def actor_catalog(self,identity,names,page):
                calls.append((identity,tuple(names),page))
                return {'items':[{'dvd_id':'DEMO-003','title':'合作测试'},
                                 {'dvd_id':f'DEMO-00{identity}','title':'原艺名测试'}]}
        adapter=Adapter()
        monkeypatch.setattr(source,'adapter',lambda *_:adapter)
        monkeypatch.setattr(source,'http',lambda _:None)
        monkeypatch.setattr(workspace.tools,'identity_targets',lambda actor,*_:[
            (adapter,ActorCredit(actor['name'],external_id=str(actor['id'])))])
        monkeypatch.setattr(workspace.catalog_tags,'enrich',lambda _: {})
        merged=finish(client,client.post(root+'/catalog-scan',json={}).json())
        assert merged['missing_count']==3
        assert {(identity,names[0]) for identity,names,_ in calls}=={(str(a),'镜湖'),(str(b),'暮雪')}
        cached=finish(client,client.post(root+'/catalog-scan',json={}).json())
        assert cached['cached'] and len(calls)==2
        with db.connect() as con:
            payload=json.loads(con.execute('SELECT payload FROM review_previews WHERE id=?',(merged['preview_id'],)).fetchone()[0])
        assert {row['code']:row['origin_members'] for row in payload['items']}['DEMO-003']==[a,b]
        db.upsert(a,Work('DEMO-003','合作测试','',''),None)
        monkeypatch.setattr(source,'save_work',lambda *_:None)
        workspace.commit_import({'code':'DEMO-003'},a,[a,b])
        client.put(root+'/fusion',json={'remove':[b],'confirmed':True})
        assert set(db.image_codes(b))=={'DEMO-003'}
        assert client.get(root+'/catalog-previews/'+merged['preview_id']).status_code==410


def test_existing_library_has_a_copy_before_identity_schema_is_installed(tmp_path):
    path=tmp_path/'library.sqlite3'
    db=Database(path)
    actor=db.ensure_actor('原始档案')
    with db.connect() as con:
        for view in ('identity_names','identity_works','actor_identity_map'):con.execute('DROP VIEW '+view)
        con.execute('DROP TABLE actor_fusion_display')
        con.execute('DROP TABLE actor_fusions')
    migrated=Database(path)
    with sqlite3.connect(tmp_path/'library.before-actor-fusion.sqlite3') as backup:
        assert backup.execute('SELECT id FROM actors').fetchone()==(actor['id'],)
        assert backup.execute("SELECT 1 FROM sqlite_master WHERE name='actor_fusions'").fetchone() is None
    with migrated.connect() as con:assert con.execute('SELECT actor_id FROM actor_identity_map').fetchone()[0]==actor['id']


def test_catalog_targets_keep_all_saved_ids_and_find_a_new_alias(tmp_path):
    from types import SimpleNamespace
    from app.metasources.schema import install
    db=Database(tmp_path/'library.sqlite3')
    install(db,lambda _:None)
    actor=db.ensure_actor('镜湖')
    other=db.ensure_actor('远山')
    with db.connect() as con:
        con.executemany("INSERT INTO metadata_actor_identities VALUES('r18local',?,?,'','')",
                        [('actress:20',actor['id']),('actress:21',actor['id']),('actress:28',other['id'])])
    class Adapter:
        capabilities={'actor'}
        def actor_search(self,name):
            records={'镜湖':['actress:20'],'浅川':['actress:23'],'远山':['actress:28'],
                     '同名':['actress:24','actress:25']}
            return {'actors':[ActorCredit(name,external_id=key) for key in records[name]]}
    adapter=Adapter()
    multi=SimpleNamespace(configuration=lambda:{},http=lambda _:None,adapter=lambda *_:adapter)
    tools=ActorWorkTools(db,None,multi,None,None,None)
    targets=tools.identity_targets({**actor,'aliases':['浅川','远山','同名']},'r18local',{})
    assert [credit.external_id for _,credit in targets]==['actress:20','actress:21','actress:23']


def test_universe_graph_bounds_common_prefixes_without_losing_real_credits(tmp_path):
    from app.cinema import universe_edges
    db=Database(tmp_path/'library.sqlite3')
    actors=list(range(1,603))
    with db.connect() as con:
        con.executemany('INSERT INTO actors(id,name,created_at) VALUES(?,?,?)',
                        [(actor,f'测试演员 {actor}','2025-01-01') for actor in actors])
        con.executemany("""INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at)
            VALUES(?,?,'','2025-01-01','2025-01-01')""",
            [(f'IPX-{actor:04}','测试作品') for actor in actors])
        con.executemany('INSERT INTO actor_works VALUES(?,?)',
                        [(actor,f'IPX-{actor:04}') for actor in actors]+[(602,'IPX-0001')])
        edges=universe_edges(con,set(actors))
    assert len(edges)<=len(actors)*4
    assert [edge for edge in edges if edge['shared']]==[{'a':1,'b':602,'shared':1,'similarity':1.0}]
