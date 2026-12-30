import json
from app.models import Work
from app.metasources.base import ActorCredit
from test_work_management import manager,finish
from test_private_sources import private_file


def test_existing_work_remains_searchable_and_cannot_be_imported_twice(manager):
    c,app,_,_=manager;a=app.state.db.ensure_actor('测试演员甲');url=f"/api/studio/actors/{a['id']}"
    app.state.db.upsert(a['id'],Work('DEMO-001','已有作品','','https://example.org/1',detail_complete=True),None)
    scan=finish(c,c.post(url+'/catalog-scan',json={}).json())
    assert scan['missing_count']==1 and scan['already_added_count']==1 and scan['total_count']==2
    preview=c.get(url+'/catalog-previews/'+scan['preview_id'],params={'q':'demo001','include_all':True}).json()
    assert preview['total']==1 and not preview['codes']
    row=preview['items'][0];assert row['already_added'] and row['code']=='DEMO-001' and row['detail_url']=='/works/DEMO-001'
    imported=finish(c,c.post(url+'/catalog-import',json={'preview_id':scan['preview_id'],'codes':['DEMO-001'],'confirmed':True}).json())
    assert imported['new_count']==0 and imported['linked']==0 and imported['items'][0]['state']=='already_added'
    with app.state.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM actor_works').fetchone()[0]==1


def test_local_work_not_listed_on_sources_is_still_explained(manager):
    c,app,_,_=manager;a=app.state.db.ensure_actor('测试演员甲');url=f"/api/studio/actors/{a['id']}"
    app.state.db.upsert(a['id'],Work('LOCALDEMO-999','历史作品','','https://example.org/old',detail_complete=True),None)
    scan=finish(c,c.post(url+'/catalog-scan',json={}).json())
    data=c.get(url+'/catalog-previews/'+scan['preview_id'],params={'q':'LOCALDEMO999'}).json()
    assert data['items'][0]['already_added'] and data['items'][0]['sources']==['本地资料库']
    assert data['missing_count']==2 and data['already_added_count']==1


def test_repeated_content_id_does_not_hide_later_catalog_pages(manager,monkeypatch):
    c,app,_,keys=manager;a=app.state.db.ensure_actor('测试演员甲');calls=[]
    config=app.state.multi_source.catalog_configuration();config['priority']=[keys[0]];config['sources']={keys[0]:config['sources'][keys[0]]}
    monkeypatch.setattr(app.state.multi_source,'catalog_configuration',lambda:config)
    class Adapter:
        capabilities={'actor_works'}
        def actor_catalog(self,identity,names,page):
            calls.append(page)
            return {'items':[{'code':f'DEMO-{page:03d}','content_id':'shared-content','title':'目录作品'}],'has_more':page<3}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:Adapter())
    monkeypatch.setattr(app.state.actor_work_tools,'resolve',lambda *args:(Adapter(),ActorCredit('测试演员甲',source=keys[0],external_id='person')))
    scan=finish(c,c.post(f"/api/studio/actors/{a['id']}/catalog-scan",json={}).json())
    assert calls==[1,2,3] and scan['missing_count']==3


def test_source_changes_and_old_missing_only_cache_require_rescan(manager):
    c,app,_,keys=manager;a=app.state.db.ensure_actor('测试演员甲');url=f"/api/studio/actors/{a['id']}"
    scan=finish(c,c.post(url+'/catalog-scan',json={}).json());endpoint=url+'/catalog-previews/'+scan['preview_id']
    with app.state.db.connect() as con:
        row=con.execute('SELECT payload FROM review_previews WHERE id=?',(scan['preview_id'],)).fetchone();payload=json.loads(row[0]);payload.pop('catalog_version');con.execute('UPDATE review_previews SET payload=? WHERE id=?',(json.dumps(payload),scan['preview_id']))
    assert c.get(endpoint).status_code==410
    scan=finish(c,c.post(url+'/catalog-scan',json={}).json())
    config=json.loads(app.state.multi_source.path.read_text('utf-8'));config['interval']=float(config.get('interval',1.2))+1;app.state.multi_source.path.write_text(json.dumps(config),'utf-8')
    assert c.get(url+'/catalog-previews/'+scan['preview_id']).status_code==410


def test_private_female_identity_preferred_without_merging_other_people(manager,private_file):
    import sqlite3
    c,app,_,_=manager
    with sqlite3.connect(private_file) as con:con.execute("UPDATE derived_actor SET name_kanji='演员甲',name_kana='かな' WHERE id=1")
    before=private_file.read_bytes();c.put('/api/studio/private-source',json={'database_path':str(private_file),'enabled':True})
    actor=app.state.db.ensure_actor('演员甲');options=app.state.multi_source.catalog_configuration()['sources']['r18local']
    _,credit=app.state.actor_work_tools.resolve(app.state.actor_work_tools.actor(actor['id']),'r18local',options)
    assert credit.external_id=='actress:1' and private_file.read_bytes()==before


def test_prefix_counts_only_unadded_works_and_hides_fully_added_prefix(manager):
    import time
    c,app,_,_=manager;a=app.state.db.ensure_actor('测试演员甲');url=f"/api/studio/actors/{a['id']}"
    entries=[{'code':f'IPX-{i:03d}','title':'目录作品','genres':[],'sources':[],'origins':[]} for i in range(1,56)]
    entries.append({'code':'SNOS-001','title':'已收录前缀','genres':[],'sources':[],'origins':[]})
    for code in [*[f'IPX-{i:03d}' for i in range(1,11)],'SNOS-001']:
        app.state.db.upsert(a['id'],Work(code,'本地作品','','https://example.org/detail'),None)
    payload={'catalog_version':2,'source_signature':app.state.actor_workspace.source_signature(),'items':entries,'reports':[],'created_at':time.time()}
    with app.state.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',('prefix-test','actor_catalog',str(a['id']),json.dumps(payload),time.time(),time.time()+3600))
    data=c.get(url+'/catalog-previews/prefix-test',params={'include_all':True}).json()
    assert data['prefixes']==[{'name':'IPX-','count':45}]
    assert len([w for w in data['all_items'] if not w['already_added']])==45
