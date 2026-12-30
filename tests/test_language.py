from test_library import site_permission
import json
import threading
from dataclasses import replace

from fastapi.testclient import TestClient

from app.config import Settings,SettingsStore
from app.database import Database
from app.jobs import JobManager
from app.language import ActorResolver,LanguageError,Translator,clean_actor_name,fuzzy_score,local_genre,simplified
from app.main import create_app
from test_library import factory_for,page,run_job,seed,work


class FakeTranslator:
    def __init__(self,db,settings,cancelled=None):
        self.enabled=settings.translation_provider!='off'
        self.unavailable=threading.Event()
    def bilingual(self,code,title):
        return code+' 中文资料标题',code+' 日本語の資料タイトル'
    def translate(self,text,target):
        return '中文标签','ja'
    def close(self): pass


def test_alias_fuzzy_lookup_and_same_actor_identity(tmp_path):
    db=Database(tmp_path/'test.sqlite3')
    first=db.ensure_actor('桃乃木香奈')
    second=db.ensure_actor('桃乃木かな')
    assert first['id']==second['id'] and second['name_ja']=='桃乃木かな'
    candidates=ActorResolver(db,replace(Settings(),online_name_lookup=False)).suggest('桃木香奈')['items']
    assert candidates[0]['actor_id']==first['id'] and candidates[0]['name_ja']=='桃乃木かな'
    assert 0.7<fuzzy_score('桃木香奈','桃乃木香奈')<1
    assert simplified('單體作品')=='单体作品'


def test_chinese_labels_merge_counts_and_filter_originals(tmp_path):
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    seed(db,actor,[work('DEMO-001',complete=True,genres=['單體作品','单体作品','OL']),
                   work('DEMO-002',complete=True,genres=['単体作品'])])
    terms=db.terms(actor['id'])
    label=next(item for item in terms if item['name']=='单体作品')
    assert label['count']==2 and set(label['originals'])=={'單體作品','单体作品','単体作品'}
    assert db.works(actor['id'],genres=['单体作品'])['total']==2
    assert db.works(actor['id'],genres=['职场女性'])['total']==1
    item=db.works(actor['id'],sort='code')['items'][0]
    assert set(item['genres'])=={'单体作品','职场女性'}
    assert '單體作品' in item['genres_original']


def test_bilingual_search_and_manual_edit_survives_source_update(tmp_path):
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    seed(db,actor,[work('DEMO-001',complete=True)])
    original=db.works(actor['id'])['items'][0]['title']
    db.save_titles('DEMO-001','DEMO-001 中文资料标题','DEMO-001 日本語の題名',original)
    assert db.works(actor['id'],query='中文 资料')['total']==1
    assert db.works(actor['id'],query='日本語')['total']==1
    assert not db.pending_titles(actor['id'])
    db.save_titles('DEMO-001','手动中文','手動の日本語',original,'manual')
    changed=work('DEMO-001',complete=True); changed.title='DEMO-001 更新后的原文'
    db.upsert(actor['id'],changed,'seed')
    item=db.works(actor['id'])['items'][0]
    assert item['title_zh']=='手动中文' and item['title_translation_status']=='manual'
    assert not db.pending_titles(actor['id'])


def test_machine_translation_invalidated_when_original_changes(tmp_path):
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    seed(db,actor,[work('DEMO-001',complete=True)])
    original=db.works(actor['id'])['items'][0]['title']
    db.save_titles('DEMO-001','中文','日本語',original)
    changed=work('DEMO-001',complete=True); changed.title='新的原文'
    db.upsert(actor['id'],changed,'seed')
    saved=db.works(actor['id'])['items'][0]
    assert saved['title_translation_status']=='pending' and not saved['title_zh']


def test_translation_job_only_does_pending_titles(tmp_path):
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    seed(db,actor,[work('DEMO-001',complete=True)])
    store=SettingsStore(tmp_path); store.save({'translation_provider':'bing'})
    manager=JobManager(db,store,translator_factory=FakeTranslator)
    result=run_job(manager,'translate',actor['id'])
    assert result['state']=='completed' and result['translation_success']==1 and result['pages']==0
    assert db.works(actor['id'])['items'][0]['title_ja'].endswith('日本語の資料タイトル')
    assert run_job(manager,'translate',actor['id'])['translation_total']==0


def test_translation_failure_preserves_original_and_is_retryable(tmp_path):
    class Unavailable(FakeTranslator):
        def bilingual(self,*args):
            self.unavailable.set(); raise LanguageError('翻译服务暂时限流')
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    seed(db,actor,[work('DEMO-001',complete=True)])
    store=SettingsStore(tmp_path); store.save({'translation_provider':'bing'})
    result=run_job(JobManager(db,store,translator_factory=Unavailable),'translate',actor['id'])
    assert result['state']=='failed' and '限流' in result['errors'][0]
    item=db.works(actor['id'])['items'][0]
    assert item['title_original'] and not item['title_zh'] and db.pending_titles(actor['id'])


