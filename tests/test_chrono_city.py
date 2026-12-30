from types import SimpleNamespace
from contextlib import closing
import sqlite3

from app.chrono_city import ChronoCity, identity, year_of
from app.database import Database


def fixture_city(tmp_path):
    raw=tmp_path/'r18.db'
    with closing(sqlite3.connect(raw)) as con:
        con.executescript("""
            CREATE TABLE derived_maker(id PRIMARY KEY,name_en,name_ja);
            INSERT INTO derived_maker VALUES (11,'Silver Works','銀'),(12,'Harbour Studio','港');
            CREATE TABLE derived_series(id PRIMARY KEY,name_en,name_ja);
            INSERT INTO derived_series VALUES(1,'North Archive','北');
            CREATE TABLE derived_video(content_id,dvd_id,title_ja,title_en,release_date,maker_id,series_id);
            INSERT INTO derived_video VALUES
              ('silver001','SIL-001','第一話','','2000-02-29',11,1),
              ('sil00001','sil00001','第二版','','2000-02-29',11,1),
              ('silver002','SIL-002','第二話','','2004-04-04',11,1),
              ('hbn001','HBN-001','港','','2024-07-11',12,NULL),
              ('hbn002','HBN-002','不明','','2024-02-30',NULL,NULL);
            CREATE TABLE derived_actress(id,name_kanji,name_romaji);
            INSERT INTO derived_actress VALUES(1,'閲覧試験','Test Reader');
            CREATE TABLE derived_video_actress(content_id,actress_id);
            INSERT INTO derived_video_actress VALUES('silver001',1);
        """)
    db=Database(tmp_path/'library.sqlite3')
    source=SimpleNamespace(options=lambda: {'database_path':str(raw),'revision':1})
    return ChronoCity(db,source),raw


def test_actual_year_identity_and_unclassified_semantics():
    assert year_of('2000-02-29')==2000
    assert year_of('2001-02-29') is None
    assert identity(' SIL-001 ')==identity('sil00001')
    assert identity('SIL-001')!=identity('SIL-010')
    assert identity('120300_01')!=identity('12030-001')


def test_historical_cache_gallery_and_search_are_read_only(tmp_path):
    city,raw=fixture_city(tmp_path)
    before=raw.read_bytes()
    initial=city.overview()
    assert (initial['first'],initial['last'],initial['source'])==(2000,2024,'r18')
    districts={row['id']:row for row in initial['districts']}
    assert districts['11']['years']==[[2000,1],[2004,1]]
    assert districts['unknown']['unknown']==1
    assert districts['11']['series'][0]['count']==2
    stamp=city.cache.stat().st_mtime_ns
    assert city.overview()==initial and city.cache.stat().st_mtime_ns==stamp
    exhibit=city.gallery('11',2000,'1','annual',1)
    item,=exhibit['items']
    assert item['code']=='SIL-001' and item['actors'][0]['name']=='閲覧試験'
    assert city.gallery('11',2004,'1','history',1,code='SIL001')['items'][0]['code']=='SIL-001'
    assert city.gallery('',2024,'','unknown',1)['items'][0]['code']=='HBN-002'
    assert any(item['kind']=='actor' and item['maker']=='11' for item in city.search('Test Reader')['items'])
    actor=city.cast_history(1,'derived_actress','11')
    assert actor['years']==[(2000,1)] and actor['examples'][0]['code']=='SIL-001'
    assert any(item['kind']=='work' for item in city.search('SIL001')['items'])
    assert raw.read_bytes()==before
    assert city.overview(refresh=True)==initial


def test_r18_revision_invalidates_aggregate(tmp_path):
    city,raw=fixture_city(tmp_path)
    assert city.overview()['last']==2024
    with closing(sqlite3.connect(raw)) as con:
        con.execute("INSERT INTO derived_video VALUES('sil003','SIL-003','第三話','','2026-04-12',11,1)")
        con.commit()
    assert city.overview()['last']==2026


