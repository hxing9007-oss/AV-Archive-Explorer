import asyncio
import threading

from test_samples import gallery, image


async def drain(cache, gallery):
    await asyncio.gather(*(entry[0] for entry in cache.tasks.values()))
    await asyncio.gather(*gallery.tasks.values())


def test_opened_work_starts_all_cache_paths_even_with_hidden_gallery(gallery, monkeypatch):
    client, app, samples, pictures = gallery
    state = app.state
    api = '/api/library/works/DEMO-001'
    calls = []
    entered = threading.Event()
    release = threading.Event()
    still = 'https://example.org/still.png'
    pictures.payloads = {still:image()}
    samples.add('DEMO-001',[still],'test','https://example.org/work')
    state.settings.save({'download_images':True,'auto_confirm_rules':False})

    def summary(code, generate_ja):
        calls.append(('summary',code,generate_ja))

    async def details(context, code, selected, deadline, *, automatic, allow_public):
        calls.append(('metadata',code,automatic,allow_public))
        entered.set()
        assert await asyncio.to_thread(release.wait,5)
        return {'changed':['duration']}

    def video(code):
        return {'binding':'test-binding'}

    def startup(code, record):
        calls.append(('video',code,record['binding']))

    monkeypatch.setattr(state.multi_source.summaries,'ensure',summary)
    monkeypatch.setattr(state.quality_enrichment,'enrich_one',details)
    monkeypatch.setattr(state.openlist_video,'binding',video)
    monkeypatch.setattr(state.openlist_video.startup_files,'enqueue',startup)
    assert client.get('/api/studio/sample-visibility-settings').json()['hidden']
    assert client.get('/works/DEMO-001').status_code==200
    assert client.post(api+'/detail-cache').status_code==202
    try:
        assert entered.wait(3)
        assert client.post(api+'/detail-cache').json()['running']
        assert client.get('/api/library/works/DEMO-001').status_code==200
    finally:
        release.set()
    client.portal.call(drain,state.detail_cache,samples)
    result=client.get(api+'/detail-cache').json()
    assert result['metadata_changed'] and result['assets_queued'] and not result['running'] and not result['failed']
    assert sorted(calls)==[('metadata','DEMO-001',True,False),('summary','DEMO-001',True),
                           ('video','DEMO-001','test-binding')]
    assert samples.status('DEMO-001')['cached_count']==1
    assert len(pictures.calls)==1
    assert client.post(api+'/detail-cache').json()==result


def test_details_cache_reports_stage_error_and_keeps_metadata(gallery, monkeypatch):
    client, app, samples, pictures = gallery
    state=app.state
    api='/api/library/works/DEMO-001'
    state.settings.save({'download_images':False,'auto_confirm_rules':False})

    def failed(*_,**__):
        raise OSError('example error')

    async def fill(*_,**__):
        return {'changed':[]}

    monkeypatch.setattr(state.multi_source.summaries,'ensure',failed)
    monkeypatch.setattr(state.quality_enrichment,'enrich_one',fill)
    assert client.post(api+'/detail-cache').status_code==202
    client.portal.call(drain,state.detail_cache,samples)
    assert client.get(api+'/detail-cache').json()['failed']==['summary']
    assert client.get(api).json()['title']=='测试作品'
    assert client.post('/api/library/works/MISSING/detail-cache').status_code==404