def test_translation_cache_does_not_call_network_again(tmp_path,monkeypatch):
    db=Database(tmp_path/'test.sqlite3')
    translator=Translator(db,replace(Settings(),translation_provider='bing'))
    calls=[]
    monkeypatch.setattr(translator,'_bing',lambda text,target:(calls.append(text) or '这是资料标题','ja'))
    assert translator.translate('資料のタイトル','zh')==('这是资料标题','ja')
    assert translator.translate('資料のタイトル','zh')==('这是资料标题','ja')
    assert len(calls)==1
    translator.close()


def test_wikidata_alias_metadata_is_cached(tmp_path,monkeypatch):
    db=Database(tmp_path/'test.sqlite3')
    resolver=ActorResolver(db,replace(Settings(),online_name_lookup=True))
    calls=[]
    result=[{'name_zh':'测试演员','name_ja':'テスト俳優','aliases':['测试演员','テスト俳優'],'actor_id':None,'score':1.0,'origin':'跨语言资料'}]
    monkeypatch.setattr(resolver,'_wikidata',lambda query:(calls.append(query) or result))
    assert resolver.suggest('测试演员',True)['items'][0]['name_ja']=='テスト俳優'
    resolver.suggest('测试演员',True)
    assert calls==['测试演员']


def test_remote_alias_enriches_existing_actor_without_duplicate_candidate(tmp_path,monkeypatch):
    db=Database(tmp_path/'test.sqlite3'); actor=db.ensure_actor('测试演员')
    resolver=ActorResolver(db,replace(Settings(),online_name_lookup=True))
    monkeypatch.setattr(resolver,'_wikidata',lambda query:[{'name_zh':'测试演员','name_ja':'テスト俳優','aliases':['测试演员','テスト俳優'],'actor_id':None,'score':1.0,'origin':'跨语言资料'}])
    matches=resolver.suggest('测试演员',True)['items']
    assert len(matches)==1 and matches[0]['actor_id']==actor['id'] and matches[0]['name_ja']=='テスト俳優'


def test_cross_language_page_alias_uses_actor_categories_and_removes_disambiguation(tmp_path,monkeypatch):
    class Response:
        status_code=200
        def json(self):
            return {'query':{'pages':{'1':{'title':'測試演員','langlinks':[{'lang':'ja','*':'テスト俳優 (AV女優)'}],
                                           'categories':[{'title':'Category:日本AV女優'}]}}}}
    class Session:
        def __init__(self,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def get(self,*args,**kwargs): return Response()
    monkeypatch.setattr('app.language.requests.Session',Session)
    db=Database(tmp_path/'test.sqlite3'); resolver=ActorResolver(db,replace(Settings(),online_name_lookup=True))
    result=resolver.suggest('测试演员',True)['items'][0]
    assert result['name_ja']=='テスト俳優' and result['name_zh']=='测试演员'
    assert clean_actor_name('石川澪（AV女優）')=='石川澪'


def test_bilingual_api_autocomplete_and_manual_edit(tmp_path):
    fake,_,_,_=factory_for({('javbus','桃乃木かな',1):page('javbus','桃乃木かな',[work('DEMO-001',genres=['単体作品'])])})
    with TestClient(create_app(tmp_path/'api.sqlite3',fake,FakeTranslator)) as client:
        candidate=client.get('/api/actors/suggest',params={'q':'桃木香奈'}).json()['items'][0]
        actor=client.post('/api/actors',json={'name':candidate['name_zh'],'name_ja':candidate['name_ja'],'aliases':candidate['aliases']}).json()
        assert actor['name_ja']=='桃乃木かな'
        settings=client.get('/api/settings').json(); settings['translation_provider']='bing';settings['sources']=['javbus']
        assert client.put('/api/settings',json=settings).status_code==200
        assert client.post('/api/refresh',json={'mode':'quick','actor_id':actor['id'],'site_token':site_permission(client)}).status_code==428
        job=client.app.state.jobs.start('quick',actor['id'])
        for _ in range(1000):
            result=client.get('/api/jobs/'+job['id']).json()
            if result['state'] not in {'queued','running'}: break
            threading.Event().wait(0.01)
        assert result['state']=='completed' and result['translation_success']==3
        assert client.get('/api/works',params={'actor_id':actor['id'],'q':'中文'}).json()['total']==1
        assert client.put('/api/works/DEMO-001/titles',json={'title_zh':'人工校对中文','title_ja':'校正した日本語'}).status_code==200
        saved=client.get('/api/works',params={'actor_id':actor['id']}).json()['items'][0]
        assert saved['title_translation_status']=='manual'
        assert client.put('/api/works/DEMO-001/titles',json={'title_zh':' ','title_ja':'日文'}).status_code==422
