import sqlite3

from app.manufacturer_analysis import ManufacturerAnalysis
from app.models import Work
from app.studio_catalog import SearchFilters
from test_studio import studio


def test_search_matches_catalog_number_and_selection_across_pages(studio):
    client,app,db,actor,*_=studio
    for value in (229,2291,2292,230):
        db.upsert(actor['id'],Work(f'MIDV-{value}','标题','',''),None)
    data={'filters':{'q':'midv000229'},'page_size':1}
    result=client.post('/api/studio/search',json=data).json()
    assert result['total']==3 and len(result['items'])==1
    selection=client.post('/api/studio/search/selection',json=data['filters']).json()
    assert selection['codes']==['MIDV-229','MIDV-2291','MIDV-2292']
    catalog=app.state.catalog
    for card in catalog.search(SearchFilters(),size=20)['items']:
        assert catalog.card(card['code'])==card


def test_incremental_search_update_does_not_delete_other_documents(studio):
    _,app,db,actor,*_=studio
    db.upsert(actor['id'],Work('MIDV-229','索引样本','',''),None)
    catalog=app.state.catalog
    catalog.refresh_text()
    assert set(catalog.documents(['MIDV-229']))=={'MIDV-229'}
    with db.connect() as con:
        previous=dict(con.execute('SELECT code,content_hash FROM search_documents WHERE code<>?',('MIDV-229',)))
        con.execute("UPDATE works SET title='修改的索引样本' WHERE code='MIDV-229'")
    assert catalog.refresh_text(['MIDV-229'])==1
    with db.connect() as con:
        assert dict(con.execute('SELECT code,content_hash FROM search_documents WHERE code<>?',('MIDV-229',)))==previous
        assert '修改的索引样本' in con.execute("SELECT body FROM work_search WHERE code='MIDV-229'").fetchone()[0]


def test_catalog_search_is_available_before_background_index_repair(studio):
    client,app,db,actor,*_=studio
    for code in ('TEST-901','TEST-902'):
        db.upsert(actor['id'], Work(code,'首屏搜索样本','',''), None)

    with db.connect() as con:
        assert not con.execute("SELECT 1 FROM search_documents WHERE code LIKE 'TEST-%'").fetchone()
    result=client.post('/api/studio/search', json={'filters':{'q':'首屏搜索样本'}})
    assert result.status_code==200
    assert {item['code'] for item in result.json()['items']}=={'TEST-901','TEST-902'}

    catalog=app.state.catalog
    assert catalog.repair_text_batch('TEST-900', size=1)==('TEST-901',)
    assert catalog.repair_text_batch('TEST-901', size=1)==('TEST-902',)
    with db.connect() as con:
        indexed={row[0] for row in con.execute("SELECT code FROM search_documents WHERE code LIKE 'TEST-%'")}
    assert indexed=={'TEST-901','TEST-902'}


def test_manufacturer_counts_deduplicate_editions_and_actor_credits(studio,monkeypatch,tmp_path):
    _,app,db,*_=studio
    path=tmp_path/'r18.db'
    with sqlite3.connect(path) as con:
        con.executescript("""
        CREATE TABLE derived_maker(id,name_ja,name_en);
        CREATE TABLE derived_label(id,name_ja,name_en);
        CREATE TABLE derived_video(content_id,dvd_id,maker_id,label_id);
        CREATE TABLE derived_video_actress(content_id,actress_id);
        CREATE TABLE derived_video_actor(content_id,actor_id);
        INSERT INTO derived_maker VALUES(1,'制作所','Studio');
        INSERT INTO derived_label VALUES(2,'厂牌','Label');
        INSERT INTO derived_video VALUES('abc003','ABC-003',1,2),('abc003-print','abc-003',1,2),
         ('xyz004','XYZ-004',1,2),('no-maker','UNKNOWN-001',NULL,NULL);
        INSERT INTO derived_video_actress VALUES('abc003',3),('abc003-print',3),('xyz004',4);
        INSERT INTO derived_video_actor VALUES('abc003',9);
        """)
    original=path.read_bytes()
    service=ManufacturerAnalysis(db)
    monkeypatch.setattr(service,'source',lambda:path)
    assert service.refresh_analysis()=={'manufacturers':1,'unclassified_works':1}
    row,=service.report('label',1)['items']
    assert row['works']==2 and row['actors']==3
    assert dict(row['prefixes'])=={'ABC':1,'XYZ':1}
    assert path.read_bytes()==original


def test_quality_reports_only_requested_work_and_dimensions(studio):
    import time
    client,*_=studio
    task=client.post('/api/studio/quality/scan',json={'codes':['DEMO-001'],'fields':['cover']}).json()
    for _ in range(100):
        result=client.get('/api/studio/tasks/'+task['id']).json()
        if result['state']=='completed':break
        time.sleep(.03)
    assert result['state']=='completed'
    assert result['result']['count']==1
    assert result['result']['fields']==['cover']
    assert set(result['result']['missing'])<={'cover'}


