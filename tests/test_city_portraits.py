import sqlite3
from contextlib import closing
from types import SimpleNamespace

from app.s1_interior import portraits
from app.city_atlas import atlas


def test_s1_only_local_female_identity_and_files(tmp_path):
    db = SimpleNamespace(path=tmp_path/'test.sqlite3', data_dir=tmp_path)
    images = tmp_path/'images'
    images.mkdir()
    with closing(sqlite3.connect(db.path)) as con:
        con.executescript("""
            CREATE TABLE actors(id INTEGER PRIMARY KEY, name, name_ja, name_zh, custom_name, deleted_at);
            CREATE TABLE actor_profiles(actor_id INTEGER PRIMARY KEY, stage_name, avatar_key);
            CREATE TABLE actor_fusions(member_id PRIMARY KEY, primary_id);
            CREATE TABLE actor_fusion_display(actor_id PRIMARY KEY, name, portrait_id);
            CREATE TABLE metadata_actor_identities(actor_id, source, external_id);
            CREATE TABLE works(code PRIMARY KEY, studio);
            CREATE TABLE identity_works(actor_id, code);
            CREATE VIEW actor_identity_map AS SELECT id member_id, COALESCE(primary_id,id) actor_id
                FROM actors LEFT JOIN actor_fusions ON member_id=id;
            CREATE VIEW identity_names AS SELECT id actor_id,name,name_ja,'' stage_name,'' alias FROM actors;
            INSERT INTO actor_fusions VALUES(2,1);
            INSERT INTO actor_fusion_display VALUES(1,'手动校对',2);
            INSERT INTO works VALUES('A-01','S1 NO.1 STYLE'),('A-02','S1 NO.1 STYLE'),('B-01','S10');
            INSERT INTO identity_works VALUES(1,'A-02'),(1,'B-01');
        """)
        for i in range(1, 29):
            con.execute("INSERT INTO actors VALUES (?,'名','原名','译名',?,?)",
                        (i, '自定义' if i == 3 else '', 'removed' if i == 4 else None))
            key = f'{i:064x}'
            con.execute("INSERT INTO actor_profiles VALUES (?,'',?)", (i, '../unsafe' if i == 5 else key))
            if i != 6:
                (images/(key+'.img')).touch()
            if i not in (1, 9):
                con.execute("INSERT INTO metadata_actor_identities VALUES (?,?,?)",
                            (i, 'r18local', ('actor:' if i == 8 else 'actress:') + str(i)))
            if i != 2:
                con.execute('INSERT INTO identity_works VALUES (?,?)', (i, 'B-01' if i == 7 else 'A-01'))
        con.commit()
    before = db.path.read_bytes()
    assert not (tmp_path/'chrono-city-lots-v1.json').exists()
    room = portraits(db)
    assert not (tmp_path/'chrono-city-lots-v1.json').exists()
    assert [item['id'] for item in room['items']] == [1, 3, *range(10, 27)]
    assert room['items'][0] == dict(id=1, name='手动校对', original='原名', count=2,
                                    avatar=f'/api/studio/actors/1/avatar?v={2:064x}')
    assert room['items'][1]['name'] == '自定义'
    assert room['items'][2]['name'] == '译名'
    assert room['next'] == 26
    tail = portraits(db, after=room['next'])
    assert [item['id'] for item in tail['items']] == [27,28]
    assert tail['next'] is None
    assert [t['name'] for t in atlas(db)['items'] if t.get('interior')] == ['S1 NO.1 STYLE']
    assert db.path.read_bytes() == before


def test_s1_role_requires_exact_credit_and_original_alias(tmp_path):
    from app.s1_interior import _check_offline
    from app.chrono_city import identity
    folder = tmp_path/'cache/chrono-city'
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder/'history.sqlite3')) as con:
        con.execute('CREATE TABLE works(key, maker, cid)')
        con.execute("INSERT INTO works VALUES (?, '3152', 'abc')", (identity('AA-01'),))
        con.commit()
    path = tmp_path/'offline.sqlite3'
    with closing(sqlite3.connect(path)) as con:
        con.executescript("""
            CREATE TABLE derived_video_actress(content_id,actress_id);
            CREATE TABLE derived_actress(id,name_kanji);
            INSERT INTO derived_video_actress VALUES('abc',4);
            INSERT INTO derived_actress VALUES(4,'今の名（旧名）');
        """)
    before = path.read_bytes()
    private = SimpleNamespace(options=lambda:dict(revision=1,database_path=path))
    pending = {1:({'旧名'},['AA-01']),2:({'旧'},['AA-01']),3:({'旧名'},['AA-02'])}
    assert _check_offline(SimpleNamespace(data_dir=tmp_path), private, pending) == {1}
    assert path.read_bytes() == before