def test_empty_formal_library_does_not_invent_districts(tmp_path):
    db=Database(tmp_path/'library.sqlite3')
    city=ChronoCity(db,SimpleNamespace(options=lambda:None))
    assert city.overview()=={'source':'library','first':None,'last':None,'districts':[]}


def test_theater_annual_and_topic_queries_preserve_the_source(tmp_path):
    from app.time_theater import exhibition, overview
    city,raw=fixture_city(tmp_path)
    before=raw.read_bytes()
    images=SimpleNamespace(local_file=lambda *_: None,previous_thumbnail=lambda *_: None)
    assert overview(city)=={'source':'r18','unknown':1,'years':[[2000,1],[2004,1],[2024,1]]}
    year=exhibition(city,images,2000,'all','',1)
    assert year['count']==1 and year['items'][0]['title_original']=='第一話'
    assert year['actors'][0]['count']==1 and year['series'][0]['id']=='1'
    assert exhibition(city,images,2004,'maker','11',1)['years']==[[2000,1],[2004,1]]
    actor=exhibition(city,images,2000,'actor','derived_actress:1',1)
    assert actor['years']==[[2000,1]] and actor['items'][0]['code']=='SIL-001'
    assert exhibition(city,images,None,'all','',1)['count']==1
    assert exhibition(city,images,2000,'series','1',2)['items']==[]
    assert raw.read_bytes()==before


def test_dual_catalogs_compare_normalized_keys_without_using_personal_dates(tmp_path):
    from app.models import Work
    from app.time_theater import TheaterCatalog, compare, exhibition, overview

    city,raw=fixture_city(tmp_path)
    city.private.config=lambda:{'database_path':str(raw),'enabled':False}
    city.private.validate=lambda config:config
    actor=city.db.ensure_actor('Personal Cast')
    city.db.upsert(actor['id'],Work('SIL00001','Personal title','','',release_date='2002-02-02'),None)
    city.db.upsert(actor['id'],Work('SIL-010','Different work','','',release_date='2000-02-02'),None)
    with closing(sqlite3.connect(raw)) as con:
        con.execute("INSERT INTO derived_video VALUES('no-number','','無番号','','2000-09-08',11,1)")
        con.commit()
    before=raw.read_bytes()
    catalogs={mode:TheaterCatalog(city,mode) for mode in ('library','r18')}
    assert overview(catalogs['library'])['years']==[[2000,1],[2002,1]]
    assert overview(catalogs['r18'])['years']==[[2000,2],[2004,1],[2024,1]]
    images=SimpleNamespace(local_file=lambda *_:None,previous_thumbnail=lambda *_:None)
    view=exhibition(catalogs['library'],images,2002,'all','',1)
    assert view['items'][0]['title']=='Personal title' and view['actors'][0]['name']=='Personal Cast'
    hit=compare(catalogs,2000,'11','matched',1)
    assert hit['items'][0]['detail']=='/works/SIL00001'
    assert hit['years'][0]=={'year':2000,'library':1,'r18':2,'matched':1}
    assert not compare(catalogs,2000,'11','missing',1)['items']
    assert compare(catalogs,2000,'11','unmatched',1)['items'][0]['cid']=='no-number'
    assert compare(catalogs,2004,'11','missing',1)['items'][0]['code']=='SIL-002'
    assert compare(catalogs,None,'','missing',1)['items'][0]['code']=='HBN-002'
    stage=exhibition(catalogs['r18'],images,2000,'maker','11',1,include_holdings=True,membership='matched')
    assert stage['holdings']=={'matched':1,'unmatched':1}
    assert stage['items'][0]['detail']=='/works/SIL00001'
    assert stage['features']=={'count':1,'prefixes':[{'prefix':'SIL','count':1}],'previous':None}
    info=exhibition(catalogs['r18'],images,2004,'all','',1,include_holdings=True)
    assert info['features']['previous']=={'year':2000,'count':2}
    filtered_cast=exhibition(catalogs['r18'],images,2000,'all','',1,cast_only=True,include_holdings=True,membership='unmatched')
    assert filtered_cast['actors']==[]
    actor_stage=exhibition(catalogs['r18'],images,2000,'actor','derived_actress:1',1,include_holdings=True)
    assert actor_stage['holdings']=={'matched':1}
    city.db.upsert(actor['id'],Work('SIL-002','New work','','',release_date='2004-04-04'),None)
    assert exhibition(catalogs['r18'],images,2004,'all','',1,include_holdings=True)['holdings']=={'matched':1}
    assert raw.read_bytes()==before


