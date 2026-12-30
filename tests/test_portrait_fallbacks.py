import io,json,asyncio
from PIL import Image
from app.metasources.base import ActorCredit,SourceRecord,SourceError
from app.models import Work
from test_work_management import manager,finish
from test_source_search_limits import configure


def image_bytes():
    b=io.BytesIO();Image.new('RGB',(200,300),'#234554').save(b,'JPEG');return b.getvalue()


def test_verified_cross_language_alias_retries_source_without_merging_actor(manager,monkeypatch):
    c,app,_,_=manager;actor=app.state.db.ensure_actor('天使もえ');calls=[]
    configure(monkeypatch,app,['catalog','encyclopedia'])
    class Adapter:
        capabilities={'actor'}
        def __init__(self,key,options):self.key=key;self.options=options
        def actor_search(self,name):
            calls.append((self.key,list(self.options['_actor_names'])))
            if self.key=='catalog':
                if '天使萌' not in self.options['_actor_names']:raise SourceError('actor_not_found','需要原站使用的别名')
                return {'actors':[ActorCredit('天使萌',avatar_url='https://example.org/portrait.jpg')]}
            return {'actors':[ActorCredit('天使もえ',aliases=['天使萌'])]}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,options,*_:Adapter(key,options))
    async def download(url):return image_bytes(),{},url
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    result=finish(c,c.post(f"/api/studio/actors/{actor['id']}/portrait-candidates",json={}).json())
    assert len(result['candidates'])==1 and calls[-1]==('catalog',['天使もえ','天使萌'])
    assert c.get('/api/studio/actors').json()['total']==1
    assert not c.get(f"/api/studio/actors/{actor['id']}").json()['avatar_key']


def test_actor_search_without_photo_falls_back_to_verified_work(manager,monkeypatch):
    c,app,_,_=manager;actor=app.state.db.ensure_actor('戸田真琴');seen=[]
    app.state.db.upsert(actor['id'],Work('DEMO-001','资料','','https://example.org/work'),None)
    configure(monkeypatch,app,['both'])
    class Adapter:
        capabilities={'actor','code'}
        def actor_search(self,name):return {'actors':[ActorCredit('戸田真琴')]}
        def lookup(self,code):seen.append(code);return SourceRecord(code=code,actors=[ActorCredit('戸田真琴',avatar_url='https://example.org/photo.jpg')])
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:Adapter())
    async def download(url):return image_bytes(),{},url
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    result=finish(c,c.post(f"/api/studio/actors/{actor['id']}/portrait-candidates",json={}).json())
    assert len(result['candidates'])==1 and seen==['DEMO-001']
    assert app.state.library.work('DEMO-001')['title']=='资料'


def test_conflicting_identity_and_wrong_work_are_rejected(manager,monkeypatch):
    c,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲')
    app.state.db.upsert(actor['id'],Work('DEMO-001','资料','','https://example.org/work'),None)
    configure(monkeypatch,app,['wrong-id','wrong-work','good']);downloads=[]
    with app.state.db.connect() as con:con.execute('INSERT INTO metadata_actor_identities VALUES(?,?,?,?,?)',('wrong-id','bound',actor['id'],'','now'))
    class Adapter:
        capabilities={'actor','code'}
        def __init__(self,key):self.key=key
        def actor_search(self,name):
            return {'actors':[] if self.key=='wrong-work' else [ActorCredit(name,external_id='other',avatar_url='https://'+self.key+'.example.org/photo.jpg')]}
        def lookup(self,code):return SourceRecord(code='DEMO-002',actors=[ActorCredit('测试演员甲',avatar_url='https://wrong.example.org/photo.jpg')])
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,*_:Adapter(key))
    async def download(url):downloads.append(url);return image_bytes(),{},url
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    result=finish(c,c.post(f"/api/studio/actors/{actor['id']}/portrait-candidates",json={}).json())
    assert len(result['candidates'])==1 and len(downloads)==1 and 'good.' in downloads[0]


def test_parser_exception_isolated_and_existing_aliases_forwarded(manager,monkeypatch):
    c,app,_,_=manager;actor=app.state.actor_center.create_manual('公开测试演员',['公开别名'],confirmed=True)
    configure(monkeypatch,app,['broken','good']);seen=[]
    class Adapter:
        capabilities={'actor'}
        def __init__(self,key,options):self.key=key;self.options=options
        def actor_search(self,name):
            if self.key=='broken':raise TypeError('parser failed')
            seen.extend(self.options['_actor_names']);return {'actors':[ActorCredit('公开别名',avatar_url='https://good.example.org/photo.jpg')]}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda key,options,*_:Adapter(key,options))
    async def download(url):return image_bytes(),{},url
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    result=finish(c,c.post(f"/api/studio/actors/{actor['id']}/portrait-candidates",json={}).json())
    assert len(result['candidates'])==1 and '公开别名' in seen
    assert any('TypeError' in e for e in result['errors'])


def test_ambiguous_same_name_does_not_expand_aliases_or_download(manager,monkeypatch):
    c,app,_,_=manager;actor=app.state.db.ensure_actor('同名演员');configure(monkeypatch,app,['ambiguous'])
    class Adapter:
        capabilities={'actor'}
        def actor_search(self,name):return {'actors':[ActorCredit(name,external_id=key,avatar_url='https://example.org/'+key+'.jpg') for key in ['one','two']]}
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:Adapter())
    async def download(url):raise AssertionError('同名歧义不可下载')
    monkeypatch.setattr(app.state.actor_avatars,'download',download)
    result=finish(c,c.post(f"/api/studio/actors/{actor['id']}/portrait-candidates",json={}).json())
    assert not result['candidates'] and any('同名人物' in e for e in result['errors'])