def test_manufacturer_regions_apply_overrides_and_refresh_layout(studio):
    from app.manufacturer_regions import ManufacturerRegions

    client, _, db, first, second, _ = studio
    client.base_url='http://127.0.0.1'
    service = ManufacturerRegions(db)
    makers = {str(mid): {'id':mid, 'name':f'厂商 {mid}', 'name_en':f'Studio Test {mid}' if mid<5 else '', 'works':10,
                        'actors':2, 'tier':'large' if mid < 3 else 'small',
                        'prefixes':[[f'REG{chr(64+mid)}',10]], 'labels':[['厂牌 / Aurora',9]],
                        'label_ids':[[4 if mid < 5 else 5,9]]} for mid in range(1,6)}
    service.save(service.analysis,{'version':1,'items':makers})
    db.upsert(first['id'],Work('REGA-101','首部','','',studio='厂商 1'),None)
    db.upsert(second['id'],Work('REGB-102','次部','','',studio='厂商 2'),None)
    db.upsert(second['id'],Work('REGC-103','第三部','','',studio='厂商 3'),None)
    base='/api/studio/cinema'
    endpoint=base+'/layout-settings/regions'
    def rows():
        return {row['id']:row for row in client.get(endpoint).json()['items']}
    initial=rows()
    assert initial[1]['region']['id']!=initial[2]['region']['id']
    assert initial[3]['region']['id']==initial[4]['region']['id']!=initial[5]['region']['id']
    assert initial[1]['region']['name']=='Studio Test 1'
    assert initial[3]['region']['name']=='Aurora Collective'
    assert initial[5]['region']['name']=='Studio 5'
    shelf=client.put(base+'/shelf',json={'actor_ids':[first['id']]}).json()
    assert shelf[0]['featured']['studio_original']=='厂商 1'
    assert shelf[0]['featured']['studio_display']=='Studio Test 1'
    before=client.get(base+'/universe').json()
    assert client.post(endpoint,json={'action':'rename','ids':[1],'name':'北斗'}).is_success
    renamed=client.get(base+'/universe').json()
    assert renamed['layout_key']==before['layout_key']
    assert renamed['regions']['m1']['name']=='北斗'
    assert client.post(endpoint,json={'action':'merge','ids':[1,2],'name':'North Sky'}).is_success
    merged=client.get(base+'/universe').json()
    assert merged['layout_key']!=before['layout_key']
    assert rows()[1]['region']['name']=='North Sky'
    actors={row['id']:row for row in merged['actors']}
    assigned={key.split('/')[0] for key,_ in actors[second['id']]['layout_weights'] if '/' in key}
    assert len(assigned)==2
    assert client.post(endpoint,json={'action':'separate','ids':[3]}).is_success
    assert rows()[3]['region']['id']=='m3'
    assert client.post(endpoint,json={'action':'move','ids':[3],'target':1}).is_success
    assert rows()[3]['region']['id']==rows()[1]['region']['id']
    assert client.post(endpoint,json={'action':'automatic','ids':[3]}).is_success
    assert rows()[3]['region']['id']==rows()[4]['region']['id']
    assert client.post(endpoint,json={'action':'move','ids':[3],'target':9999}).status_code==409
    with db.connect() as con:
        con.execute("UPDATE works SET favorite=1 WHERE code='REGA-101'")
        con.execute("INSERT INTO work_preferences(code,rating,updated_at) VALUES('REGB-102',9.5,'')")
    assert client.get(base+'/shelf/preset?theme=frequent').json()['actors'][0]['id']==first['id']
    assert client.get(base+'/shelf/preset?theme=rated').json()['actors'][0]['id']==second['id']
    preset=client.get(base+'/shelf/preset?theme=region').json()
    assert {actor['id'] for actor in preset['actors']}=={first['id'],second['id']}


def test_affiliation_resolves_localized_studio_and_reports_full_counts(studio):
    from app.manufacturer_regions import MakerLookup, ManufacturerRegions

    client,_,db,actor,*_=studio
    client.base_url='http://127.0.0.1'
    service=ManufacturerRegions(db)
    makers={
        '4469':{'id':4469,'name':'kawaii','name_en':'kawaii','tier':'large','works':50,
                'prefixes':[['CAWB',25],['CAWD',25],['SHARED',25]],'labels':[]},
        '4470':{'id':4470,'name':'Other','name_en':'Other','tier':'large','works':30,
                'prefixes':[['SHARED',5]],'labels':[]},
    }
    lookup=MakerLookup({int(key):row for key,row in makers.items()})
    assert lookup.find('可爱','CAWB')==4469
    assert lookup.find('Other','CAWB')==4470
    assert lookup.find('待确认','SHARED') is None
    service.save(service.analysis,{'version':1,'items':makers})
    db.upsert(actor['id'],Work('CAWB-001','测试','','',studio='可爱'),None)
    db.upsert(actor['id'],Work('CAWD-881','测试','','',studio='kawaii'),None)
    result=client.get('/api/studio/cinema/universe').json()
    row=next(row for row in result['actors'] if row['id']==actor['id'])
    assert row['affiliation']['regions']==[{'id':'m4469','count':2}]
    assert row['affiliation']['total']==row['affiliation']['unmatched']+2