def test_holdings_reject_conflicting_numbers_and_prefer_verified_cid(tmp_path):
    from app.models import Work
    from app.time_theater import compare
    city,raw=fixture_city(tmp_path)
    actor=city.db.ensure_actor('Fixture')
    city.db.upsert(actor['id'],Work('SIL-001','Personal','',''),None)
    with closing(sqlite3.connect(raw)) as con:
        con.execute("INSERT INTO derived_video VALUES('collision','SIL001','別作品','','2010-01-01',12,NULL)")
        con.commit()
    catalogs={'r18':city,'library':type(city)(city.db,SimpleNamespace(options=lambda:None))}
    catalogs['library'].folder=tmp_path/'personal'
    catalogs['library'].cache=catalogs['library'].folder/'history.sqlite3'
    uncertain=compare(catalogs,2000,'','unmatched',1)
    assert uncertain['items'][0]['code']=='SIL-001' and '冲突' in uncertain['items'][0]['holding_reason']
    with city.db.connect() as con:
        con.execute("""INSERT INTO work_sources(code,source,title,detail_url,last_synced_at)
            VALUES('SIL-001','r18local','Personal','private-r18://work/silver001','2026-12-11')""")
    assert compare(catalogs,2000,'','matched',1)['items'][0]['detail']=='/works/SIL-001'


def test_r18_spectrum_pages_and_cover_evidence(tmp_path):
    from app.time_theater import exhibition, SPECTRUM_PAGE
    city, raw = fixture_city(tmp_path)
    with closing(sqlite3.connect(raw)) as con:
        con.execute('ALTER TABLE derived_video ADD jacket_full_url TEXT')
        con.executemany("INSERT INTO derived_video(content_id,dvd_id,title_ja,release_date,maker_id,jacket_full_url) VALUES(?,?,?,?,?,?)",
            [(f'aa{i}', f'AAA-{i:04}', '試験', '2004-08-01', 12, f'https://example.invalid/{i}') for i in range(SPECTRUM_PAGE+2)])
        con.commit()
    before = raw.read_bytes()
    network = city.db.data_dir/'network'
    network.mkdir(exist_ok=True)
    with closing(sqlite3.connect(network/'requests.sqlite3')) as con:
        con.executescript("""CREATE TABLE responses(url,status,validation);
            INSERT INTO responses VALUES ('https://example.invalid/0',404,''),
                                         ('https://example.invalid/1',200,'decoded_image');""")
    images = SimpleNamespace(local_file=lambda *_:None,previous_thumbnail=lambda *_:None)
    def view(page, **kwargs):
        return exhibition(city, images, 2004, 'all', '', page, include_holdings=True, spectrum=True, **kwargs)
    first = view(1)
    assert first['months'] == {4:1, 8:SPECTRUM_PAGE+2}
    assert len(first['items']) == SPECTRUM_PAGE
    assert first['items'][0]['cover_state'] == 'no_url'
    entries = {w['cid']:w for w in first['items']+view(2)['items']}
    assert len(entries) == first['total'] == SPECTRUM_PAGE+3
    assert entries['aa0']['cover_state'] == 'failed'
    assert entries['aa1']['cover_state'] == 'cached' and entries['aa1']['cover']
    assert entries['aa2']['cover_state'] == 'uncached' and 'cover' not in entries['aa2']
    assert view(1,month=4)['total'] == 1
    assert view(1,membership='matched')['items'] == []
    assert raw.read_bytes() == before
