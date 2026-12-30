from datetime import date
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi.responses import JSONResponse
from PIL import Image

from app.actor_center import ActorCenter
from app.cinema import install_routes, install_schema, universe_edges
from app.database import Database
from app.library_routes import install_library_routes
from app.metadata_migration import install as install_metadata
from app.models import Work
from app.openlist_video import OpenListVideo, install_schema as install_openlist
from app.samples import SampleGallery, install as install_samples
from app.studio_common import StudioError
from app.summaries import install as install_summaries


@pytest.fixture
def capsule(tmp_path):
    db = Database(tmp_path / 'library.sqlite3')
    install_openlist(db, lambda _: None)
    install_schema(db, lambda _: None)
    install_metadata(db, SimpleNamespace(snapshot=lambda _: None))
    install_summaries(db, lambda _: None)
    install_samples(db, lambda _: None)
    app = FastAPI()
    app.state.db = db
    app.state.samples = SampleGallery(db, None, None)
    app.add_exception_handler(StudioError, lambda _, error: JSONResponse({'detail':str(error)},status_code=error.status))
    install_library_routes(app)
    install_routes(app)
    from app.time_theater import install_routes as install_theater
    install_theater(app)
    with TestClient(app, base_url='http://127.0.0.1') as client:
        yield db, client, '/api/cinema/time-capsule'


def test_epoch_routes_keep_sky_assets_out_of_epoch_landing_and_stage(capsule):
    _, client, _ = capsule
    stage = client.get('/center/cinema')
    epoch = client.get('/center/epoch')
    sky = client.get('/center/epoch/sky')
    assert all(page.is_success for page in (stage, epoch, sky))
    assert 'cinema-panorama.js' not in stage.text
    assert 'cinema-universe-open' not in stage.text
    assert 'cinema-panorama.js' not in epoch.text
    assert 'href="/center/epoch/sky"' in epoch.text and 'href="/center/epoch/theater"' in epoch.text
    theater = client.get('/center/epoch/theater')
    assert theater.status_code == 200 and 'time-theater.mjs' in theater.text
    assert client.get('/center/epoch/city', follow_redirects=False).headers['location'] == '/center/epoch/theater'
    assert 'cinema-panorama.js' in sky.text and 'epoch-sky.js' in sky.text
    assert 'href="/center/epoch"' in sky.text


