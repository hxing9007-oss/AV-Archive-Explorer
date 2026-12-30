import asyncio,json,time,sqlite3
import pytest
from app.code_aliases import canonical,canonical_prefix,variants
from app.metasources.identity import query_code
from app.actor_workspace import normalized_entries
from app.models import Work
from app.database import now
from app.metasources.base import SourceRecord,ActorCredit
from app.metasources.r18local import R18Local
from test_work_management import manager,finish
from test_private_sources import private_file
from test_cover_fallback import Context

@pytest.mark.parametrize('raw,expected',[
 ('4IPX-123','IPX-123'),('4kipx00123','IPX-123'),('XXIPX-123','IPX-123'),('XX IPX 123','IPX-123'),('4-IPX-123','IPX-123'),
 ('4IPZZ-001','IPZZ-001'),('4SSIS-123','SSIS-123'),('4SONE-218','SONE-218'),('ZZMIDV-123','MIDV-123'),('4RBB-123','RBB-123'),
 ('300MIUM-123','300MIUM-123'),('259LUXU-123','259LUXU-123'),('200GANA-123','200GANA-123'),('SIRO-123','SIRO-123'),
 ('FC2-PPV-1234567','FC2-PPV-1234567'),('HUNTA-123','HUNTA-123'),('IPZZ-123','IPZZ-123'),('UNKNOWN-123','UNKNOWN-123'),
 ('IPXVR-123','IPXVR-123'),('110123-001','110123-001')])
def test_known_series_decorations_and_independent_codes(raw,expected):assert query_code(raw)==expected

def row(code,title='',tag=''):
 return {'code':code,'title':title or code,'genres':[tag] if tag else [],'sources':['来源 '+code],'origins':[{'source':'private','kind':'dict','row':{'dvd_id':code}}]}

def test_canonical_variant_wins_and_other_metadata_origins_are_retained():
 result=normalized_entries([row('4IPX-123','变体标题','标签甲'),row('IPX-123','标准标题','标签乙'),row('4KIPX-00123','另一变体','标签丙'),row('XXIPX-123','额外前缀'),row('4IPX-124','只有变体')])
 assert [r['code'] for r in result]==['IPX-123','IPX-124']
 assert result[0]['title']=='标准标题' and result[1]['title']=='只有变体'
 assert len(result[0]['origins'])==4 and set(result[0]['genres'])=={'标签甲','标签乙','标签丙'}
 result=normalized_entries([row('4IPX-123','变体标题'),row('IPX-00123','标准标题（前导零）')])
 assert len(result)==1 and result[0]['title']=='标准标题（前导零）'

def preview(app,actor,entries):
 identity='prefix-test-preview';payload={'actor_id':actor['id'],'items':entries,'reports':[],'created_at':now()}
 with app.state.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'actor_catalog',str(actor['id']),json.dumps(payload),time.time(),time.time()+7200))
 return identity

def test_existing_cached_previews_have_one_prefix_and_one_selectable_code(manager):
 client,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲')
 app.state.db.upsert(actor['id'],Work('IPX-123','本地作品','','https://a.example.org/local'),None)
 identity=preview(app,actor,[row('4IPX-123'),row('IPX-123'),row('4KIPX-00123'),row('XXIPX-124'),row('IPX-124'),row('4IPZZ-123')])
 base=f"/api/studio/actors/{actor['id']}/catalog-previews/{identity}"
 result=client.get(base,params={'include_all':True}).json()
 assert result['unfiltered_total']==3
 assert result['prefixes']==[{'name':'IPX-','count':2},{'name':'IPZZ-','count':1}]
 assert result['codes']==['IPX-124','IPZZ-123']
 assert next(r for r in result['items'] if r['code']=='IPX-123')['already_added']
 assert client.get(base,params={'prefixes':['4IPX-','XXIPX-']}).json()['total']==2
 assert client.get(base,params={'q':'4KIPX-00124'}).json()['codes']==['IPX-124']
 selected=app.state.actor_workspace.load_selection(actor['id'],identity,['4IPX-124','IPX-124','4KIPX-00124'])
 assert [r['code'] for r in selected]==['IPX-124']

