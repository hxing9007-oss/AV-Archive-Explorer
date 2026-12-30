import base64,io,json,sqlite3
from PIL import Image
from fastapi.testclient import TestClient
from app.main import create_app
from app.metasources.base import ActorCredit,SourceError
from test_work_management import manager,finish,lookup


def test_identifying_actor_does_not_import_the_basis_work(manager):
    c,app,pages,keys=manager;p=lookup(c)
    r=c.post('/api/studio/work-lookup/'+p['id']+'/actors',json={'selections':[{'key':p['actors'][0]['key']}],'confirmed':True})
    assert r.status_code==201,r.text
    assert r.json()['added']==1 and r.json()['linked']==0
    a=c.get('/api/studio/actors').json()['items'][0]
    assert c.get('/api/studio/actors/'+str(a['id'])).json()['basis_code']=='DEMO-001'
    with app.state.db.connect() as con:
        assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==0
        assert con.execute('SELECT COUNT(*) FROM actor_works').fetchone()[0]==0
    assert c.post('/api/studio/work-lookup/'+p['id']+'/actors',json={'selections':[{'key':p['actors'][0]['key']}],'confirmed':True}).json()['added']==0


def test_selected_import_is_metadata_only(manager):
    c,app,pages,keys=manager;a=app.state.db.ensure_actor('测试演员甲');url=f"/api/studio/actors/{a['id']}"
    scan=finish(c,c.post(url+'/catalog-scan',json={}).json());assert c.get(url+'/works').json()['total']==0
    result=finish(c,c.post(url+'/catalog-import',json={'preview_id':scan['preview_id'],'codes':['DEMO-002'],'confirmed':True}).json())
    assert result['new_count']==1 and not app.state.db.image_work('DEMO-001')
    with app.state.db.connect() as con:assert not con.execute("SELECT 1 FROM sqlite_master WHERE name='work_magnets'").fetchone()


def test_specific_source_tests_real_metadata_and_does_not_import(manager):
    c,app,pages,keys=manager
    p=finish(c,c.post('/api/studio/metadata-sources/'+keys[1]+'/test',json={'mode':'code','query':'demo_001'}).json())
    assert p['success'] and p['code']=='DEMO-001' and p['image_verified']
    assert p['image_width']==300 and not p['works_saved']
    assert not app.state.db.actors()
    pages.block_first=True
    r=finish(c,c.post('/api/studio/metadata-sources/'+keys[0]+'/test',json={'mode':'code','query':'DEMO-001'}).json())
    assert not r['success'] and r['status']=='restricted'
    r=finish(c,c.post('/api/studio/metadata-sources/'+keys[1]+'/test',json={'mode':'actor','query':'测试演员甲'}).json())
    assert r['success'] and '测试演员甲' in r['actors']
    with app.state.db.connect() as con:assert not con.execute('SELECT 1 FROM works').fetchone()


def test_multisource_portraits_are_previewed_before_choice(manager,monkeypatch):
    c,app,pages,keys=manager;a=app.state.db.ensure_actor('测试演员甲');seen=[]
    class Adapter:
        capabilities={'actor'}
        def __init__(self,key):self.key=key
        def actor_search(self,name):
            seen.append(self.key)
            return {'actors':[ActorCredit('测试演员甲',source=self.key,avatar_url='https://images.example.org/'+self.key[-4:]+'.jpg'),ActorCredit('另一个演员',avatar_url='https://images.example.org/unrelated.jpg')]}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,*_:Adapter(key))
    async def download(url):
        image=io.BytesIO();Image.new('RGB',(200,300),'#335544' if keys[0][-4:] in url else '#806040').save(image,'JPEG')
        return image.getvalue(),{},url
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    monkeypatch.setattr(app.state.actor_avatars.gfriends,'index',lambda:{})
    url=f"/api/studio/actors/{a['id']}";r=finish(c,c.post(url+'/portrait-candidates',json={}).json())
    assert seen==keys and len(r['candidates'])==2 and not r['avatar_changed']
    assert not c.get(url).json()['avatar_key']
    chosen=r['candidates'][1];body={'preview_id':r['preview_id'],'candidate_id':chosen['id'],'confirmed':True}
    assert c.post(url+'/portrait-choice',json={**body,'confirmed':False}).status_code==428
    assert c.get(url+'/portrait-previews/'+r['preview_id']+'/'+chosen['id']).headers['content-type']=='image/jpeg'
    assert c.post(url+'/portrait-choice',json=body).json()['avatar_changed']
    assert c.get(url).json()['avatar_url']==chosen['image_url']
    old=c.get(url).json()['avatar_key']
    with app.state.db.connect() as con:con.execute('UPDATE review_previews SET expires_at=0 WHERE id=?',(r['preview_id'],))
    assert c.post(url+'/portrait-choice',json=body).status_code==410
    assert c.get(url).json()['avatar_key']==old


