import json,time
from uuid import uuid4
from app.database import now
from test_work_management import manager


def test_prefix_counts_follow_actor_collection_status_and_ignore_duplicate_aliases(manager):
    client,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲');other=app.state.db.ensure_actor('其他演员')
    with app.state.db.connect() as con:
        for i in range(1,12):
            code=f'IPX-{i:03}'
            con.execute('INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at) VALUES(?,?,?,?,?)',(code,'作品'+str(i),'https://example.org/'+code,now(),now()))
            con.execute('INSERT INTO actor_works VALUES(?,?)',(actor['id'] if i<=10 else other['id'],code))
    entries=[{'code':f'IPX-{i:03}','title':'目录作品','sources':['测试来源'],'origins':[],'genres':['旅行']} for i in range(1,56)]
    entries.append({**entries[0],'code':'4IPX-001'})
    identity=uuid4().hex;payload={'catalog_version':2,'source_signature':app.state.actor_workspace.source_signature(),'actor_id':actor['id'],'items':entries,'reports':[],'created_at':now()}
    with app.state.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'actor_catalog',str(actor['id']),json.dumps(payload),time.time(),time.time()+3600))
    response=client.get(f"/api/studio/actors/{actor['id']}/catalog-previews/{identity}",params={'include_all':True})
    assert response.status_code==200,response.text
    data=response.json()
    assert data['prefixes_by_status']=={'missing':[{'name':'IPX-','count':45}],'added':[{'name':'IPX-','count':10}],'all':[{'name':'IPX-','count':55}]}
    assert data['prefixes']==data['prefixes_by_status']['missing']
    assert data['missing_count']==45 and data['already_added_count']==10 and len(data['all_items'])==55
    assert next(w for w in data['all_items'] if w['code']=='IPX-011')['already_added'] is False
