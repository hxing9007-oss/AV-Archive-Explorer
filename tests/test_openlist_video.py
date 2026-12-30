import json
import os
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.database import Database
from app.openlist_scan import code_keys,match_file
from app.openlist_video import OpenListVideo, install_openlist_routes, install_schema, proxy_url


class VideoBytes(httpx.AsyncByteStream):
    def __init__(self,length):
        self.length=length
        self.closed=False

    async def __aiter__(self):
        while self.length:
            size=min(self.length,8192)
            self.length-=size
            yield b'x'*size

    async def aclose(self):
        self.closed=True


class InterruptedVideo(VideoBytes):
    async def __aiter__(self):
        yield b'xyz'
        raise httpx.ReadTimeout('simulated partial range')


class MissingFirstByte(VideoBytes):
    async def __aiter__(self):
        raise httpx.ReadTimeout('simulated missing first byte')
        yield b''


@pytest.fixture
def cloud(tmp_path,monkeypatch):
    monkeypatch.delenv('AV_OPENLIST_TOKEN',raising=False)
    db=Database(tmp_path/'library.sqlite3')
    with db.connect() as con:
        con.execute("INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at) VALUES('IPX-916','Test','',datetime('now'),datetime('now'))")
    migrations=[]
    install_schema(db,migrations.append)
    install_schema(db,migrations.append)
    assert migrations==['before-openlist-video-v1']
    (tmp_path/'openlist.local.json').write_text('{"token":"fixture-secret"}')
    state={'raw':'http://127.0.0.1:5244/p/cloud/IPX-916-U.mp4?sign=private-token','requests':[],'streams':[],
           'status':206,'token':'fixture-secret','bad_password':False,'always_invalid':False,'sms':False,'directory':tmp_path}
    def upstream(request):
        state['requests'].append(request)
        assert request.url.host=='127.0.0.1' and request.url.port==5244
        path=request.url.path
        if path=='/api/auth/login':
            assert not request.headers.get('authorization')
            if state['bad_password']:return httpx.Response(200,json={'code':401,'message':'Invalid username or password'})
            state['token']='fresh-test-token'
            return httpx.Response(200,json={'code':200,'data':{'token':state['token']}})
        if path.startswith('/api/'):
            if request.headers.get('authorization')!=state['token'] or (state['always_invalid'] and path.startswith('/api/fs/')):
                return httpx.Response(200,json={'code':401,'message':'token is invalidated'})
        else:assert 'authorization' not in request.headers
        if path=='/api/me':return httpx.Response(200,json={'code':200,'data':{'role':2}})
        if path in {'/api/fs/list','/api/fs/search'}:
            if path=='/api/fs/search' and state.get('index_unavailable'):
                return httpx.Response(200,json={'code':404,'message':'search not available'})
            if path=='/api/fs/list' and state.get('directory_pages'):
                payload=json.loads(request.content)
                items=state['directory_pages'][payload['page']]
                return httpx.Response(200,json={'code':200,'data':{'total':51,'content':items}})
            if path=='/api/fs/list' and 'scan_tree' in state:
                payload=json.loads(request.content)
                entries=state['scan_tree'].get(payload['path'])
                if entries is None:
                    return httpx.Response(200,json={'code':403,'message':'permission denied'})
                start=(payload['page']-1)*payload['per_page']
                return httpx.Response(200,json={'code':200,'data':{'total':len(entries),'content':entries[start:start+payload['per_page']]}})
            return httpx.Response(200,json={'code':200,'data':{'total':2,'content':[
                {'name':'other.mp4','parent':'/cloud'}, {'name':'IPX-916-U.mp4','parent':'/cloud'}
            ]}})
        if path=='/api/fs/get':
            if state['sms']:return httpx.Response(200,json={'code':500,'message':'迅雷需要短信验证'})
            if 'missing' in json.loads(request.content)['path']:
                return httpx.Response(200,json={'code':500,'message':'object not found'})
            return httpx.Response(200,json={'code':200,'data':{'is_dir':False,'raw_url':state['raw']}})
        if state['status']!=206:
            return httpx.Response(state['status'],headers={'Location':'https://external.invalid/secret'})
        assert path==httpx.URL(state['raw']).path
        requested=request.headers['range'].split('=')[1]
        if state.get('reject_open') and requested.endswith('-'):
            return httpx.Response(500)
        if requested=='-64':start,end=6_000_000_000-64,6_000_000_000-1
        else:
            begin,finish=requested.split('-')
            start,end=int(begin),int(finish) if finish else state.get('size',6_000_000_000)-1
        stream_type=MissingFirstByte if state.pop('missing_first_byte',False) else (
            InterruptedVideo if state.pop('interrupt_next',False) else VideoBytes)
        stream=stream_type(end-start+1)
        state['streams'].append(stream)
        return httpx.Response(206,headers={'Content-Range':f'bytes {start}-{end}/{state.get("size",6_000_000_000)}',
           'Content-Type':'video/mp4','Content-Length':str(end-start+1),'Accept-Ranges':'bytes',
           **({'ETag':state['etag']} if 'etag' in state else {})},stream=stream)
    app=FastAPI()
    app.state.db=db
    app.state.catalog=SimpleNamespace(require_code=lambda code:code.upper())
    app.state.openlist_video=OpenListVideo(db,httpx.MockTransport(upstream))
    state['app']=app
    install_openlist_routes(app)
    with TestClient(app,base_url='http://127.0.0.1:8770') as client:
        yield client,state,'/api/library/works/IPX-916/openlist'