def test_gfriends_previews_first_and_keeps_optional_sources(manager,monkeypatch):
    from app.gfriends import Portrait, RAW
    from app.language import match_key
    c,app,_,keys=manager
    db=app.state.db
    root=db.ensure_actor('主显示艺名')['id']
    member=db.ensure_actor('测试演员甲')['id']
    from app.actor_identity import change
    with db.connect() as con:
        change(con,root,add=[member],portrait_id=member,confirmed=True)
    source=app.state.actor_avatars.gfriends
    photos=[Portrait('7-S1','测试演员甲.jpg','10'),Portrait('8-Example','测试演员甲-1.jpg','11'),
            Portrait('8-Copy','测试演员甲-2.jpg','12')]
    monkeypatch.setattr(source,'index',lambda:{match_key('测试演员甲'):photos})
    def image(size,color):
        data=io.BytesIO()
        Image.new('RGB',size,color).save(data,'JPEG')
        return data.getvalue()
    sizes=[(300,400),(600,800),(600,800)]
    def photo(item):
        url=item.url(RAW)
        return url,(image(sizes[photos.index(item)],'#304040'),{},url)
    monkeypatch.setattr(source,'photo',photo)
    attempted=[]
    async def other(ctx,actor,config,errors):
        attempted.append('other')
        yield ActorCredit('主显示艺名',avatar_url='https://example.org/other.jpg'),'其他来源',keys[0]
    async def download(url):
        return image((280,300),'#614d40'),{},url
    monkeypatch.setattr(app.state.actor_avatars,'public_credits',other)
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    url=f'/api/studio/actors/{root}'
    result=finish(c,c.post(url+'/portrait-candidates',json={}).json())
    assert result['preferred_only'] and result['useful_site_count']==1 and not attempted
    choices=result['candidates']
    assert [(p['source'],p['collection'],p['width']) for p in choices]==[('Gfriends','Example',600),('Gfriends','S1',300)]
    assert not c.get(url).json()['avatar_key']
    for choice in choices:
        response=c.get(f"{url}/portrait-previews/{result['preview_id']}/{choice['id']}")
        assert response.headers['content-type']=='image/jpeg'
    combined=finish(c,c.post(url+'/portrait-candidates',json={'all_sources':True}).json())
    assert not combined['preferred_only'] and attempted==['other']
    assert [p['source'] for p in combined['candidates']]==['Gfriends','Gfriends','其他来源']
    request={'preview_id':result['preview_id'],'candidate_id':choices[1]['id']}
    assert c.post(url+'/portrait-choice',json={**request,'confirmed':False}).status_code==428
    response=c.post(url+'/portrait-choice',json={**request,'confirmed':True})
    assert response.status_code==200,response.text
    stored=app.state.actor_center.get(member,raw=True)
    actor=c.get(url).json()
    assert stored['avatar_url']==choices[1]['image_url']
    assert actor['avatar_key']==stored['avatar_key'] and actor['avatar_key']
    assert c.get(actor['avatar_image']).headers['content-type']=='image/jpeg'


def test_follow_migration_preserves_collection_and_backs_up_first(tmp_path):
    path=tmp_path/'library.sqlite3';app=create_app(path)
    with TestClient(app):
        a=app.state.db.ensure_actor('原收藏');b=app.state.db.ensure_actor('原关注')
    from app.database import Database
    with Database(path).connect() as con:
        con.execute("DELETE FROM studio_settings WHERE key='actor-workspace-v1'")
        con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) VALUES(?)',(a['id'],));con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) VALUES(?)',(b['id'],))
        con.execute("UPDATE actor_profiles SET favorite=1,followed=0,notes='保留笔记' WHERE actor_id=?",(a['id'],))
        con.execute('UPDATE actor_profiles SET favorite=0,followed=1 WHERE actor_id=?',(b['id'],))
    updated=create_app(path)
    with TestClient(updated) as c:
        for actor in (a,b):
            value=c.get('/api/studio/actors/'+str(actor['id'])).json();assert value['followed'] and value['favorite']
        assert c.get('/api/studio/actors/'+str(a['id'])).json()['notes']=='保留笔记'
        backups=list((tmp_path/'backups').glob('*.sqlite3'));assert backups
        assert any(sqlite3.connect(p).execute('SELECT followed FROM actor_profiles WHERE actor_id=?',(a['id'],)).fetchone()==(0,) for p in backups)
        c.patch('/api/studio/actors/'+str(a['id']),json={'followed':False})
        r=c.get('/api/studio/actors/'+str(a['id'])).json();assert not r['favorite'] and not r['followed']


def test_restart_preserves_existing_actor_label_spelling(tmp_path):
    from app.database import Database
    path=tmp_path/'library.sqlite3';db=Database(path);a=db.ensure_actor('博多彩葉')
    with db.connect() as con:con.execute('UPDATE actors SET name_zh=? WHERE id=?',('博多彩葉',a['id']))
    db=Database(path)
    with db.connect() as con:assert con.execute('SELECT name_zh FROM actors WHERE id=?',(a['id'],)).fetchone()[0]=='博多彩葉'
