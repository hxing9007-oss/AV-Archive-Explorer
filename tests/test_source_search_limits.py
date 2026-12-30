import io
from PIL import Image
from app.metasources.base import ActorCredit,SourceError
from app.models import Work
from test_work_management import manager,finish


def test_useful_site_budget_uses_fallback_for_bad_urls_and_counts_www_once():
    from app.metasources.budget import UsefulSites
    sites=UsefulSites();sites.record('https://www.example.org/profile');sites.record('https://example.org/other')
    sites.record('https://[','second');sites.record('https://third.example.org');sites.record('https://fourth.example.org')
    assert sites.sites==['example.org','second','third.example.org']
    assert sites.public()=={'useful_site_count':3,'source_limit':3,'source_limit_reached':True}


def configure(monkeypatch,app,keys,hosts=None):
    config={**app.state.multi_source.configuration(),'priority':keys,'sources':{k:{'name':k,'enabled':True,'base_url':'https://'+(hosts or {}).get(k,k+'.example.org')} for k in keys}}
    monkeypatch.setattr(app.state.multi_source,'catalog_configuration',lambda:config)
    monkeypatch.setattr(app.state.multi_source,'work_catalog_configuration',lambda:config)
    return config


def test_catalog_counts_usable_websites_not_errors_empty_pages_or_duplicate_hosts(manager,monkeypatch):
    client,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲');called=[]
    app.state.db.upsert(actor['id'],Work('DEMO-001','本地已有资料','','https://example.org/1',source='local'),None)
    keys=['blocked','empty','one','same-site','two','three','never']
    configure(monkeypatch,app,keys,{'same-site':'www.one.example.org'})
    class Adapter:
        capabilities={'actor_works'}
        def __init__(self,key):self.key=key
        def actor_catalog(self,identity,names,page):
            called.append((self.key,page))
            if self.key=='blocked':raise SourceError('restricted','来源受限',403)
            if self.key=='empty':return {'items':[{'code':'invalid'}],'has_more':False}
            number={'one':1,'same-site':1,'two':2 if page==1 else 4,'three':3,'never':5}[self.key]
            return {'items':[{'code':f'DEMO-{number:03d}','title':'目录资料'}],'has_more':self.key=='two' and page==1}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,*_:Adapter(key))
    monkeypatch.setattr(app.state.actor_work_tools,'resolve',lambda actor,key,options:(Adapter(key),ActorCredit('测试演员甲',external_id='person',source=key)))
    url=f"/api/studio/actors/{actor['id']}"
    result=finish(client,client.post(url+'/catalog-scan',json={}).json())
    assert result['useful_site_count']==3 and result['source_limit_reached']
    assert ('never',1) not in called and ('two',2) in called and ('same-site',1) in called
    assert result['missing_count']==3 and result['works_imported']==0
    preview=client.get(url+'/catalog-previews/'+result['preview_id']).json()
    assert set(preview['codes'])=={'DEMO-002','DEMO-003','DEMO-004'}
    assert preview['source_limit_reached'] and preview['useful_site_count']==3
    assert client.get(url+'/works').json()['total']==1


def test_partial_catalog_keeps_successful_pages_and_counts_as_usable(manager,monkeypatch):
    client,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲');called=[]
    configure(monkeypatch,app,['partial','two','three','never'])
    class Adapter:
        def __init__(self,key):self.key=key
        def actor_catalog(self,identity,names,page):
            called.append((self.key,page))
            if page==2:raise SourceError('rate_limited','停止后续页',429)
            return {'items':[{'code':{'partial':'DEMO-001','two':'DEMO-002','three':'DEMO-003','never':'DEMO-004'}[self.key]}],'has_more':self.key=='partial'}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,*_:Adapter(key))
    monkeypatch.setattr(app.state.actor_work_tools,'resolve',lambda actor,key,options:(Adapter(key),ActorCredit('测试演员甲',source=key)))
    result=finish(client,client.post(f"/api/studio/actors/{actor['id']}/catalog-scan",json={}).json())
    assert result['useful_site_count']==3 and result['missing_count']==3
    assert result['reports'][0]['state']=='partial' and result['reports'][0]['count']==1
    assert not any(key=='never' for key,_ in called)


def test_portraits_require_matching_actor_and_valid_image_then_stop_at_three_sites(manager,monkeypatch):
    client,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲');called=[];downloads=[]
    monkeypatch.setattr(app.state.actor_avatars,'gfriends_matches',lambda *args:[])
    keys=['blocked','wrong-person','invalid-image','one','same-site','two','three','never']
    configure(monkeypatch,app,keys,{'same-site':'www.one.example.org'})
    class Adapter:
        capabilities={'actor'}
        def __init__(self,key):self.key=key
        def actor_search(self,name):
            called.append(self.key)
            if self.key=='blocked':raise SourceError('restricted','验证拦截',403)
            return {'actors':[ActorCredit('其他演员' if self.key=='wrong-person' else '测试演员甲',source=self.key,avatar_url='https://'+self.key+'.example.org/avatar.jpg')]}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,*_:Adapter(key))
    image=io.BytesIO();Image.new('RGB',(200,300),'#304450').save(image,'JPEG');raw=image.getvalue()
    async def download(url):
        downloads.append(url)
        return (b'not an image' if 'invalid-image' in url else raw),{},url
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    monkeypatch.setattr(app.state.actor_avatars,'candidates',lambda a:[{'url':'https://fallback.example.org/profile','name':'备用','image_url':''}])
    result=finish(client,client.post(f"/api/studio/actors/{actor['id']}/portrait-candidates",json={}).json())
    assert result['useful_site_count']==3 and result['source_limit_reached']
    assert 'never' not in called and 'same-site' in called
    assert not any('fallback' in url or 'wrong-person' in url for url in downloads)
    # Identical photos from different valid sites count as useful but remain one image choice.
    assert len(result['candidates'])==1 and len(result['candidates'][0]['sources'])==4
    assert not result['avatar_changed'] and not client.get(f"/api/studio/actors/{actor['id']}").json()['avatar_key']


def test_portrait_fallbacks_share_the_same_three_site_budget(manager,monkeypatch):
    client,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲');downloads=[]
    monkeypatch.setattr(app.state.actor_avatars,'gfriends_matches',lambda *args:[])
    configure(monkeypatch,app,['one'])
    class Adapter:
        capabilities={'actor'}
        def actor_search(self,name):return {'actors':[ActorCredit('测试演员甲',avatar_url='https://one.example.org/avatar.jpg')]}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:Adapter())
    image=io.BytesIO();Image.new('RGB',(100,140),'#304450').save(image,'JPEG');raw=image.getvalue()
    async def download(url):
        downloads.append(url)
        if url.endswith('/profile'):return b'<html><head><meta property="og:type" content="profile"><meta property="og:image" content="/avatar.jpg"></head></html>',{'content-type':'text/html'},url
        return raw,{},url
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    monkeypatch.setattr(app.state.actor_avatars,'candidates',lambda a:[{'url':f'https://{host}.example.org/profile','name':host} for host in ['two','three','never']])
    result=finish(client,client.post(f"/api/studio/actors/{actor['id']}/portrait-candidates",json={}).json())
    assert result['useful_site_count']==3 and result['source_limit_reached']
    assert not any('never' in url for url in downloads)