def bind(client,base,path='/cloud/IPX-916-U.mp4'):
    response=client.put(base,json={'path':path,'confirmed':True})
    assert response.status_code==200,response.text
    return response.json()['binding']


def test_bind_match_stream_seek_and_resume(cloud,caplog):
    client,state,base=cloud
    caplog.set_level('INFO',logger='httpx')
    assert client.get(base).json()['binding'] is None
    result=client.get(base+'/files',params={'path':'/cloud','q':'IPX-916'}).json()
    assert result['items'][0]['name']=='IPX-916-U.mp4' and result['items'][0]['match']
    assert len(state['requests'])==1
    assert client.put(base,json={'path':'/cloud/IPX-916-U.mp4'}).status_code==428
    record=bind(client,base)
    playback=client.post(base+'/play').json()
    assert playback['url'].startswith(base+'/stream?binding=')
    assert 'private-token' not in str(playback) and 'fixture-secret' not in str(playback)
    for value,length in [('bytes=5000000000-5000000031',32),('bytes=-64',64)]:
        response=client.get(playback['url'],headers={'Range':value})
        assert response.status_code==206 and len(response.content)==length
        assert response.headers['content-range'].endswith('/6000000000')
        assert response.headers['cross-origin-resource-policy']=='same-origin'
        assert response.headers['content-disposition']=='inline'
    assert all(stream.closed for stream in state['streams'])
    assert 'private-token' not in caplog.text
    assert client.post(base+'/progress',json={'binding':record['binding'],'position':46,'duration':120}).is_success
    assert client.post(base+'/play').json()['position']==46
    assert bind(client,base)['position']==46
    assert bind(client,base,'/cloud/another.mp4')['position']==0
    assert client.get(playback['url'],headers={'Range':'bytes=0-0'}).status_code==409


def test_proxy_errors_do_not_follow_external_redirects(cloud):
    client,state,base=cloud
    bind(client,base)
    assert client.put(base,json={'path':'/missing.mp4','confirmed':True}).status_code==404
    playback=client.post(base+'/play').json()
    state['status']=302
    assert client.get(playback['url'],headers={'Range':'bytes=0-0'}).status_code==502
    state['raw']='https://external.invalid/vod'
    count=len(state['requests'])
    assert client.get(playback['url'],headers={'Range':'bytes=0-0'}).status_code==502
    assert len(state['requests'])==count+1
    assert client.get(base,headers={'Sec-Fetch-Site':'cross-site'}).status_code==403
    assert client.get(base,headers={'Origin':'http://127.0.0.1:5244'}).status_code==403
    assert client.delete(base).json()['binding'] is None


@pytest.mark.parametrize('url',['http://evil.invalid/p/file.mp4','http://localhost:9999/p/file.mp4','/p/%2e%2e/app','/d/local.mp4'])
def test_url_allowlist(url):
    with pytest.raises(HTTPException):proxy_url(url)