def test_small_manufacturer_evidence_uses_real_cast_ids_and_respects_manual_split():
    from app.manufacturer_analysis import small_maker_links
    from app.manufacturer_regions import ManufacturerRegions

    with sqlite3.connect(':memory:') as con:
        con.executescript('''CREATE TABLE derived_video(maker_id,content_id);
            CREATE TABLE derived_video_actress(content_id,actress_id);
            CREATE TABLE derived_video_actor(content_id,actor_id);
            INSERT INTO derived_video VALUES(1,'a'),(2,'b'),(3,'c'),(4,'d');
            INSERT INTO derived_video_actress VALUES('a',11),('a',12),('b',11),('b',12),('d',11),('d',12);
            INSERT INTO derived_video_actor VALUES('c',11),('c',12);''')
        makers={mid:{'id':mid,'name':f'Studio {mid}','name_en':'','tier':'large' if mid==4 else 'small',
                    'works':1,'labels':[]} for mid in (1,2,3,4)}
        links=small_maker_links(con,makers)
    assert links==[[1,2,2,1.0]]
    state={'assignments':{},'names':{},'small_maker_links':links}
    assigned,_=ManufacturerRegions.groups(makers,state)
    assert assigned[1]==assigned[2] and assigned[3]!=assigned[2] and assigned[4]!=assigned[2]
    state['assignments']['1']='m1'
    assigned,_=ManufacturerRegions.groups(makers,state)
    assert assigned[1]!=assigned[2]


def test_fusion_radar_exposes_alias_evidence_and_preserves_identity(studio):
    client, _, db, first, second, _ = studio
    with db.connect() as con:
        con.execute('INSERT OR IGNORE INTO actor_aliases(actor_id,alias,normalized) VALUES(?,?,?)',
                    (second['id'],first['name'],first['name'].casefold()))
        con.execute("INSERT INTO metadata_actor_identities(source,external_id,actor_id,updated_at) VALUES('fixture','one',?,'')",
                    (first['id'],))
        con.execute("INSERT INTO metadata_actor_identities(source,external_id,actor_id,updated_at) VALUES('fixture','two',?,'')",
                    (second['id'],))
    endpoint=f"/api/studio/actors/{first['id']}/fusion"
    response=client.get(endpoint+'/candidates')
    assert response.is_success,response.text
    row,=response.json()['items']
    assert row['id']==second['id'] and row['confidence']=='有冲突'
    assert row['evidence'] and row['conflicts'] and row['combined_count']>=row['work_count']
    assert len(client.get(endpoint).json()['members'])==1
    assert client.put(endpoint,json={'add':[second['id']]}).status_code==428
    assert len(client.get(endpoint).json()['members'])==1


def test_glossary_matches_cast_and_retranslates_only_automatic_history(studio,monkeypatch):
    from app.language import Translator
    from app.translation_glossary import cache_key,matching

    client,app,db,first,second,_=studio
    base='/api/studio/translation-glossary'
    original='春の監督とカナの作品'
    db.upsert(first['id'],Work('TERM-221',original,'',''),None)
    alias={'kind':'actor','kana':'カナ','romaji':'Kana','aliases':['出演名']}
    for actor,ja,zh in [(first,'かな','卡娜'),(second,'カナ','佳娜')]:
        result=client.post(base,json={**alias,'actor_id':actor['id'],'ja':ja,'zh':zh})
        assert result.status_code==201,result.text
    assert matching(db,'カナ','zh')=={}
    assert matching(db,original,'zh','TERM-221')=={'カナ':'卡娜','監督':'导演'}
    first_key=cache_key('test',matching(db,original,'zh','TERM-221'))
    term=client.post(base,json={'ja':'監督','zh':'导演者'}).json()
    assert first_key!=cache_key('test',matching(db,original,'zh','TERM-221'))
    assert client.delete(base+'/'+term['id']).status_code==428
    assert client.get(base,params={'q':'出演名'}).json()['total']==2
    with db.connect() as con:
        con.execute("UPDATE works SET title_ja=?,title_zh='以前的标题',title_translation_status='manual' WHERE code='TERM-221'",(original,))
    app.state.settings.save({'translation_provider':'ollama','translation_url':'http://127.0.0.1:11434'})
    calls=[]
    def translate(self,text,target,code):
        calls.append((text,target,code));return '导演者与卡娜的春日作品','ja'
    monkeypatch.setattr(Translator,'translate',translate)
    endpoint='/api/studio/translation-history/TERM-221'
    assert client.post(endpoint,json={}).status_code==428
    assert client.post(endpoint,json={'confirmed':True}).json()=={'updated':[]}
    assert not calls
    with db.connect() as con:
        con.execute("UPDATE works SET title_translation_status='complete' WHERE code='TERM-221'")
    assert client.post(endpoint,json={'confirmed':True}).json()=={'updated':['title_zh']}
    assert calls==[(original,'zh','TERM-221')]
    with db.connect() as con:
        row=con.execute("SELECT title,title_ja,title_zh FROM works WHERE code='TERM-221'").fetchone()
        assert tuple(row)==(original,original,'TERM-221 导演者与卡娜的春日作品')
