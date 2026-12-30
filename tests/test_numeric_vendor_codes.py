import sqlite3
import pytest
from app.code_aliases import canonical,canonical_prefix,variants
from app.metasources.identity import query_code,same_code
from app.actor_workspace import normalized_entries
from app.metasources.r18local import R18Local
from test_private_sources import private_file
from test_work_management import manager,finish


@pytest.mark.parametrize('raw,expected',[
 ('4IDB765','IDB-765'),('4ATK-294','ATK-294'),('5ATK279','ATK-279'),
 ('4ATI318','ATI-318'),('4SHK821','SHK-821'),('4JUMS020','JUMS-020'),
 ('4RB917','RB-917'),('4SSP147','SSP-147'),('4ONS939','ONS-939'),
 ('4KWB216','KWB-216'),('2GAOR086','GAOR-086'),('5KAW680','KAW-680'),
 ('118ABF-353','ABF-353'),('４ＲＢ＿９１７','RB-917'),
 ('300MIUM-123','300MIUM-123'),('259LUXU-123','259LUXU-123'),
 ('200GANA-123','200GANA-123'),('300MAAN-123','300MAAN-123'),
 ('230OREMO-123','230OREMO-123'),('261ARA-123','261ARA-123'),
 ('123UNKNOWN-123','123UNKNOWN-123'),('47SGN-123','47SGN-123'),
 ('FC2-PPV-1234567','FC2-PPV-1234567'),('110123-001','110123-001')])
def test_vendor_decoration_and_real_numbered_series(raw,expected):
    assert query_code(raw)==expected
    assert canonical(expected)==expected
    assert same_code(raw,expected)


def test_prefix_facets_and_records_deduplicate_without_losing_lookup_origins():
    def entry(code,title):return {'code':code,'title':title,'sources':['r18local'],'origins':[{'source':'r18local','row':{'dvd_id':code}}],'genres':['分类']}
    rows=normalized_entries([entry('4RB917','原始租赁记录'),entry('RB-917','规范作品'),entry('4RB-918','另一作品')])
    assert [r['code'] for r in rows]==['RB-917','RB-918']
    assert rows[0]['title']=='规范作品' and len(rows[0]['origins'])==2
    assert canonical_prefix('4RB')=='RB'
    assert '5ATK-279' in variants('ATK-279') and '2GAOR-086' in variants('GAOR-086')


def test_private_lookup_with_numeric_vendor_keeps_original_and_readonly_source(private_file):
    with sqlite3.connect(private_file) as con:con.execute("UPDATE derived_video SET dvd_id='5ATK279' WHERE dvd_id='DEMO-001'")
    before=private_file.read_bytes()
    source=R18Local({'database_path':str(private_file)})
    record=source.lookup('ATK-279')
    assert record.code=='ATK-279' and record.original_code=='5ATK279'
    assert record.source_url.endswith('demo00001')
    assert private_file.read_bytes()==before


def test_actual_add_flow_stores_clean_code_and_retains_raw_source_identifier(manager,private_file):
    c,app,_,_=manager
    with sqlite3.connect(private_file) as con:con.execute("UPDATE derived_video SET dvd_id='4RB917' WHERE dvd_id='DEMO-001'")
    before=private_file.read_bytes()
    c.put('/api/studio/private-source',json={'database_path':str(private_file),'enabled':True})
    result=finish(c,c.post('/api/studio/work-lookup',json={'code':'4RB917','query_mode':'quick'}).json())
    assert result['code']=='RB-917'
    actor=app.state.db.ensure_actor('演员甲')
    response=c.post('/api/studio/works/add',json={'preview_id':result['id'],'actor_id':actor['id'],'confirmed':True})
    assert response.status_code==201,response.text
    assert response.json()['code']=='RB-917'
    with app.state.db.connect() as con:
        assert [r[0] for r in con.execute('SELECT code FROM works')]==['RB-917']
        assert con.execute("SELECT value_json FROM source_observations WHERE code='RB-917' AND field='original_code'").fetchone()[0]=='"4RB917"'
    assert private_file.read_bytes()==before