@pytest.mark.skipif(os.name!='nt',reason='Windows DPAPI')
def test_dpapi_login_restart_renewal_and_deletion(cloud):
    client,state,base=cloud
    config=state['directory']/'openlist.local.json'
    config.write_text('{"token":"fixture-secret","path_password":"other-field"}')
    endpoint='/api/studio/openlist-auth'
    assert client.post(endpoint+'/test').json()['state']=='connected'
    assert not any(req.url.path=='/api/auth/login' for req in state['requests'])
    username='demo-user'
    password='temporary-private-password'
    saved=client.put(endpoint,json={'username':username,'password':password})
    assert saved.json()['credentials_saved'] and saved.json()['state']=='connected'
    encrypted=(state['directory']/'.openlist.dpapi').read_bytes()
    for value in (username,password,'fresh-test-token'):
        assert value.encode() not in encrypted and value not in saved.text
    assert json.loads(config.read_text())=={'token':'fresh-test-token','path_password':'other-field'}
    previous=state['app'].state.openlist_video
    state['app'].state.openlist_video=OpenListVideo(previous.db,previous.transport)
    assert client.post(endpoint+'/test').json()['credentials_saved']
    state['token']='expired-token-replacement'
    length=len(state['requests'])
    assert client.get(base+'/files').is_success
    paths=[req.url.path for req in state['requests'][length:]]
    assert paths==['/api/fs/list','/api/auth/login','/api/me','/api/fs/list']
    assert password not in config.read_text()
    assert client.delete(endpoint).json()['credentials_saved'] is False
    assert json.loads(config.read_text())=={'token':'','path_password':'other-field'}


@pytest.mark.skipif(os.name!='nt',reason='Windows DPAPI')
def test_auth_failures_are_specific_and_bounded(cloud):
    client,state,base=cloud
    endpoint='/api/studio/openlist-auth'
    assert client.put(endpoint,json={'username':'demo','password':'test password'}).is_success
    state['token']='changed';state['bad_password']=True
    before=len(state['requests'])
    fail=client.get(base+'/files')
    assert fail.status_code==401 and '账号或密码' in fail.json()['detail']
    assert client.get(base+'/files').status_code==401
    assert [r.url.path for r in state['requests'][before:]].count('/api/auth/login')==1
    state['bad_password']=False
    assert client.put(endpoint,json={'username':'demo','password':'new test password'}).is_success
    state['always_invalid']=True
    before=len(state['requests'])
    assert client.get(base+'/files').status_code==401
    assert [r.url.path for r in state['requests'][before:]]==['/api/fs/list','/api/auth/login','/api/me','/api/fs/list']
    state['always_invalid']=False;state['sms']=True
    assert '短信验证' in client.put(base,json={'path':'/cloud/IPX-916-U.mp4','confirmed':True}).json()['detail']


@pytest.mark.parametrize(('status','message'),[(403,'重新获取代理地址'),(502,'更新地址后仍未恢复')])
def test_expired_video_url_is_reacquired_once(cloud,status,message):
    client,state,base=cloud
    bind(client,base)
    state['status']=status
    playback=client.post(base+'/play').json()
    before=len(state['requests'])
    response=client.get(playback['url'],headers={'Range':'bytes=0-0'})
    assert response.status_code==status and message in response.json()['detail']
    assert [r.url.path for r in state['requests'][before:]]==[
        '/api/fs/get','/p/cloud/IPX-916-U.mp4','/api/fs/get','/p/cloud/IPX-916-U.mp4']
    failure=client.get(base+'/playback-status',params={'binding':playback['binding'],'session':playback['session']}).json()['error']
    assert failure['status']==status and message in failure['message']


def test_playback_status_reports_actual_bytes_per_session(cloud):
    client, _, base = cloud
    bind(client, base)
    first = client.post(base + '/play').json()
    second = client.post(base + '/play').json()

    def received(playback):
        response = client.get(base + '/playback-status', params={key: playback[key] for key in ('binding', 'session')})
        assert response.status_code == 200
        return (response.json().get('activity') or {}).get('bytes', 0)

    assert received(first) == received(second) == 0
    for start, end, total in ((100, 111, 12), (400, 420, 33)):
        response = client.get(first['url'], headers={'Range': f'bytes={start}-{end}'})
        assert response.status_code == 206
        assert len(response.content) == end - start + 1
        assert received(first) == received(first) == total
        assert received(second) == 0


