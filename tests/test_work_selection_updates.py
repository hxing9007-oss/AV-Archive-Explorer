import json,sqlite3
import pytest
from app.models import Work
from app.sources import normalize_code
from app.metasources.identity import query_code,same_code
from app.metasources.base import SourceRecord
from app.metasources.r18local import R18Local
from test_work_management import manager,finish,seed_delete
from test_private_sources import private_file


@pytest.mark.parametrize('raw,expected',[('tksnos001','SNOS-001'),('TKSSIS-001','SSIS-001'),('tkmidv_123','MIDV-123'),('TKIPZZ-012','IPZZ-012'),('K9CAWD-881','CAWD-881'),('k9ipx123','IPX-123'),('300MIUM-123','300MIUM-123'),('FC2-PPV-1234567','FC2-PPV-1234567'),('HUNTA-123','HUNTA-123'),('XYZSNOS-123','SNOS-123'),('UNKNOWN-123','UNKNOWN-123')])
def test_explicit_prefix_aliases_preserve_unproven_prefixes(raw,expected):
    assert normalize_code(raw)==expected and query_code(raw)==expected
    assert same_code(raw,expected)


def test_private_alias_lookup_and_canonical_import_preserve_raw_source(manager,private_file):
    c,app,_,_=manager
    with sqlite3.connect(private_file) as con:con.execute("UPDATE derived_video SET dvd_id='TKSNOS-001' WHERE dvd_id='DEMO-001'")
    before=private_file.read_bytes();record=R18Local({'database_path':str(private_file)}).lookup('SNOS-001')
    assert record.code=='SNOS-001' and record.original_code=='TKSNOS-001'
    c.put('/api/studio/private-source',json={'database_path':str(private_file),'enabled':True})
    preview=finish(c,c.post('/api/studio/work-lookup',json={'code':'TKSNOS-001'}).json());actor=app.state.db.ensure_actor('演员甲')
    added=c.post('/api/studio/works/add',json={'preview_id':preview['id'],'actor_id':actor['id'],'confirmed':True})
    assert added.status_code==201,added.text
    assert added.json()['code']=='SNOS-001'
    with app.state.db.connect() as con:
        assert [r[0] for r in con.execute('SELECT code FROM works')]==['SNOS-001']
        assert json.loads(con.execute("SELECT value_json FROM source_observations WHERE field='original_code'").fetchone()[0])=='TKSNOS-001'
    assert private_file.read_bytes()==before


def test_import_reuses_legacy_alias_primary_key_without_losing_relations(manager,private_file):
    c,app,_,_=manager;a=app.state.db.ensure_actor('演员甲');b=app.state.db.ensure_actor('其他演员')
    app.state.db.upsert(a['id'],Work('TKSNOS-001','历史作品','','https://example.org/history',genres=['旅行'],detail_complete=True),None)
    with sqlite3.connect(private_file) as con:con.execute("UPDATE derived_video SET dvd_id='TKSNOS-001' WHERE dvd_id='DEMO-001'")
    c.put('/api/studio/private-source',json={'database_path':str(private_file),'enabled':True})
    preview=finish(c,c.post('/api/studio/work-lookup',json={'code':'SNOS-001','query_mode':'quick'}).json())
    result=c.post('/api/studio/works/add',json={'preview_id':preview['id'],'actor_id':b['id'],'confirmed':True})
    assert result.status_code==201,result.text
    assert not result.json()['work_created'] and result.json()['code']=='TKSNOS-001'
    with app.state.db.connect() as con:
        assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==1
        assert con.execute('SELECT COUNT(*) FROM actor_works').fetchone()[0]==2
        assert con.execute('SELECT catalog_code FROM works').fetchone()[0]=='SNOS-001'
        assert not con.execute('PRAGMA foreign_key_check').fetchall()


def test_delete_options_scoped_prefix_union_and_single_code_confirmation(manager):
    c,app,_,_=manager;a,b=seed_delete(app)
    app.state.db.upsert(b['id'],Work('OTHER-009','其他作品','','https://example.org/other'),None)
    options=c.get('/api/studio/works/delete-options',params={'actor_id':a['id']}).json()
    assert options['prefixes']==[{'name':'ABC-','count':2},{'name':'DEF-','count':1}]
    preview=c.post('/api/studio/works/delete-preview',json={'kind':'prefix','prefixes':['ABC-','DEF-'],'actor_id':a['id']}).json()
    assert preview['count']==3
    single=c.post('/api/studio/works/delete-preview',json={'kind':'codes','codes':['ABC-001'],'actor_id':a['id']}).json()
    assert single['count']==1 and single['actor_count']==2
    url='/api/studio/works/delete-preview/'+single['id']+'/apply'
    assert c.post(url,json={}).status_code==428
    assert c.post(url,json={'confirmed':True}).json()['deleted']==1
    with app.state.db.connect() as con:assert {r[0] for r in con.execute('SELECT code FROM works')}=={'ABC-002','DEF-003','OTHER-009'}
    assert c.post('/api/studio/works/delete-preview',json={'kind':'codes','codes':[]}).status_code==422


def test_catalog_accepts_multiple_prefixes_and_number_lines(manager):
    c,app,_,_=manager;a=app.state.db.ensure_actor('测试演员甲');base=f"/api/studio/actors/{a['id']}"
    scan=finish(c,c.post(base+'/catalog-scan',json={}).json())
    with app.state.db.connect() as con:
        data=json.loads(con.execute('SELECT payload FROM review_previews WHERE id=?',(scan['preview_id'],)).fetchone()[0]);extra={**data['items'][0],'code':'OTHER-003','title':'第三作品'};data['items'].append(extra)
        con.execute('UPDATE review_previews SET payload=? WHERE id=?',(json.dumps(data),scan['preview_id']))
    url=base+'/catalog-previews/'+scan['preview_id']
    assert c.get(url,params={'prefixes':['DEMO-','OTHER-']}).json()['total']==3
    assert c.get(url,params={'prefixes':['OTHER-']}).json()['codes']==['OTHER-003']
    assert set(c.get(url,params={'q':'demo_002\nOTHER-003','prefixes':['DEMO-','OTHER-']}).json()['codes'])=={'DEMO-002','OTHER-003'}