def test_time_capsule_exact_bilingual_and_ranked(capsule):
    db, client, url = capsule
    featured, followed, other = [db.ensure_actor(name)['id'] for name in ('展厅演员', '关注演员', '其他演员')]
    codes = ('TC-001', 'TC-002', 'TC-003', 'TC-004', 'TC-005', 'TC-006', 'TC-007')
    for code, actor in zip(codes, (other, other, other, other, followed, featured, other)):
        db.upsert(actor, Work(code, '原題', '', '', release_date='2021-11-26', detail_complete=True,
                              studio='Test Studio', publisher='Test Label'), None)
    db.upsert(other, Work('TC-008', '今年', '', '', release_date='2026-11-26'), None)
    db.upsert(other, Work('TC-009', '邻近', '', '', release_date='2025-11-25'), None)
    db.upsert(other, Work('TC-010', '本月', '', '', release_date='2025-11-02'), None)
    client.put('/api/studio/cinema/shelf', json={'actor_ids': [featured]})
    db.save_titles('TC-006', '中文译名', '日本語の原題', '原題')
    db.save_image('TC-003', 'cover', '', cache_key='1'*64, mime='image/jpeg')
    buffer = BytesIO()
    Image.new('RGB',(640,480),'#304941').save(buffer,'PNG')
    image = buffer.getvalue()
    digest = sha256(image).hexdigest()
    cache = client.app.state.samples.root/'TC-006'
    cache.mkdir()
    (cache/(digest+'.img')).write_bytes(image)
    with db.connect() as con:
        con.execute('INSERT INTO actor_profiles(actor_id,followed) VALUES(?,1)', (followed,))
        con.execute("UPDATE works SET favorite=1 WHERE code IN ('TC-001','TC-002','TC-003')")
        con.execute("INSERT INTO work_preferences(code,rating,updated_at) VALUES('TC-007',9,'2026-10-01')")
        con.execute("UPDATE work_preferences SET watch_state='watched' WHERE code='TC-007'")
        con.execute("UPDATE works SET summary_zh=?,summary_ja=? WHERE code='TC-006'",
                    ('归档的中文简介。','作品のあらすじ。'))
        con.execute("""INSERT INTO work_samples(code,position,url,source,referer,state,cache_name,mime,width,height,sha256)
                VALUES('TC-006',0,'https://example.invalid/image','fixture','','complete',?,'image/png',640,480,?)""",
                    (digest+'.img',digest))
        con.executemany('INSERT INTO openlist_videos(code,path,binding) VALUES(?,?,?)', [
            ('TC-002', '/fixture/2.mp4', '2'*32), ('TC-003', '/fixture/3.mp4', '3'*32),
        ])
    data = client.get(url, params={'date': '2026-11-26'}).json()
    assert data['date'] == '2026-11-26'
    assert data['exact_count'] == len(data['exact']) == 7
    assert data['history_count'] == 2
    assert [(item['code'],item['match_kind']) for item in data['history']] == [
        ('TC-009','nearby_day'),('TC-010','same_month')]
    assert next(work for work in data['exact'] if work['code']=='TC-007')['watched']
    items = data['items']
    assert [item['code'] for item in items] == ['TC-005','TC-006','TC-003','TC-002','TC-001','TC-007']
    assert all(item['years_ago'] == 5 and item['match_kind'] == 'exact_day' for item in items)
    item = items[1]
    assert (item['title_zh'], item['title_ja'], item['label'], item['studio']) == (
        '中文译名','日本語の原題','Test Label','Test Studio',
    )
    assert item['actors'][0]['id'] == featured and item['release_date'] == '2021-11-26'
    assert item['cover_url'] == '/api/works/TC-006/image?local_only=true'
    assert not item['playable'] and items[2]['playable'] and items[2]['video']['binding'] == '3'*32
    assert items[2]['has_cached_cover']
    assert (item['summary_zh'],item['summary_ja']) == ('归档的中文简介。','作品のあらすじ。')
    sample_url = item['samples'][0]['image_url']
    assert client.get(sample_url).content == image
    (cache/(digest+'.img')).unlink()
    assert client.get(sample_url).status_code == 404
    assert client.get('/api/studio/cinema/time-capsule',params={'date':'2026-11-26'}).json() == data


def test_time_capsule_fallback_cross_year_and_leap_day(capsule):
    db, client, url = capsule
    actor = db.ensure_actor('边界案例')['id']
    for index, released in enumerate(('2023-12-30','2024-01-02','2026-01-02','2024-02-29',
                                      '2023-02-29','2024-01-18','2024-02-26'), 1):
        db.upsert(actor, Work(f'DATE-{index:03}', '作品', '', '', release_date=released), None)
    def matches(on):
        return [(item['code'], item['match_kind'], item['years_ago'])
                for item in client.get(url, params={'date': on}).json()['items']]
    assert matches('2026-01-01') == [('DATE-002','nearby_day',2), ('DATE-001','nearby_day',3)]
    assert matches('2026-01-10') == [('DATE-006','same_month',2), ('DATE-002','same_month',2)]
    assert matches('2028-02-29') == [('DATE-004','exact_day',4)]
    assert matches('2028-03-01') == [('DATE-004','nearby_day',4)]
    assert matches('2026-03-01') == [('DATE-007','nearby_day',2)]
    assert client.get(url, params={'date': '2026-02-29'}).status_code == 422


def test_time_capsule_empty_and_invalid_local_dates(capsule):
    db, client, url = capsule
    assert client.get(url).json() == {'date': date.today().isoformat(), 'items': [], 'exact': [], 'history': [],
                                      'exact_count': 0, 'history_count': 0}
    actor = db.ensure_actor('无有效发行日')['id']
    for index, released in enumerate(('', '2022-11', '2023-11-31', '2026-11-26', '2027-11-26'), 1):
        db.upsert(actor, Work(f'BAD-{index:03}', '作品', '', '', release_date=released), None)
    assert client.get(url, params={'date': '2026-11-26'}).json()['items'] == []