def test_open_ended_seek_uses_contiguous_bounded_ranges(cloud,monkeypatch):
    client,state,base=cloud
    monkeypatch.setattr('app.openlist_video.SEGMENT_BYTES',16)
    bind(client,base)
    before=len(state['requests'])
    playback=client.post(base+'/play').json()
    assert len(state['requests'])==before
    direct=client.get(playback['url'],headers={'Range':'bytes=5999999960-'})
    assert direct.status_code==206 and direct.content==b'x'*40
    assert [r.headers.get('range') for r in state['requests'][before:]]==[None,'bytes=5999999960-']
    before=len(state['requests'])
    state['reject_open']=True
    response=client.get(playback['url'],headers={'Range':'bytes=5999999960-'})
    assert response.status_code==206 and response.content==b'x'*40
    assert response.headers['content-range']=='bytes 5999999960-5999999999/6000000000'
    assert [r.headers.get('range') for r in state['requests'][before:]]==[
        None,'bytes=5999999960-',None,'bytes=5999999960-',
        'bytes=5999999960-5999999975','bytes=5999999976-5999999991','bytes=5999999992-5999999999']
    assert all(stream.closed for stream in state['streams'])


def test_video_restarts_from_first_undelivered_byte(cloud):
    client,state,base=cloud
    bind(client,base)
    playback=client.post(base+'/play').json()
    state['interrupt_next']=True
    before=len(state['requests'])
    response=client.get(playback['url'],headers={'Range':'bytes=400-407'})
    assert response.status_code==206 and response.content==b'xyzxxxxx'
    assert [r.headers.get('range') for r in state['requests'][before:]]==[None,'bytes=400-407','bytes=403-407']
    assert all(stream.closed for stream in state['streams'])


def test_video_reports_first_byte_timeout_as_an_http_error(cloud):
    client,state,base=cloud
    bind(client,base)
    playback=client.post(base+'/play').json()
    state['missing_first_byte']=True
    response=client.get(playback['url'],headers={'Range':'bytes=400-407'})
    assert response.status_code==504 and '首字节' in response.json()['detail']
    status=client.get(base+'/playback-status',params={'binding':playback['binding'],'session':playback['session']}).json()
    assert status['error']['phase']=='first-byte' and status['activity']['bytes']==0
    assert all(stream.closed for stream in state['streams'])


@pytest.mark.parametrize('same_file',[True,False])
def test_replay_reuses_validated_startup_bytes(cloud,monkeypatch,same_file):
    client,state,base=cloud
    monkeypatch.setattr('app.openlist_video.STARTUP_CACHE_BYTES',16)
    state.update(size=48,etag='"original"')
    bind(client,base)
    def stream():
        play=client.post(base+'/play').json()
        return client.get(play['url'],headers={'Range':'bytes=0-'})
    first=stream()
    assert first.status_code==206 and first.content==b'x'*48
    if not same_file:state['etag']='"updated"'
    before=len(state['requests'])
    replay=stream()
    assert replay.content==first.content
    assert replay.headers['content-range']=='bytes 0-47/48'
    expected=[None,'bytes=16-'] if same_file else [None,'bytes=16-','bytes=0-']
    assert [request.headers.get('range') for request in state['requests'][before:]]==expected


def test_startup_file_persists_and_is_served_after_restart(cloud,monkeypatch):
    client,state,base=cloud
    monkeypatch.setattr('app.openlist_video.STARTUP_CACHE_BYTES',16)
    monkeypatch.setattr('app.openlist_prefetch.TAIL_BYTES',0)
    state.update(size=48,etag='"original"')
    record=bind(client,base)
    original=state['app'].state.openlist_video
    state['app'].state.openlist_video=service=OpenListVideo(original.db,original.transport)
    assert client.post(base+'/prefetch').status_code==202
    target=service.startup_files.location('IPX-916',record['binding'],record['path'])
    for _ in range(100):
        if target.is_file():break
        time.sleep(.02)
    assert service.startup_files.read(target)==('"original"',48,b'x'*16)
    assert state['requests'][-1].headers['range']=='bytes=0-15'
    state['app'].state.openlist_video=OpenListVideo(original.db,original.transport)
    playback=client.post(base+'/play').json()
    response=client.get(playback['url'],headers={'Range':'bytes=0-'})
    assert response.status_code==206 and response.content==b'x'*48
    assert state['requests'][-1].headers['range']=='bytes=16-'
    response=client.get(playback['url'],headers={'Range':'bytes=8-'})
    assert response.status_code==206 and response.content==b'x'*40
    assert response.headers['content-range']=='bytes 8-47/48'
    assert state['requests'][-1].headers['range']=='bytes=16-'