def test_private_lookup_keeps_raw_alias_for_variant_only_records(private_file):
 with sqlite3.connect(private_file) as db:db.execute("UPDATE derived_video SET dvd_id='4IPX-123' WHERE dvd_id='DEMO-001'")
 before=private_file.read_bytes();source=R18Local({'database_path':str(private_file)})
 record=source.lookup('IPX-123');assert record.code=='IPX-123' and record.original_code=='4IPX-123'
 assert '4IPX-123' in variants('IPX-123') and 'XXIPX-123' in variants('XXIPX-123')
 assert private_file.read_bytes()==before

def test_library_rename_preserves_cached_cover_from_previous_source(manager):
 _,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲')
 app.state.db.upsert(actor['id'],Work('4SONE-218','已有作品','https://a.example.org/current.jpg','https://a.example.org/work'),None)
 app.state.db.save_image('4SONE-218','cover','https://b.example.org/previous.jpg','https://b.example.org/previous.jpg','existing-cache-key','image/jpeg')
 before=app.state.db.image_record('4SONE-218','cover')
 from app.work_normalization import consolidate
 result=consolidate(app.state.db);after=app.state.db.image_record('SONE-218','cover')
 assert result['renamed']==1 and after=={**before,'code':'SONE-218'}
 with app.state.db.connect() as db:assert db.execute('SELECT code FROM actor_works').fetchone()[0]=='SONE-218'

def test_scan_merges_same_source_variants_before_import_and_fetches_canonical_first(manager,monkeypatch):
 client,app,_,keys=manager;actor=app.state.db.ensure_actor('测试演员甲');credit=ActorCredit('测试演员甲',source=keys[0],external_id='actor-1')
 calls=[]
 class Provider:
  capabilities={'code','actor_catalog'}
  def actor_catalog(self,*args):return {'items':[{'dvd_id':'4IPX-123','content_id':'variant','title':'变体标题'},{'dvd_id':'IPX-123','content_id':'canonical','title':'标准标题'},{'dvd_id':'4KIPX-123','content_id':'ultra','title':'另一个版本'}],'has_more':False}
  def catalog_detail(self,raw):
   calls.append(raw['dvd_id']);return SourceRecord(raw['dvd_id'],title='标准标题',cover_url='https://a.example.org/cover.jpg',release_date='2026-01-01',genres=['旅行'],actors=[credit],source=keys[0],source_url='https://a.example.org/IPX-123')
 provider=Provider()
 config=app.state.multi_source.configuration();config['priority']=[keys[0]]
 monkeypatch.setattr(app.state.multi_source,'catalog_configuration',lambda:config)
 monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:provider)
 monkeypatch.setattr(app.state.actor_work_tools,'resolve',lambda *args:(provider,credit))
 scan=finish(client,client.post(f"/api/studio/actors/{actor['id']}/catalog-scan",json={}).json())
 identity=scan['preview_id'];entries=app.state.actor_workspace.load_selection(actor['id'],identity,['4IPX-123'])
 assert len(entries)==1 and entries[0]['title']=='标准标题' and len(entries[0]['origins'])==3
 async def no_cover(*args,**kwargs):return {'available':True}
 monkeypatch.setattr(app.state.actor_work_tools.cover_resolver,'resolve',no_cover)
 result=finish(client,client.post(f"/api/studio/actors/{actor['id']}/catalog-import",json={'preview_id':identity,'codes':['4IPX-123','IPX-123'],'confirmed':True}).json())
 assert result['new_count']==1 and result['linked']==1 and calls==['IPX-123']
 with app.state.db.connect() as db:
  assert [r[0] for r in db.execute('SELECT code FROM works')]==['IPX-123']
  assert db.execute('SELECT COUNT(*) FROM actor_works').fetchone()[0]==1
