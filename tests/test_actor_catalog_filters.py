import json
from test_work_management import manager,finish


def scan(c,app):
    actor=app.state.db.ensure_actor('测试演员甲');base=f"/api/studio/actors/{actor['id']}"
    result=finish(c,c.post(base+'/catalog-scan',json={}).json())
    return actor,base,base+'/catalog-previews/'+result['preview_id'],result


def test_catalog_filters_number_prefix_tags_and_pagination(manager):
    c,app,_,_=manager;actor,base,url,result=scan(c,app)
    all_items=c.get(url).json();assert all_items['total']==2
    assert {t['name'] for t in all_items['tags']}=={'原始标签','补充标签'}
    assert all_items['prefixes']==[{'name':'DEMO-','count':2}]
    assert c.get(url,params={'q':'demo_002'}).json()['codes']==['DEMO-002']
    assert c.get(url,params={'q':'DEMO-001，demo002'}).json()['total']==2
    assert c.get(url,params={'prefix':'demo_','page_size':1}).json()['total']==2
    assert c.get(url,params={'prefix':'OTHER-'}).json()['total']==0
    assert c.get(url,params={'tags':['原始标签','补充标签']}).json()['codes']==['DEMO-001']
    assert c.get(url,params={'tags':'原始标签','q':'DEMO002'}).json()['total']==0
    assert c.get(url,params={'prefix':'%'}).status_code==422
    snapshot=c.get(url,params={'include_all':True}).json()
    assert len(snapshot['all_items'])==2 and all('origins' not in item for item in snapshot['all_items'])
    assert snapshot['normalization_aliases']['TKSNOS']=='SNOS'
    with app.state.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==0
    chosen=c.get(url,params={'q':'DEMO002'}).json()['codes']
    imported=finish(c,c.post(base+'/catalog-import',json={'preview_id':result['preview_id'],'codes':chosen,'confirmed':True}).json())
    assert imported['new_count']==1
    assert c.get(base+'/works').json()['items'][0]['code']=='DEMO-002'


def test_legacy_catalog_without_tags_stays_visible_and_can_filter_unknown(manager):
    c,app,_,_=manager;actor,base,url,result=scan(c,app)
    with app.state.db.connect() as con:
        data=json.loads(con.execute('SELECT payload FROM review_previews WHERE id=?',(result['preview_id'],)).fetchone()[0])
        for item in data['items']:
            item.pop('genres',None)
            for origin in item['origins']:origin['row'].pop('genres',None)
        con.execute('UPDATE review_previews SET payload=? WHERE id=?',(json.dumps(data),result['preview_id']))
    result=c.get(url,params={'untagged':True}).json()
    assert result['untagged_count']==2 and result['total']==2 and not result['tags']
    assert c.get(url,params={'tags':'不存在标签'}).json()['total']==0