def test_shared_cache_reuses_head_and_tail_and_retains_invalid_versions(cloud,monkeypatch):
    client,state,base=cloud
    monkeypatch.setattr('app.openlist_video.STARTUP_CACHE_BYTES',16)
    monkeypatch.setattr('app.openlist_prefetch.CHUNK_BYTES',8)
    monkeypatch.setattr('app.openlist_prefetch.TAIL_BYTES',8)
    state.update(size=80,etag='"original"')
    record=bind(client,base)
    original=state['app'].state.openlist_video
    state['app'].state.openlist_video=service=OpenListVideo(original.db,original.transport)
    from app.detail_cache import DetailCache
    from app.library_routes import install_library_routes
    app=state['app']
    app.state.settings=SimpleNamespace(get=lambda:SimpleNamespace(download_images=False,auto_confirm_rules=False))
    app.state.samples=SimpleNamespace(deleting=set())
    app.state.multi_source=SimpleNamespace(summaries=SimpleNamespace(ensure=lambda *args,**kwargs:None))
    async def local_details(*args,**kwargs):
        return {'changed':[]}
    app.state.quality_enrichment=SimpleNamespace(work_locks={},enrich_one=local_details,
        quality=SimpleNamespace(assess=lambda code:{}),needs=lambda report,fields:{'duration'})
    app.state.detail_cache=DetailCache(app.state)
    install_library_routes(app)
    assert client.post('/api/library/works/IPX-916/detail-cache').status_code==202
    target=service.startup_files.location('IPX-916',record['binding'],record['path'])
    tail=target.with_suffix('.tail')
    for _ in range(150):
        if tail.is_file():break
        time.sleep(.02)
    assert service.startup_files.read(target)==('"original"',80,b'x'*16)
    assert service.startup_files.read(tail)==('"original"',80,b'x'*8)
    assert [r.headers['range'] for r in state['requests'] if 'range' in r.headers]==['bytes=0-7','bytes=8-15','bytes=72-79']

    # A new process and either frontend use the same relay.
    state['app'].state.openlist_video=OpenListVideo(original.db,original.transport)
    playback=client.post(base+'/play').json()
    for selection,size,remote in [('bytes=1-6',6,'bytes=0-0'),('bytes=74-',6,'bytes=0-0'),
                                  ('bytes=68-',12,'bytes=68-71'),('bytes=0-',80,'bytes=16-71')]:
        before=len(state['requests'])
        response=client.get(playback['url'],headers={'Range':selection})
        assert response.status_code==206 and len(response.content)==size
        ranges=[r for r in state['requests'][before:] if 'range' in r.headers]
        assert [r.headers['range'] for r in ranges]==[remote]
        if remote=='bytes=0-0':assert ranges[0].method=='HEAD'

    state['etag']='"changed"'
    response=client.get(playback['url'],headers={'Range':'bytes=0-7'})
    assert response.status_code==206
    assert not target.exists() and not tail.exists()
    cache='/api/studio/openlist-cache'
    stats=client.get(cache).json()
    assert stats['count']==1 and stats['bytes']==stats['stale_bytes']>24
    assert client.delete(cache).status_code==428
    assert client.delete(cache,params={'confirmed':'true','code':'IPX-916','cache_id':target.stem}).json()=={'removed':2}
    assert client.get(cache).json()['count']==0
    assert client.get(base).json()['binding']['binding']==record['binding']


def test_startup_cache_continues_existing_prefix_without_downloading_again(cloud,monkeypatch):
    client,state,base=cloud
    monkeypatch.setattr('app.openlist_video.STARTUP_CACHE_BYTES',16)
    monkeypatch.setattr('app.openlist_prefetch.TAIL_BYTES',0)
    state.update(size=80,etag='"stable"')
    record=bind(client,base)
    original=state['app'].state.openlist_video
    state['app'].state.openlist_video=service=OpenListVideo(original.db,original.transport)
    files=service.startup_files
    head=files.location('IPX-916',record['binding'],record['path'])
    assert files.save('IPX-916',record,head,'"stable"',80,b'x'*8)
    assert client.post(base+'/prefetch').is_success
    for _ in range(150):
        if files.inspect(head)[-1]==16:break
        time.sleep(.02)
    assert files.read(head)==('"stable"',80,b'x'*16)
    assert [r.headers['range'] for r in state['requests'] if 'range' in r.headers]==['bytes=8-15']
    assert client.delete('/api/studio/openlist-cache?confirmed=true').json()=={'removed':1}
    assert not head.exists()