def test_universe_cross_prefix_labels_and_local_prefix_neighbors(tmp_path):
    db = Database(tmp_path / 'library.sqlite3')
    left, right, other, mixed, single = [db.ensure_actor(name)['id'] for name in ('甲', '乙', '丙', '丁', '戊')]
    for actor, prefix, studio, publisher, start, count in [
        (left, 'STARS', '测试制作', 'SOD star', 1, 3),
        (right, 'START', '测试制作', 'ＳＯＤ　ＳＴＡＲ', 1, 3),
        (other, 'START', '其他制作', 'SOD star', 4, 1),
        (other, 'OTHER', '测试制作', '其他厂牌', 1, 3),
        (mixed, 'START', '', '', 5, 2),
        (mixed, 'OTHER', '', '', 4, 20),
        (single, 'STARS', '测试制作', 'SOD star', 4, 1),
    ]:
        for number in range(start, start+count):
            db.upsert(actor, Work(f'{prefix}-{number:03}', '样本', '', '', detail_complete=True,
                                  studio=studio, publisher=publisher), None)
    install_schema(db, lambda _: None)
    with db.connect() as con:
        edges = {(edge['a'], edge['b']): edge for edge in universe_edges(con, {left,right,other,mixed,single})}
    assert edges[left,right]['label_affinity'] > 0
    assert edges[left,right]['similarity'] == edges[left,right]['shared'] == 0
    assert (left,other) not in edges
    assert edges[right,mixed]['prefix_affinity'] > edges[right,mixed]['similarity']
    assert edges[left,single]['label_affinity'] == 0


def test_cinema_reuses_library_shelf_and_file_progress(tmp_path):
    db = Database(tmp_path / 'library.sqlite3')
    install_openlist(db, lambda reason: None)
    first = db.ensure_actor('海边演员')
    second = db.ensure_actor('山中演员')
    db.upsert(first['id'], Work('IPX-916', '测试作品', '', '', release_date='2025-01-01', series='Test Series'), None)
    db.upsert(second['id'], Work('QA-002', '待关联作品', '', '', series='Test Series'), None)
    migrations = []
    install_schema(db, migrations.append)
    install_schema(db, migrations.append)
    assert migrations == ['before-cinema-v1']
    primary, alternate = '1' * 32, '2' * 32
    with db.connect() as con:
        con.execute('INSERT INTO openlist_videos(code,path,binding) VALUES(?,?,?)',
                    ('IPX-916', '/drive/IPX-916.mp4', primary))
        con.execute("""INSERT INTO openlist_scan_files
            (id,path,parent,code,match_state,candidates,reason,seen_run,size)
            VALUES(?,?,?,?,?,?,?,?,?)""",
                    (alternate,'/drive/alternate.mp4','/drive','IPX-916','matched','[]','','fixture',200))
    app = FastAPI()
    app.state.db = db
    app.state.actor_center = ActorCenter(db, None, None, None)
    app.state.catalog = SimpleNamespace(require_code=lambda code: code.upper())
    app.state.openlist_video = OpenListVideo(db)
    install_routes(app)
    with TestClient(app, base_url='http://127.0.0.1') as client:
        base = '/api/studio/cinema'
        actors = client.get(base+'/actors').json()['items']
        assert {item['id']:item['playable_count'] for item in actors} == {first['id']:1,second['id']:0}
        assert client.get(base+'/actors',params={'kind':'empty'}).json()['items'][0]['id'] == second['id']
        order = [second['id'],first['id']]
        client.put(base+'/shelf',json={'actor_ids':[*order,first['id'],999]})
        assert [item['id'] for item in client.get(base+'/shelf').json()] == order
        outside = {'outside_shelf': True, 'page': 2}
        assert client.get(base+'/actors', params=outside).json() == {
            'items': [], 'page': 1, 'page_size': 30, 'total': 0,
        }
        client.put(base+'/shelf', json={'actor_ids': [first['id']]})
        library = client.get(base+'/actors', params=outside).json()
        assert library['page'] == library['total'] == 1
        assert [item['id'] for item in library['items']] == [second['id']]
        assert client.get(base+'/search',params={'q':'ipx916'}).json()['works'][0]['code'] == 'IPX-916'
        assert client.get(base+'/search',params={'q':'山中'}).json()['actors'][0]['id'] == second['id']
        assert client.get(base+'/search',params={'q':'Series'}).json()['series']==[
            {'value':'Test Series','label':'Test Series','count':2},
        ]
        series=client.get(base+'/series',params={'series':'Test Series'}).json()['items']
        assert [(item['code'],bool(item['video'])) for item in series]==[('IPX-916',True),('QA-002',False)]
        for theme in ('recent','unwatched','random'):
            items=client.get(base+'/screenings',params={'theme':theme}).json()['items']
            assert [item['code'] for item in items]==['IPX-916']
        assert client.get(base+'/screenings?theme=rated').json()['items']==[]
        with db.connect() as con:
            con.execute("INSERT INTO work_preferences(code,rating,watch_state,updated_at) VALUES('IPX-916',9,'want','2026-10-01')")
            con.execute("UPDATE works SET favorite=1 WHERE code='IPX-916'")
        rated=client.get(base+'/screenings?theme=rated').json()['items'][0]
        assert rated['preference']=={'rating':9,'favorite':True}
        sources = base+'/works/IPX-916/sources'
        assert client.get(sources).json()['preferred'] == primary
        progress = base+'/works/IPX-916/progress'
        assert client.post(progress,json={'binding':alternate,'position':12,'duration':20}).json()['position'] == 12
        data = client.get(sources).json()
        assert data['preferred'] == alternate
        assert data['items'][0]['position'] == 0
        assert data['items'][1]['position'] == 12 and data['items'][1]['name'] == 'alternate.mp4'
        assert '/drive/' not in str(data)
        result = client.post(progress,json={'binding':alternate,'position':20,'duration':20,'completed':True}).json()
        assert result['completed'] and result['position'] == 0
        timeline = client.get(base+f"/actors/{first['id']}/timeline").json()['items']
        assert timeline[0]['video']['completed']
        assert client.get(base+'/screenings?theme=unwatched').json()['items']==[]
        assert client.get(base+f"/actors/{second['id']}/timeline").json()['items'][0]['video'] is None
        assert client.post(progress,json={'binding':'3'*32,'position':1,'duration':20}).status_code == 409
        assert client.get(base+'/actors',headers={'Sec-Fetch-Site':'cross-site'}).status_code == 403


