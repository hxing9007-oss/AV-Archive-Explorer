import json
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.cinema import install_routes, install_schema
from app.database import Database
from app.openlist_video import install_schema as install_openlist


def test_cinema_mappings_persist_independently_of_the_universe(tmp_path):
    db=Database(tmp_path/'library.sqlite3')
    first=db.ensure_actor('甲')
    install_openlist(db,lambda _:None)
    install_schema(db,lambda _:None)
    r18=tmp_path/'r18.db'
    with sqlite3.connect(r18) as connection:
        connection.executescript("""
            CREATE TABLE derived_maker(id INTEGER, name_ja TEXT, name_en TEXT);
            CREATE TABLE derived_label(id INTEGER, name_ja TEXT, name_en TEXT);
            CREATE TABLE derived_video(dvd_id TEXT, maker_id INTEGER, label_id INTEGER);
            INSERT INTO derived_maker VALUES (1,'制作甲','Studio A');
            INSERT INTO derived_label VALUES (1,'厂牌甲','Label A');
            INSERT INTO derived_video VALUES
                ('START012',1,1),('START-073-T-EC',1,1),('STARS-001',1,1),
                ('300MIUM-234',1,1),('FC2-PPV-123',1,1),('007',1,1),('HIDDEN-001',99,99);
        """)
    original=r18.read_bytes()
    config=tmp_path/'private_sources.json'
    config.write_text(json.dumps({'r18':{'database_path':str(r18)}}),encoding='utf-8')
    app=FastAPI()
    app.state.db=db
    install_routes(app)
    with TestClient(app,base_url='http://127.0.0.1') as client:
        cinema='/api/studio/cinema'
        api=cinema+'/layout-settings/mappings'
        universe=cinema+'/universe'
        graph=client.get(universe).json()
        positions={'key':graph['layout_key'],'positions':[{'id':first['id'],'x':10,'y':20,'z':30}],'centers':[]}
        assert client.put(universe+'/layout',json=positions).is_success
        graph=client.get(universe).json()
        reference=api+'/candidates'
        assert client.get(api).json()=={'items':[],'total':0}
        assert client.get(reference).json()['needs_scan']
        assert client.post(api+'/refresh').json()=={'identified':4}
        assert not client.get(reference).json()['needs_scan']
        assert client.get(api).json()['total']==0
        items={row['prefix']:row for row in client.get(reference,params={'q':'Ｌａｂｅｌ A'}).json()['items']}
        assert set(items)=={'START','STARS','300MIUM','FC2-PPV'}
        assert items['START']['count']==2
        data={'maker':'制作乙','prefixes':[{'prefix':'ABC'},{'prefix':'XYZ'}]}
        maker=client.post(api,json=data).json()
        assert len(maker['prefixes'])==2
        assert client.post(api,json=data).status_code==409
        assert client.post(api,json={**data,'prefixes':[{'prefix':'123'}]}).status_code==422
        candidate={key:items['START'][key] for key in ('prefix','label','label_en')}
        target=api+'/'+maker['id']
        updated={'maker':'改名厂商','prefixes':[candidate,{'prefix':'XYZ'}]}
        assert client.put(target,json=updated).json()['maker']=='改名厂商'
        assert client.delete(api+'/'+items['STARS']['id']).status_code==404
        official=tmp_path/'cinema_manufacturers.json'
        stored=official.read_bytes()
        assert client.post(api+'/refresh').is_success
        assert official.read_bytes()==stored
        assert client.get(api,params={'q':'START'}).json()['items'][0]['prefixes'][0]==candidate
        assert client.get(api,params={'q':'ABC'}).json()['total']==0
        assert client.get(reference,params={'q':'STARS'}).json()['total']==1
        assert client.delete(target).is_success
        assert client.get(api).json()['total']==0
        assert client.post(api,json={'maker':'暂无关联'}).json()['prefixes']==[]
        assert client.get(universe).json()==graph
        assert r18.read_bytes()==original
        assert (tmp_path/'cinema_r18_manufacturer_candidates.json').is_file()
        config.unlink()
        assert client.get(api).json()['total']==1
        assert client.get(reference).json()['total']==4
        assert client.post(api+'/refresh').status_code==404


def test_only_explicitly_added_legacy_manufacturers_are_migrated(tmp_path):
    db=Database(tmp_path/'library.sqlite3')
    legacy=tmp_path/'cinema_manufacturer_mappings.json'
    def row(maker,prefix):
        return {'maker':maker,'maker_en':'','label':'厂牌','label_en':'','prefix':prefix}
    legacy.write_text(json.dumps({
        'version':1,'auto':{'one':row('R18 厂商','AUTO'),'two':row('R18 厂商','HIDE')},
        'manual':{'manual-1':row('手动厂商','ABC'),'manual-2':row('手动厂商','XYZ')},
        'overrides':{'one':row('已修正的 R18 厂商','FIX'),'two':None},
    }),encoding='utf-8')
    original=legacy.read_bytes()
    app=FastAPI()
    app.state.db=db
    install_routes(app)
    with TestClient(app,base_url='http://127.0.0.1') as client:
        api='/api/studio/cinema/layout-settings/mappings'
        official=client.get(api).json()
        assert official['total']==1
        assert official['items'][0]['maker']=='手动厂商'
        assert {link['prefix'] for link in official['items'][0]['prefixes']}=={'ABC','XYZ'}
        reference=client.get(api+'/candidates').json()
        assert reference['total']==1
        assert reference['items'][0]['prefix']=='FIX'
        assert reference['items'][0]['corrected']
        assert client.delete(api+'/manual-1').is_success
        assert client.get(api).json()['total']==0
        assert legacy.read_bytes()==original