def test_directory_lookup_with_unavailable_index(cloud):
    client,state,base=cloud
    state['index_unavailable']=True
    state['directory_pages']={
        1:[{'name':'subdir','is_dir':True},{'name':'other.mp4'},{'name':'IPX-916.txt'}],
        2:[{'name':'IPX-916-U.MP4'}],
    }
    query={'path':'/cloud','q':'ipx916'}
    result=client.get(base+'/files',params=query)
    assert result.status_code==503 and '索引不可用' in result.json()['detail']
    query['directory_only']=True
    first=client.get(base+'/files',params=query).json()
    assert first['next'] and first['items'][0]['directory'] and len(first['items'])==1
    second=client.get(base+'/files',params={**query,'page':2,'refresh':True}).json()
    assert not second['next'] and second['items'][0]['path']=='/cloud/IPX-916-U.MP4'
    assert json.loads(state['requests'][-1].content)['refresh'] is True
    assert [r.url.path for r in state['requests']]==['/api/fs/search','/api/fs/list','/api/fs/list']


@pytest.mark.parametrize(('filename','expected'),[
    ('IPX-916-U.mp4',['IPX-916']),
    ('[1080p]_star749.MP4',['STAR-749']),
    ('MIDV_011 - FHD1080.mkv',['MIDV-011']),
    ('22.1.4MIDV-024-U.mp4',['MIDV-024']),
    ('2022-01-04MIDV024.mp4',['MIDV-024']),
    ('22.13.4MIDV-024-U.mp4',[]),
    ('22.1.4MIDV-024 STAR-749.mp4',['MIDV-024','STAR-749']),
    ('FC2-PPV-1278869.mp4',['FC2-PPV-1278869']),
    ('[4K] fc2ppv1278869-CD1.avi',['FC2-PPV-1278869']),
    ('IPX-916 and STAR-749.mp4',['IPX-916','STAR-749']),
])
def test_scan_extracts_codes(filename,expected):
    assert code_keys(os.path.splitext(filename)[0])==expected


@pytest.mark.parametrize(('name','expected'),[
    ('aMIDV024abc.mp4','MIDV-024'),
    ('prefix22.1.4MIDV-024suffix.mkv','MIDV-024'),
    ('22.13.4MIDV024.mp4','MIDV-024'),
    ('XXＭＩＤＶ＿０２４extra.mp4','MIDV-024'),
    ('extraMIDV0249part.mp4','MIDV-0249'),
    ('extraMIDV0248part.mp4','MIDV-024'),
    ('STAR749MIDV024.mp4','STAR-749'),
    ('someFC2PPV1278869file.avi','FC2-PPV-1278869'),
    ('prefixMIDV-042.mp4',None),
    ('prefixMIDV-24.mp4',None),
])
def test_scan_matches_literal_known_code_anywhere(name,expected):
    works={code:[code] for code in ('MIDV-024','MIDV-0249','STAR-749','FC2-PPV-1278869')}
    assert match_file(name,works)[1]==expected


def wait_scan(client,route):
    for _ in range(100):
        task=client.get(route+'/task').json()['task']
        if task['state'] in {'completed','partial','cancelled'}:
            return task
        time.sleep(.02)
    pytest.fail('scan did not finish')


