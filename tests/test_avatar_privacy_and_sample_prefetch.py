import asyncio,hashlib,time
import threading
from pathlib import Path
from test_samples import gallery,image
from test_work_management import manager,seed_delete


def test_avatar_default_persistence_and_independent_preferences(manager):
    client,app,_,_=manager
    endpoint='/api/studio/actor-avatar-settings'
    assert client.get(endpoint).json()['hidden'] is True
    covers=client.get('/api/studio/detail-cover-settings').json()
    samples=client.get('/api/studio/sample-visibility-settings').json()
    shown=client.put(endpoint,json={'hidden':False}).json()
    assert shown['hidden'] is False and shown['version']==1
    from app.display_settings import ActorAvatarSettings
    assert ActorAvatarSettings(app.state.db).get()==shown
    assert client.get('/api/studio/detail-cover-settings').json()==covers
    assert client.get('/api/studio/sample-visibility-settings').json()==samples
    client.put('/api/studio/sample-visibility-settings',json={'hidden':False})
    assert client.get(endpoint).json()==shown
    assert client.put(endpoint,json={'hidden':True}).json()['version']==2


async def finish(gallery):
    await asyncio.gather(*list(gallery.tasks.values()))


def test_hidden_gallery_prefetches_all_bytes_and_reopen_uses_local_files(gallery):
    client,app,s,pics=gallery
    urls=['https://example.org/one.png','https://example.org/two.png']
    pics.payloads={urls[0]:image('#112233'),urls[1]:image('#334455')}
    s.add('DEMO-001',urls,'test','https://example.org/work')
    assert client.get('/api/studio/sample-visibility-settings').json()['hidden']
    assert client.post('/api/library/works/DEMO-001/samples/fetch',json={'force':False}).status_code==202
    client.portal.call(finish,s)
    assert s.status('DEMO-001')['cached_count']==2
    assert len(list((s.root/'DEMO-001').glob('*.img')))==2
    assert len(pics.calls)==2
    client.post('/api/library/works/DEMO-001/samples/fetch',json={})
    client.portal.call(finish,s)
    assert len(pics.calls)==2
    assert client.get('/api/studio/sample-visibility-settings').json()['hidden']


def test_prefetch_partial_failure_keeps_successes(gallery):
    client,app,s,pics=gallery
    urls=['https://example.org/good.png','https://example.org/bad.png']
    pics.payloads={urls[0]:image(),urls[1]:b'<html>not an image</html>'}
    s.add('DEMO-001',urls,'test','https://example.org/work')
    client.post('/api/library/works/DEMO-001/samples/fetch',json={});client.portal.call(finish,s)
    status=s.status('DEMO-001')
    assert status['cached_count']==1 and status['failed_count']==1
    assert status['prefetch']=={'done':2,'total':2,'failed':1}


def test_delete_stops_gallery_and_rejects_new_requests(gallery):
    client,app,s,pics=gallery
    s.add('DEMO-001',['https://example.org/one.png'],'test','https://example.org/work')
    client.portal.call(s.stop_for_delete,['DEMO-001'])
    assert client.post('/api/library/works/DEMO-001/samples/fetch',json={}).status_code==409
    assert client.get('/api/library/works/DEMO-001/samples/0').status_code==409
    assert not pics.calls
    s.finish_delete(['DEMO-001'])
    assert client.get('/api/library/works/DEMO-001/samples/0').status_code==200