def test_universe_uses_all_active_actors_and_exact_work_associations(tmp_path):
    db = Database(tmp_path / 'library.sqlite3')
    install_openlist(db, lambda _: None)
    first, second, third, unrelated, recycled = [
        db.ensure_actor(name)['id'] for name in ('海边甲', '山中乙', '城中丙', '海边乙', '已删除')
    ]
    joint = Work('TEST-001', '三人合作', '', '', release_date='2024-03-12',studio='Fixture Studio')
    db.upsert(first, joint, None)
    db.upsert(second, joint, None)
    db.upsert(third, joint, None)
    db.upsert(recycled, joint, None)
    db.upsert(unrelated, Work('TEST-002', '独立作品', '', '',studio='Fixture Studio'), None)
    install_schema(db, lambda _: None)
    with db.connect() as con:
        con.execute("UPDATE actors SET deleted_at='2025-02-01' WHERE id=?", (recycled,))
    app = FastAPI()
    app.state.db = db
    app.state.actor_center = ActorCenter(db, None, None, None)
    install_routes(app)
    with TestClient(app, base_url='http://127.0.0.1') as client:
        base = '/api/studio/cinema'
        client.put(base+'/shelf', json={'actor_ids': [second]})
        assert [(item['id'], item['shelf'], item['work_count']) for item in
                client.get(base+'/universe').json()['actors']] == [
            (first, False, 1), (second, True, 1), (third, False, 1), (unrelated, False, 1),
        ]
        assert client.get(base+f'/universe/{first}/relations').json() == {
            'shared': [{'code': 'TEST-001', 'actors': [
                {'id': second, 'name': '山中乙'}, {'id': third, 'name': '城中丙'},
            ]}],
        }
        assert client.get(base+f'/universe/{unrelated}/relations').json() == {'shared': []}
        assert client.get(base+f'/universe/{recycled}/relations').status_code == 404
        common=client.get(base+'/universe/insights',params={'left':first,'right':second}).json()
        assert common['shared_count']==1 and common['works'][0]['code']=='TEST-001'
        assert common['prefixes']==[{'name':'TEST','counts':[1,1]}]
        affinity=client.get(base+'/universe/insights',params={'left':first,'right':unrelated}).json()
        assert affinity['prefixes']==common['prefixes'] and affinity['shared_count']==0
        assert affinity['makers']==[{'name':'Fixture Studio','counts':[1,1]}]
        assert client.get(base+'/universe/insights',params={'left':first,'right':recycled}).status_code==404
        timeline=client.get(base+f'/actors/{first}/timeline').json()['items']
        assert [[actor['id'] for actor in item['coactors']] for item in timeline]==[[second,third]]
        graph=client.get(base+'/universe').json()
        assert next(item['active_year'] for item in graph['actors'] if item['id']==first)==2024
        layout={'key':graph['layout_key'],'positions':[{'id':first,'x':10,'y':20,'z':35}],'centers':[]}
        assert client.put(base+'/universe/layout',json=layout).json()=={'saved':True}
        assert client.get(base+'/universe').json()['layout']==layout
        assert client.put(base+'/universe/layout',json={**layout,'positions':layout['positions']*2}).status_code==422


