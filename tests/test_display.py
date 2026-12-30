from fastapi.testclient import TestClient
from app.database import Database,code_prefix
from app.main import create_app
from test_library import work,seed


def test_prefix_groups_combine_existing_filters_and_paginate(tmp_path):
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    seed(db,actor,[work('ABC-001',complete=True,genres=['分类A']),work('ABC-002',complete=True),work('XYZ-001',complete=True)])
    assert code_prefix('FC2-PPV-1234567')=='FC2-PPV'
    assert code_prefix('300MIUM-001')=='300MIUM'
    terms=db.terms(actor['id'])
    assert {row['name']:row['count'] for row in terms if row['kind']=='prefix'}=={'ABC':2,'XYZ':1}
    assert db.works(actor['id'],prefixes=['ABC'],genres=['分类A'])['total']==1
    result=db.works(actor['id'],sort='prefix',page_size=1,page=3)
    assert result['items'][0]['prefix']=='XYZ' and result['total']==3
    with TestClient(create_app(db.path)) as client:
        response=client.get('/api/works',params={'actor_id':actor['id'],'prefix':'XYZ','sort':'prefix'})
        assert response.status_code==200 and response.json()['items'][0]['code']=='XYZ-001'


def test_bilingual_metadata_keeps_original_filter_keys(tmp_path):
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    seed(db,actor,[work('ABC-001',complete=True,series='シリーズ一',studio='メーカー一'),work('ABC-002',complete=True,series='シリーズ二',studio='メーカー二')])
    db.save_metadata('series','シリーズ一','系列一','シリーズ一')
    db.save_metadata('studio','メーカー一','制作商一','メーカー一')
    result=db.works(actor['id'],series=['シリーズ一'])
    assert result['total']==1
    assert result['items'][0]['series_labels']==[{'original':'シリーズ一','zh':'系列一','ja':'シリーズ一','translated':True}]
    assert result['items'][0]['studio_labels'][0]['zh']=='制作商一'
    assert len(db.pending_metadata(actor['id']))==2
    term=next(row for row in db.terms(actor['id']) if row['kind']=='series' and row['name']=='シリーズ一')
    assert term['zh']=='系列一' and term['ja']=='シリーズ一'