def test_deleted_work_network_caches_removed_shared_body_retained(manager):
    _,app,_,_=manager;seed_delete(app)
    db=app.state.db;network=app.state.network_protection
    deleted='https://example.org/deleted.jpg';shared='https://example.org/shared.jpg';other='https://example.org/other.jpg'
    with db.connect() as con:
        con.execute('UPDATE works SET cover_url=? WHERE code=?',(deleted,'ABC-001'))
        con.execute('UPDATE works SET cover_url=? WHERE code=?',(shared,'ABC-002'))
    raw=image();digest=hashlib.sha256(raw).hexdigest()
    for url in (deleted,shared):network._store(network.key(url,'GET',None,None),'example.org',url,'GET',200,{'content-type':'image/png'},raw,86400,'decoded_image',url)
    exclusive=image('#456789');exclusive_digest=hashlib.sha256(exclusive).hexdigest()
    network._store('old-only','example.org','https://example.org/ABC-001.png','GET',200,{},exclusive,86400,'decoded_image','https://example.org/ABC-001.png')
    preview=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']})
    app.state.work_management.apply_delete(preview['id'],True)
    report=app.state.work_management.purger.run(include_backups=False)
    assert not report['errors'],report
    with network.connect() as con:
        assert not con.execute('SELECT 1 FROM responses WHERE url=?',(deleted,)).fetchone()
        assert con.execute('SELECT 1 FROM responses WHERE url=?',(shared,)).fetchone()
    assert (network.bodies/(digest+'.bin')).is_file()
    assert not (network.bodies/(exclusive_digest+'.bin')).exists()
    with db.connect() as con:assert not con.execute("SELECT 1 FROM studio_settings WHERE key='work-purge-urls-v1'").fetchone()


def test_delete_removes_entire_sample_folder(manager):
    _,app,_,_=manager;seed_delete(app);root=app.state.samples.root
    folder=root/'ABC-001';folder.mkdir();(folder/'owned.img').write_bytes(image());(folder/'partial.part').write_bytes(b'partial')
    other=root/'ABC-002';other.mkdir();(other/'keep.img').write_bytes(image())
    startup=app.state.openlist_video.startup_files.root
    for code in ('ABC-001','ABC-002'):
        directory=startup/code;directory.mkdir(parents=True)
        (directory/('1'*32+'.prefix')).write_bytes(b'video head')
    preview=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']})
    app.state.work_management.apply_delete(preview['id'],True)
    report=app.state.work_management.purger.run(include_backups=False)
    assert not report['errors'] and not folder.exists() and (other/'keep.img').is_file()
    assert not (startup/'ABC-001').exists() and (startup/'ABC-002'/('1'*32+'.prefix')).is_file()


def test_navigation_cancel_leaves_background_prefetch_running(gallery):
    client,app,s,pics=gallery;entered=threading.Event();release=threading.Event()
    def fetch(url,limit=0,request_headers=None,**kwargs):
        entered.set();assert release.wait(5)
        return image(),{'content-type':'image/png'},url
    pics.fetch=fetch
    s.add('DEMO-001',['https://example.org/one.png'],'test','https://example.org/work')
    client.post('/api/library/works/DEMO-001/samples/fetch',json={});assert entered.wait(3)
    client.post('/api/library/works/DEMO-001/samples/cancel',json={'viewer':'leaving-page'})
    assert not s.work_event('DEMO-001').is_set()
    release.set();client.portal.call(finish,s)
    assert s.status('DEMO-001')['cached_count']==1


def test_delete_route_cancels_inflight_prefetch_before_purge(gallery):
    client,app,s,pics=gallery;entered=threading.Event()
    def fetch(url,limit=0,request_headers=None,**kwargs):
        from app.metasources.budget_context import CANCEL
        from app.metadata import MetadataError
        entered.set();assert CANCEL.get().wait(5)
        raise MetadataError('已取消',409,'cancelled')
    pics.fetch=fetch
    s.add('DEMO-001',['https://example.org/one.png'],'test','https://example.org/work')
    client.post('/api/library/works/DEMO-001/samples/fetch',json={});assert entered.wait(3)
    preview=client.post('/api/studio/works/delete-preview',json={'kind':'codes','codes':['DEMO-001']}).json()
    response=client.post('/api/studio/works/delete-preview/'+preview['id']+'/apply',json={'confirmed':True})
    assert response.status_code==200,response.text
    identity=response.json()['cleanup_task']
    for _ in range(300):
        task=client.get('/api/studio/tasks/'+identity).json()
        if task['state'] not in {'queued','running'}:break
        time.sleep(.01)
    assert task['state']=='completed',task
    assert not list((s.root/'DEMO-001').glob('*'))
    assert not app.state.db.image_work('DEMO-001')
