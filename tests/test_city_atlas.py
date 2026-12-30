import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

from app.city_atlas import atlas


def test_atlas_local_alias_and_stability(tmp_path):
    db = SimpleNamespace(path=tmp_path/'library.sqlite3', data_dir=tmp_path)
    with closing(sqlite3.connect(db.path)) as con:
        con.executescript("""
        CREATE TABLE works(code TEXT PRIMARY KEY, studio TEXT);
        CREATE TABLE identity_works(actor_id INTEGER,code TEXT);
        INSERT INTO works VALUES ('A-01','星'),('A-02','STAR'),('B-10','Blue'),('C-01','');
        INSERT INTO identity_works VALUES (1,'A-01'),(1,'B-10');
        """)
    (tmp_path/'cinema_r18_analysis.json').write_text(json.dumps({
        'items':{'1':{'name':'星','name_en':'Star'}}
    }))
    original = db.path.read_bytes()
    first = atlas(db)
    assert first['unmatched'] == 1
    assert len(first['items']) == 2
    assert first['items'][0]['prefixes'] == {'A':2}
    assert atlas(db) == first
    assert original == db.path.read_bytes()
    with closing(sqlite3.connect(db.path)) as con:
        con.executescript("INSERT INTO works VALUES('D-01','New'),('B-11','Blue'),('B-12','Blue');")
    second = atlas(db)
    assert len(second['items']) == 3
    assert {m['name']:m['slot'] for m in second['items']} == {'Star':0, 'Blue':1, 'New':2}
