import json,time,threading
from concurrent.futures import ThreadPoolExecutor
import pytest
from bs4 import BeautifulSoup
from app.metadata import MetadataError
from app.metasources.budget_context import CANCEL
from app.studio_common import StudioError
from test_samples import gallery


def test_start_does_not_block_event_loop_while_verifying_cached_images(gallery,monkeypatch):
    c,app,s,pics=gallery;entered=threading.Event();release=threading.Event();original=s.status
    def status(*args,**kwargs):entered.set();assert release.wait(3);return original(*args,**kwargs)
    monkeypatch.setattr(s,'status',status)
    monkeypatch.setattr(s,'discover',lambda *a:None)
    with ThreadPoolExecutor(max_workers=1) as pool:
        request=pool.submit(c.post,'/api/library/works/DEMO-001/samples/fetch',json={})
        assert entered.wait(2)
        start=time.monotonic();r=c.get('/api/health');elapsed=time.monotonic()-start
        release.set();assert r.status_code==200 and elapsed<.5
        assert request.result().status_code==202


def test_cancelled_image_is_not_recorded_as_a_failed_image(gallery):
    c,app,s,pics=gallery;entered=threading.Event();cancelled=threading.Event()
    s.add('DEMO-001',['https://example.org/slow.jpg'],'test','https://example.org/')
    def fetch(url,*args,**kwargs):
        entered.set();assert CANCEL.get().wait(2)
        raise MetadataError('页面已离开',422,'cancelled')
    pics.fetch=fetch
    with ThreadPoolExecutor(max_workers=1) as pool:
        request=pool.submit(s.get,'DEMO-001',0,False,cancelled)
        assert entered.wait(2);cancelled.set()
        with pytest.raises(StudioError) as error:request.result()
        assert error.value.status==409
    with app.state.db.connect() as con:
        row=con.execute('SELECT state,error FROM work_samples').fetchone();assert tuple(row)==('pending','')


def test_compact_status_and_diagnostics_do_not_duplicate_full_gallery(gallery):
    c,app,s,pics=gallery;urls=['https://example.org/'+str(i)+'.jpg' for i in range(20)]
    s.add('DEMO-001',urls,'test','https://example.org/',{'record_code':'DEMO-001','record_cid':'demo001','sample_urls':urls})
    compact=c.get('/api/library/works/DEMO-001/samples?diagnostics=false').json()
    full=c.get('/api/library/works/DEMO-001/samples').json()
    assert compact['diagnostics']==[] and len(compact['items'])==20
    assert len(full['diagnostics'])==20
    assert all('sample_urls' not in d['identity_record'] for d in full['diagnostics'])
    assert len(json.dumps(compact))<len(json.dumps(full))


def test_new_detail_groups_keep_all_existing_controls_once(gallery):
    c,app,s,pics=gallery;soup=BeautifulSoup(c.get('/works/DEMO-001').text,'html.parser')
    for identity in ['detail-back','detail-title-edit','cover-quick-original','detail-favorite','detail-refresh','detail-edit','detail-delete','personal-form','sample-visibility-toggle','detail-cover-toggle','detail-cache-status']:
        assert len(soup.select('#'+identity))==1
    assert soup.select_one('.detail-sidebar #personal-form')
    assert soup.select_one('.detail-support #detail-quality')
    assert soup.select_one('.detail-metadata #detail-genres')


def test_viewer_cancel_is_scoped_and_rejects_invalid_tokens(gallery):
    c,app,s,pics=gallery;a='a'*32;b='b'*32
    first=s.viewer_event('DEMO-001',a);other=s.viewer_event('DEMO-001',b)
    assert c.post('/api/library/works/DEMO-001/samples/cancel',json={'viewer':a}).status_code==200
    assert first.is_set() and not other.is_set()
    assert c.post('/api/library/works/DEMO-001/samples/cancel',json={'viewer':'invalid'}).status_code==422
    assert s.viewer_event('DEMO-002',a).is_set() is False
