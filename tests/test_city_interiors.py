from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.city_atlas import atlas
from app.city_interiors import actors, inventory, summary, works
from app.studio_common import StudioError


def collection_fixture(folder):
    db = SimpleNamespace(path=folder/'test.sqlite3', data_dir=folder)
    with closing(sqlite3.connect(db.path)) as con:
        con.executescript("""
            CREATE TABLE actors(id INTEGER PRIMARY KEY,name,name_ja,name_zh,custom_name,deleted_at);
            CREATE TABLE identity_works(actor_id,code);
            CREATE TABLE metadata_labels(kind, original, zh, ja);
            INSERT INTO metadata_labels VALUES('series','原文','翻译','原文');
            CREATE TABLE works(code TEXT PRIMARY KEY, studio, series, release_date, title, title_zh, title_ja, favorite, catalog_code);
            INSERT INTO actors VALUES(1,'A','原名','译名','',NULL),(2,'B','','','','removed');
            INSERT INTO works VALUES('XX-01','エスワン','原文','2023-12-29','作品甲','译文','原题',0,''),
                ('XX-02','S1 NO.1 STYLE','原文','2024-01-03','作品乙','','',1,''),
                ('TT-03','S1 NO.1 STYLE','','','作品丙','','',0,''),
                ('AA-04','Studio Z','原文','2001-01-01','外部作品','','',1,'');
            INSERT INTO identity_works VALUES(1,'XX-01'),(1,'XX-02'),(1,'AA-04'),(2,'TT-03');
        """)
    (folder/'cinema_r18_analysis.json').write_text(json.dumps(
        {'items':{'3152':{'name':'エスワン','name_en':'S1 NO.1 STYLE'}}}))
    return db


def test_summary_shares_atlas_and_is_readonly(tmp_path):
    db = collection_fixture(tmp_path)
    before = db.path.read_bytes()
    t = [item for item in atlas(db)['items'] if item.get('interior')][0]
    assert summary(db, t['id']) == {'id':'3152', 'name':t['name'], 'works':3, 'actors':1}
    assert summary(db, 'local:studioz')['works'] == 1
    with pytest.raises(StudioError):
        summary(db, 'not-in-atlas')
    assert db.path.read_bytes() == before


def test_exhibits_filter_in_the_assigned_building_and_update(tmp_path):
    db = collection_fixture(tmp_path)
    panels = inventory(db, '3152')
    assert panels['total'] == 3
    assert panels['series'][0] == dict(original='原文', zh='翻译', count=2)
    assert panels['years'] == [(2024,1),(2023,1),(0,1)]
    assert panels['prefixes'] == [('XX',2),('TT',1)]
    assert works(db,'3152',q='外部')['total'] == 0
    assert works(db,'3152',actor=1)['total'] == 2
    assert works(db,'3152',actor=2)['total'] == 0
    assert works(db,'3152',favorites=True)['total'] == 1
    assert works(db,'3152',series='',year=0)['items'][0]['code'] == 'TT-03'
    result = works(db,'3152',series='原文',prefix='XX',year=2023,q='xx-0')
    assert result['total'] == 1 and 'local_only=true' in result['items'][0]['cover']
    with closing(sqlite3.connect(db.path)) as con:
        con.executemany("INSERT INTO works(code,studio,title) VALUES(?,'エスワン','测试')",
                        [(f'T-0{i}',) for i in range(23)])
        con.commit()
    first = works(db,'3152')
    assert first['total'] == 26 and len(first['items']) == 12
    assert len(works(db,'3152',page=100)['items']) == 2
    assert len({v['code'] for i in range(1,4) for v in works(db,'3152',page=i)['items']}) == 26


def test_cast_uses_fused_identity_and_does_not_link_by_translation(tmp_path):
    db = collection_fixture(tmp_path)
    (tmp_path/'images').mkdir()
    key = 'c'*64
    (tmp_path/'images'/(key+'.img')).touch()
    with closing(sqlite3.connect(db.path)) as con:
        con.executescript("""
            CREATE TABLE actor_fusion_display(actor_id, name,portrait_id);
            CREATE TABLE actor_profiles(actor_id,stage_name,avatar_key);
            CREATE TABLE identity_names(actor_id,name,name_ja,name_zh,custom_name,stage_name,alias);
            INSERT INTO actor_fusion_display VALUES(1,'校对名',8);
            INSERT INTO identity_names VALUES(1,'A','原名','译名','','','旧名');
            INSERT INTO actors VALUES(3,'C','同名','译名','',NULL),(4,'D','同名','译名','',NULL);
            INSERT INTO identity_works VALUES(3,'AA-04'),(4,'XX-02');
            INSERT INTO actor_profiles VALUES(4,'','../unsafe');
        """)
        con.execute("INSERT INTO actor_profiles VALUES(8,'',?)", (key,))
        con.commit()
    before = db.path.read_bytes()
    result = actors(db,'3152')
    assert result['total'] == 2
    first, second = result['items']
    assert first == dict(id=1, name='校对名', original='原名', count=2,
                         avatar='/api/studio/actors/1/avatar?v='+key)
    assert second['id'] == 4 and second['avatar'] == ''
    for term in ('校对名','原名','旧名','a'):
        assert actors(db,'3152',q=term)['items'] == [first]
    assert actors(db,'3152',prefix='XX',series='原文',year=2023)['items'] == [{**first,'count':1}]
    assert actors(db,'3152',prefix='AA')['total'] == 0
    assert actors(db,'3152',series='')['total'] == 0
    assert db.path.read_bytes() == before