def test_recursive_scan_matches_multiple_files_and_updates_moved_files(cloud,monkeypatch):
    client,state,base=cloud
    monkeypatch.setattr('app.openlist_scan.REQUEST_INTERVAL',0)
    monkeypatch.setattr('app.openlist_scan.PAGE_SIZE',2)
    with state['app'].state.db.connect() as con:
        for code in ('STAR-749','MIDV-011','FC2-PPV-1278869'):
            con.execute("INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at) VALUES(?,?, '',datetime('now'),datetime('now'))",(code,code))
    bind(client,base,'/manual/IPX-916.mp4')
    catalog='/api/studio/openlist-scan'
    state['scan_tree']={
        '/cloud':[{'name':'sub','is_dir':True},{'name':'IPX-916-U.mp4','id':'IPX1','size':100,'modified':'2025-01-01'},
                  {'name':'STAR-749.mp4','id':'STAR1','size':200},{'name':'clip.mkv'},{'name':'ZZZ-999.avi'}],
        '/cloud/sub':[{'name':'IPX-916-4K.mkv','modified':'2026-01-01'},{'name':'FC2-PPV-1278869.mp4','id':'FC2A'},
                      {'name':'IPX-916 STAR-749.avi'}],
    }
    before=len(state['requests'])
    assert client.post(catalog+'/task',json={'path':'/cloud','mode':'full'}).is_success
    first=wait_scan(client,catalog)
    assert first['state']=='completed' and first['files']==7 and first['pages']==5
    assert {req.url.path for req in state['requests'][before:]}=={'/api/fs/list'}
    report=client.get(catalog+'/results').json()
    assert report['counts']=={'matched':5,'pending':1,'unmatched':1}
    assert len(client.get(base).json()['videos'])==4
    assert client.get(base).json()['binding']['source']=='manual'
    automatic=client.get(base).json()['videos'][1:]
    assert [item['path'] for item in automatic]==[
        '/cloud/IPX-916-U.mp4','/cloud/sub/IPX-916-4K.mkv','/cloud/sub/IPX-916 STAR-749.avi']
    picked=next(item for item in report['items'] if item['path'].endswith('clip.mkv'))
    assert client.post(catalog+'/results/'+picked['id'],json={'code':'MIDV-011'}).is_success
    for code in ('IPX-916','STAR-749','FC2-PPV-1278869'):
        work=f'/api/library/works/{code}/openlist'
        item=next(item for item in client.get(work).json()['videos'] if item['source']=='automatic')
        state['raw']='http://127.0.0.1:5244/p'+item['path']+'?sign=private-token'
        play=client.post(work+'/play',params={'binding':item['binding']}).json()
        assert play['path']==item['path'] and 'private-token' not in str(play)
        response=client.get(play['url'],headers={'Range':'bytes=400-407'})
        assert response.status_code==206 and len(response.content)==8
        assert client.post(work+'/progress',json={'binding':item['binding'],'position':37,'duration':100}).is_success
    star=next(item for item in report['items'] if item['code']=='STAR-749')
    state['scan_tree']['/cloud'][2]={'name':'STAR-749-Renamed.mp4','id':'STAR1','size':200}
    state['scan_tree']['/cloud/sub'].pop(1)
    del state['scan_tree']['/cloud/sub']
    assert client.post(catalog+'/task',json={'path':'/cloud','mode':'incremental'}).is_success
    partial=wait_scan(client,catalog)
    assert partial['state']=='partial' and partial['error_count']==1 and partial['missing']==0
    state['scan_tree']['/cloud/sub']=[]
    assert client.post(catalog+'/task/retry').is_success
    final=wait_scan(client,catalog)
    assert final['state']=='completed' and final['missing']==3
    new=client.get(catalog+'/results').json()
    renamed=next(item for item in new['items'] if item['code']=='STAR-749')
    assert renamed['id']==star['id'] and renamed['path'].endswith('Renamed.mp4')
    assert new['counts']['missing']==3
    assert client.get('/api/library/works/STAR-749/openlist').json()['binding']['position']==37
    assert client.get('/api/library/works/MIDV-011/openlist').json()['binding']['source']=='confirmed'
    assert client.delete(base).json()['binding']['path']=='/cloud/IPX-916-U.mp4'
    assert client.post(base+'/play').json()['path']=='/cloud/IPX-916-U.mp4'


def test_scan_pause_resume_cancel_are_nonblocking(cloud,monkeypatch):
    client,state,_=cloud
    monkeypatch.setattr('app.openlist_scan.REQUEST_INTERVAL',30)
    catalog='/api/studio/openlist-scan'
    state['scan_tree']={'/cloud':[{'name':'sub','is_dir':True}],'/cloud/sub':[]}
    assert client.post(catalog+'/task',json={'path':'/cloud','mode':'full'}).is_success
    assert client.post(catalog+'/task/pause').json()['state']=='paused'
    assert client.post(catalog+'/task/resume').json()['state']=='running'
    assert client.post(catalog+'/task/cancel').json()['state']=='cancelled'
    assert wait_scan(client,catalog)['state']=='cancelled'
    assert all(req.url.path=='/api/fs/list' for req in state['requests'])


