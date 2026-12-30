import asyncio,io,json,time
import pytest
from PIL import Image
from app.models import Work
from app.metasources.base import SourceRecord,SourceError
from app.metadata import MetadataError
from app.images import ImageError
from test_work_management import manager
from test_cover_fallback import Context

def picture(color):
    output=io.BytesIO();Image.new('RGB',(300,200),color).save(output,'JPEG');return output.getvalue()

def completed(client,task):
    for _ in range(200):
        result=client.get('/api/studio/tasks/'+task['id']).json()
        if result['state'] not in {'queued','running','paused','cancelling'}:return result
        time.sleep(.01)
    raise AssertionError('Cover task did not finish')

def setup_cover(app):
    actor=app.state.db.ensure_actor('测试演员甲');code='TEST-001'
    app.state.db.upsert(actor['id'],Work(code,'原始标题','https://a.example.org/old.jpg','https://a.example.org/detail',genres=['旅行'],detail_complete=True),None)
    app.state.library.cache_cover(code,picture('#304050'))
    with app.state.db.connect() as con:
        overrides=json.loads(con.execute('SELECT metadata_overrides FROM works WHERE code=?',(code,)).fetchone()[0]);overrides['title']='原始标题'
        con.execute('UPDATE works SET metadata_overrides=? WHERE code=?',(json.dumps(overrides),code))
    return code,app.state.library.work(code)

def test_refresh_existing_manual_cover_uses_other_source_and_keeps_metadata(manager,monkeypatch):
    client,app,pages,keys=manager;code,before=setup_cover(app)
    raw=picture('#647c68')
    def fetch(url,limit=4_000_000,**kwargs):
        if url.endswith('old.jpg'):raise MetadataError('旧来源图片不存在',404,'not_found')
        return raw,{'content-type':'image/jpeg'},url
    pages.fetch=fetch
    class Provider:
        def lookup(self,requested):return SourceRecord(requested,title='来源标题不能覆盖',cover_url='https://b.example.org/new.jpg',source=keys[0],source_url='https://b.example.org/detail')
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:Provider())
    response=client.post('/api/studio/works/'+code+'/refresh-cover',json={});assert response.status_code==202
    result=completed(client,response.json());assert result['state']=='completed' and result['result']['changed']
    after=app.state.library.work(code)
    assert after['cover_url']=='https://b.example.org/new.jpg'
    assert after['title']==before['title'] and after['genres']==before['genres'] and after['actors']==before['actors']
    assert json.loads(after['metadata_overrides'])=={'title':'原始标题'}
    path,_=app.state.jobs.images.cached_file(code);assert path.read_bytes()==raw

def test_failed_cover_refresh_keeps_previous_image_and_manual_override(manager,monkeypatch):
    _,app,pages,keys=manager;code,before=setup_cover(app)
    path,_=app.state.jobs.images.cached_file(code);old=path.read_bytes()
    def blocked(*args,**kwargs):raise MetadataError('来源拒绝访问',403,'restricted')
    pages.fetch=blocked
    class Provider:
        def lookup(self,requested):raise SourceError('restricted','拒绝访问',403)
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:Provider())
    result=asyncio.run(app.state.actor_work_tools.cover_resolver.resolve(Context(),code,refresh=True))
    assert result['available'] and not result['changed']
    after=app.state.library.work(code)
    assert after['cover_url']==before['cover_url'] and after['metadata_overrides']==before['metadata_overrides']
    assert path.read_bytes()==old

def test_refresh_missing_cover_failure_is_explicit_and_creates_no_empty_record(manager,monkeypatch):
    client,app,_,keys=manager;actor=app.state.db.ensure_actor('测试演员甲')
    app.state.db.upsert(actor['id'],Work('TEST-001','原始作品','','https://a.example.org/detail'),None)
    class Provider:
        def lookup(self,requested):raise SourceError('not_found','该来源没有封面')
    monkeypatch.setattr(app.state.multi_source,'adapter',lambda *args:Provider())
    result=completed(client,client.post('/api/studio/works/TEST-001/refresh-cover',json={}).json())
    assert result['state']=='failed' and '未找到可用封面' in result['message']
    assert app.state.library.work('TEST-001')['cover_url']==''
    assert client.post('/api/studio/works/TEST-999/refresh-cover',json={}).status_code==404

def test_invalid_new_image_does_not_replace_existing_cover(manager,monkeypatch):
    _,app,pages,_=manager;code,before=setup_cover(app)
    class BadImage:
        def fetch(self,*args):return b'<html>not an image</html>'
    with pytest.raises(OSError):app.state.actor_work_tools.replace_source_cover(code,'https://b.example.org/new.jpg',{'source':'test'},BadImage(),replace_manual=True)
    assert app.state.library.work(code)['metadata_overrides']==before['metadata_overrides']
    assert app.state.library.work(code)['cover_url']==before['cover_url']
