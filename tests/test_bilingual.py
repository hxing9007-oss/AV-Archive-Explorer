import json
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.database import Database
from app.models import Work
from app.bilingual import BilingualLocalizer,japanese
from app.config import SettingsStore

def library(tmp_path):
    db=Database(tmp_path/'library.sqlite3')
    with TestClient(create_app(db.path)):pass
    return db


def test_bilingual_translations_keep_sources_and_do_not_duplicate_relations(tmp_path,monkeypatch):
    db=library(tmp_path);actor=db.ensure_actor('资料演员')
    db.upsert(actor['id'],Work('DEMO-001','旅の記録','','https://example.org/1',genres=['ドキュメンタリー'],studio='テスト制作',series='旅の物語',detail_complete=True),None)
    settings=SettingsStore(tmp_path);settings.save({'translation_provider':'ollama','translation_url':'http://127.0.0.1:11435'})
    service=BilingualLocalizer(db,settings,None,None,None,None)
    plan=service.plan();assert {'title','studio','series'}.issubset({u['kind'] for u in plan})
    values={'旅の記録':'旅途记录','テスト制作':'测试制作','旅の物語':'旅途故事','ドキュメンタリー':'纪录片'}
    service.save_batch([(u,values[u['original']],'') for u in plan])
    assert not service.plan()
    with db.connect() as con:
        assert tuple(con.execute('SELECT title,title_zh,title_ja FROM works').fetchone())==('旅の記録','DEMO-001 旅途记录','旅の記録')
        assert con.execute('SELECT COUNT(*) FROM actor_works').fetchone()[0]==1
        assert con.execute('SELECT name FROM work_terms').fetchone()[0]=='ドキュメンタリー'
    with TestClient(create_app(db.path)) as client:
        work=client.get('/api/library/works/DEMO-001').json()
        assert work['genre_labels']==[{'original':'ドキュメンタリー','zh':'纪录片','ja':'ドキュメンタリー'}]
        assert work['studio_label']['zh']=='测试制作' and work['studio_label']['ja']=='テスト制作'
        card=client.post('/api/studio/search',json={}).json()['items'][0];assert card['title_ja']=='旅の記録' and card['title']=='DEMO-001 旅途记录'


def test_new_import_prepares_bilingual_fields_without_writing_before_commit(tmp_path,monkeypatch):
    db=library(tmp_path);settings=SettingsStore(tmp_path);settings.save({'translation_provider':'ollama','translation_url':'http://127.0.0.1:11435'})
    service=BilingualLocalizer(db,settings,None,None,None,None);service.policy({'enabled':True})
    monkeypatch.setattr(service,'translate_batch',lambda units:[(u,'旅途记录' if u['kind']=='title' else '测试制作','') for u in units])
    payload=service.prepare({'code':'DEMO-001','title':'旅の記録','studio':'テスト制作','actors':[],'genres':[]})
    with db.connect() as con:
        assert con.execute('SELECT COUNT(*) FROM metadata_labels').fetchone()[0]==0
        assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==0
        con.execute("INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at) VALUES('DEMO-001','旅の記録','https://example.org/1','','')")
        service.save_prepared(con,payload)
    assert not service.plan()


def test_failed_translation_keeps_original_and_can_be_retried(tmp_path,monkeypatch):
    db=library(tmp_path);a=db.ensure_actor('资料演员');db.upsert(a['id'],Work('DEMO-001','旅の記録','','https://example.org/1'),None)
    settings=SettingsStore(tmp_path);settings.save({'translation_provider':'ollama','translation_url':'http://127.0.0.1:11435'})
    service=BilingualLocalizer(db,settings,None,None,None,None)
    def fail(*args):raise ValueError('offline')
    monkeypatch.setattr('app.bilingual.translate_local',fail)
    plan=service.plan();results=service.translate_batch(plan);assert results[0][2]
    service.save_batch(results)
    with db.connect() as con:assert tuple(con.execute('SELECT title,title_zh FROM works').fetchone())==('旅の記録','')
    assert service.plan()
