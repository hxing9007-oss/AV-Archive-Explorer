import json
from dataclasses import replace
import httpx,pytest
from app.config import Settings
from app.database import Database
from app.language import Translator,LanguageError
from app.local_translation import translate_local,local_endpoint
from app.summaries import Summaries


@pytest.mark.parametrize('endpoint',['https://127.0.0.1:11434','http://example.org','http://localhost@remote.test','http://127.0.0.1:11434/api/chat','http://127.0.0.1:11434?x=1'])
def test_translation_rejects_nonlocal_or_nonroot_endpoints(endpoint):
    with pytest.raises(ValueError):local_endpoint(endpoint)


def test_hy_translation_uses_real_chat_contract_and_both_directions():
    seen=[]
    def response(request):
        data=json.loads(request.content);seen.append(data)
        return httpx.Response(200,json={'message':{'content':'旅途的记录。' if len(seen)==1 else '旅の記録。'}})
    transport=httpx.MockTransport(response)
    assert translate_local('旅の記録。','zh','http://127.0.0.1:11435','hy-mt2:1.8b',transport=transport)=='旅途的记录。'
    assert translate_local('旅途记录。','ja','http://127.0.0.1:11435','hy-mt2:1.8b',transport=transport)=='旅の記録。'
    assert all(d['model']=='hy-mt2:1.8b' and not d['stream'] for d in seen)
    assert '简体中文' in seen[0]['messages'][0]['content'] and '日语' in seen[1]['messages'][0]['content']
    assert all(d['messages'][0]['role']=='user' and len(d['messages'])==1 for d in seen)


def test_translation_errors_do_not_change_model_or_return_fake_success():
    seen=[]
    def response(request):seen.append(json.loads(request.content)['model']);return httpx.Response(404,json={'error':'model missing'})
    with pytest.raises(httpx.HTTPStatusError):translate_local('旅の記録。','zh','http://127.0.0.1:11435','hy-mt2:1.8b',transport=httpx.MockTransport(response))
    assert seen==['hy-mt2:1.8b']
    with pytest.raises(ValueError):translate_local('旅の記録。','zh','http://127.0.0.1:11435','hy-mt2:1.8b',transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'message':{'content':''}})))


def test_titles_use_model_specific_cache_and_preserve_original(tmp_path,monkeypatch):
    db=Database(tmp_path/'library.sqlite3');calls=[]
    def local(text,target,endpoint,model,timeout):calls.append((text,target,model));return '旅途记录' if target=='zh' else '旅の記録'
    monkeypatch.setattr('app.local_translation.translate_local',local)
    settings=Settings(translation_provider='ollama',translation_url='http://127.0.0.1:11435',translation_model='hy-mt2:1.8b')
    t=Translator(db,settings)
    assert t.bilingual('DEMO-001','旅の記録')==('DEMO-001 旅途记录','DEMO-001 旅の記録')
    assert t.bilingual('DEMO-001','旅の記録')[0]=='DEMO-001 旅途记录' and len(calls)==1
    Translator(db,replace(settings,translation_model='another:local')).translate('旅の記録','zh')
    assert len(calls)==2
    def fail(*args):raise httpx.ConnectError('offline')
    monkeypatch.setattr('app.local_translation.translate_local',fail)
    with pytest.raises(LanguageError):t.translate('まだ翻訳していない資料','zh')
    assert db.translation_cache('まだ翻訳していない資料','zh',t.cache_key()) is None


def test_summary_fails_safely_and_preserves_original_and_cached_values(tmp_path):
    db=Database(tmp_path/'library.sqlite3');summaries=Summaries(db,None,transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'message':{'content':'一段关于旅行的简介。'}})))
    result=summaries.prepare({'description':'旅の紹介です。'})
    assert result['summary_original']=='旅の紹介です。' and result['summary_zh']=='一段关于旅行的简介。'
    summaries.transport=httpx.MockTransport(lambda r:httpx.Response(503))
    assert summaries.prepare({'description':'旅の紹介です。'})['summary_status']=='translated'
    failed=summaries.prepare({'description':'別の紹介です。'},force=True)
    assert failed['description']=='別の紹介です。' and failed['summary_status']=='failed'


def test_unified_model_settings_and_actor_page_status_are_compatible(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.actor_avatars import ActorAvatars
    from app.models import Work
    app=create_app(tmp_path/'library.sqlite3')
    with TestClient(app) as client:
        a=app.state.db.ensure_actor('资料演员甲');b=app.state.db.ensure_actor('资料演员乙')
        app.state.db.upsert(a['id'],Work('DEMO-001','保留原始标题','','https://example.org/1',detail_complete=True),None)
        with app.state.db.connect() as con:con.execute('INSERT OR REPLACE INTO studio_settings VALUES(?,?)',('actor-avatar:'+str(a['id']),json.dumps({'state':'failed','message':'头像来源暂不可用'})))
        def unexpected(*args):raise AssertionError('Actor list must batch portrait status reads')
        monkeypatch.setattr(ActorAvatars,'status',unexpected)
        actors=client.get('/api/studio/actors').json()['items'];assert len(actors)==2
        assert next(x for x in actors if x['id']==a['id'])['avatar_status']['state']=='failed'
        response=client.put('/api/studio/summary-settings',json={'enabled':True,'titles_enabled':True,'endpoint':'http://127.0.0.1:11435','model':'hy-mt2:1.8b','timeout':90})
        assert response.status_code==200
        settings=client.get('/api/settings').json()
        assert settings['translation_provider']=='ollama' and settings['translation_model']=='hy-mt2:1.8b'
        assert settings['translation_url']=='http://127.0.0.1:11435'
        monkeypatch.setattr('app.local_translation.translate_local',lambda text,target,*args:'旅途记录' if target=='zh' else '旅の記録')
        assert client.post('/api/studio/summary-settings/test').json()['translated_ja']=='旅の記録'
        def fail(*args):raise httpx.ConnectError('offline')
        monkeypatch.setattr('app.local_translation.translate_local',fail)
        assert client.post('/api/studio/summary-settings/test').status_code==503
        assert client.get('/api/studio/overview').json()['counts']['works']==1
        with app.state.db.connect() as con:assert con.execute('SELECT title FROM works').fetchone()[0]=='保留原始标题'