def test_default_cloud_directory_persists_without_scanning(cloud):
    client,state,base=cloud
    settings='/api/studio/openlist-scan/directory'
    assert client.get(settings).json()=={'directory':None}
    assert client.post(settings,json={'path':'/迅雷云盘//影片/'}).json()=={'directory':'/迅雷云盘/影片'}
    assert client.post(settings,json={'path':'/../outside'}).status_code==422
    service=state['app'].state.openlist_video
    state['app'].state.openlist_video=OpenListVideo(service.db,service.transport)
    assert client.get(settings).json()=={'directory':'/迅雷云盘/影片'}
    assert client.get(base).json()['default_directory']=='/迅雷云盘/影片'
    assert state['requests']==[]


def test_unbound_results_use_local_works_and_exclude_available_bindings(cloud,monkeypatch):
    client,state,base=cloud
    monkeypatch.setattr('app.openlist_scan.REQUEST_INTERVAL',0)
    scan='/api/studio/openlist-scan'
    with state['app'].state.db.connect() as con:
        for code in ('STAR-749','MIDV-011','ABF-353'):
            con.execute("INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at) VALUES(?,?, '',datetime('now'),datetime('now'))",
                        (code,'作品示例 '+code))
    bind(client,base)
    state['scan_tree']={'/cloud':[{'name':'STAR-749.mp4'},{'name':'ABF-353.mp4'},{'name':'unknown.mp4'}]}
    assert client.post(scan+'/task',json={'path':'/cloud','mode':'full'}).is_success
    assert wait_scan(client,scan)['state']=='completed'
    before=len(state['requests'])
    result=client.get(scan+'/unbound-works').json()
    assert result['total']==1 and [item['code'] for item in result['items']]==['MIDV-011']
    assert all('path' not in item for item in result['items'])
    assert client.get(scan+'/unbound-works',params={'q':'示例'}).json()==result
    assert client.get(scan+'/unbound-works',params={'q':'unknown'}).json()['total']==0
    assert len(state['requests'])==before
    state['scan_tree']['/cloud'].pop(1)
    assert client.post(scan+'/task',json={'path':'/cloud','mode':'incremental'}).is_success
    assert wait_scan(client,scan)['missing']==1
    assert [item['code'] for item in client.get(scan+'/unbound-works').json()['items']]==['ABF-353','MIDV-011']
    scoped=client.get(scan+'/unbound-works',params={'path':'/cloud'}).json()
    assert [item['code'] for item in scoped['items']]==['ABF-353']
    assert client.get(scan+'/unbound-works',params={'path':'/cloud-other'}).json()['total']==0


def test_scan_sync_refreshes_cached_directory_and_repairs_date_prefixed_binding(cloud,monkeypatch):
    client,state,_=cloud
    monkeypatch.setattr('app.openlist_scan.REQUEST_INTERVAL',0)
    scan='/api/studio/openlist-scan'
    filename='22.1.4MIDV-024-U.mp4'
    with state['app'].state.db.connect() as con:
        con.execute("""INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at)
            VALUES('MIDV-024','Test','',datetime('now'),datetime('now'))""")
        con.execute("""INSERT INTO openlist_scan_files(id,path,parent,match_state,candidates,reason,seen_run)
            VALUES('existing',?,'/cloud','pending','[]','未识别番号','previous')""",('/cloud/'+filename,))
    state['scan_tree']={'/cloud':[{'name':filename}]}
    assert client.get(scan+'/unbound-works',params={'q':'MIDV-024'}).json()['total']==1
    request=client.post(scan+'/task',json={'path':'/cloud'})
    assert request.is_success and request.json()['mode']=='sync'
    assert wait_scan(client,scan)['state']=='completed'
    assert state['requests'][-1].url.path=='/api/fs/list'
    assert json.loads(state['requests'][-1].content)['refresh'] is True
    result=client.get('/api/library/works/MIDV-024/openlist').json()['binding']
    assert result['path']=='/cloud/'+filename and result['source']=='automatic' and result['binding']=='existing'
    assert client.get(scan+'/unbound-works',params={'q':'MIDV-024'}).json()['total']==0