def test_universe_local_region_density_activity_and_parking_fingerprints(tmp_path):
    from app.manufacturer_regions import ManufacturerRegions, RegionChange

    db = Database(tmp_path / 'library.sqlite3')
    install_openlist(db, lambda _: None)
    left, right, guest = [db.ensure_actor(name)['id'] for name in ('甲', '乙', '丙')]
    for actor, prefix, studio, years in ((left, 'AAA', 'Maker A', (2008, 2016, 2024)),
                                       (right, 'BBB', 'Maker B', (2017, 2020, 2023))):
        for index, year in enumerate(years, 1):
            db.upsert(actor, Work(f'{prefix}-{index:03}', '本地作品', '', '', studio=studio,
                                  release_date=f'{year}-03-12'), None)
    db.upsert(guest, Work('AAA-001', '共享收录作品', '', '', studio='Maker A', release_date='2008-03-12'), None)
    for actor in (left, right, guest):
        db.upsert(actor, Work('JOINT-001', '共演作品', '', '', release_date='2025-07-21'), None)
    install_schema(db, lambda _: None)
    mappings=ManufacturerRegions(db)
    rows={str(i):{'id':i,'name':f'Maker {letter}','name_en':f'Maker {letter}','tier':'large',
                  'works':50000,'labels':[],'prefixes':[[prefix,1000]]}
          for i,letter,prefix in [(1,'A','AAA'),(2,'B','BBB')]}
    mappings.save(mappings.analysis,{'version':1,'items':rows})
    app=FastAPI()
    app.state.db=db
    install_routes(app)
    with TestClient(app,base_url='http://127.0.0.1') as client:
        url='/api/studio/cinema/universe'
        graph=client.get(url).json()
        actors={actor['id']:actor for actor in graph['actors']}
        assert actors[left]['active_year']==2016
        assert actors[right]['active_year']==2020
        assert graph['regions']['m1']['local_actor_count']==2
        assert graph['regions']['m1']['local_work_count']==3
        assert graph['regions']['m2']['local_actor_count']==1
        assert graph['region_edges']==[{'a':'m1','b':'m2','shared':1}]
        free=client.get(url,params={'parking':'free'}).json()
        assert free['layout_key']!=graph['layout_key']
        saved={'key':free['layout_key'],'positions':[{'id':left,'x':0,'y':0,'z':0}],'centers':[]}
        assert client.put(url+'/layout?parking=free',json=saved).json()=={'saved':True}
        assert client.get(url).json()['layout'] is None
        assert client.get(url+'?parking=free').json()['layout']==saved
        mappings.change_region(RegionChange(action='rename',ids=[1],name='My Custom Galaxy'))
        renamed=client.get(url).json()
        assert renamed['regions']['m1']['name']=='My Custom Galaxy'
        assert renamed['layout_key']==graph['layout_key']
        mappings.change_region(RegionChange(action='move',ids=[2],target=1))
        moved=client.get(url).json()
        assert list(moved['regions'])==['m1']
        assert moved['regions']['m1']['local_work_count']==6 and not moved['region_edges']
        assert moved['layout_key']!=graph['layout_key']
        assert client.get('/api/studio/cinema/search?'+ 'q=Maker+B').json()['regions']==[{'id':'m1','name':'My Custom Galaxy'}]
        with db.connect() as con:
            con.execute('INSERT INTO openlist_videos(code,path,binding) VALUES(?,?,?)',
                        ('BBB-001','/drive/BBB-001.mp4','8'*32))
        slate=client.get('/api/studio/cinema/shelf/preset',params={'theme':'region','region':'m1','curation':True}).json()
        assert slate['actors'][0]['id']==right
