import asyncio,inspect,json,sqlite3,textwrap,time
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.metasources.base import SourceRecord,ActorCredit,SourceError
from app.task_hub import TaskCancelled
from app.task_errors import safe,ItemContext
from app.work_route import WorkRoute

@pytest.fixture(scope='module')
def client(tmp_path_factory):
    with TestClient(create_app(tmp_path_factory.mktemp('batch')/'library.sqlite3')) as c:yield c

@pytest.fixture
def env(client,monkeypatch):
    s=client.app.state
    with s.db.connect() as con:con.execute('DELETE FROM works');con.execute('DELETE FROM actors')
    actor=s.db.ensure_actor('公开测试演员');calls=[]
    monkeypatch.setattr(s.multi_source,'catalog_configuration',lambda:{**s.multi_source.configuration(),'sources':{'fixture':{'enabled':True,'base_url':'https://example.org'}}})
    def details(row):
        code=row['dvd_id'];calls.append(code)
        return SourceRecord(code=code,title='公开测试作品',source='fixture',source_url='https://example.org/'+code,cover_url='https://example.org/'+code+'.jpg',release_date='2025-01-01',studio='测试制作商',duration='120',genres=['旅行'],actors=[ActorCredit(name=actor['name'])])
    async def fixture_records(route,ctx,fields,**options):
        await ctx.checkpoint()
        yield details({'dvd_id':route.code})
    monkeypatch.setattr(WorkRoute,'records_for',fixture_records)
    monkeypatch.setattr(s.multi_source,'adapter',lambda *args:SimpleNamespace(catalog_detail=details))
    monkeypatch.setattr(s.actor_work_tools.cover_resolver,'resolve',AsyncMock(return_value={}))
    monkeypatch.setattr(s.multi_source,'prepare_payload',lambda payload:payload)
    monkeypatch.setattr('app.network.send_once',Mock(side_effect=AssertionError('禁止真实网络请求')))
    entries=[{'code':f'DEMO-{i:03d}','title':'公开测试作品','origins':[{'source':'fixture','kind':'dict','row':{'dvd_id':f'DEMO-{i:03d}'},'credit':{'name':actor['name']}}]} for i in range(1,67)]
    return client,s,actor,entries,calls

def wait(c,task):
    for _ in range(1500):
        result=c.get('/api/studio/tasks/'+task['id']).json()
        if result['state'] not in {'queued','running','paused','cancelling'}:return result
        time.sleep(.01)
    raise AssertionError('测试任务超时')

def start(env):
    c,s,a,entries,calls=env
    return c.portal.call(s.task_hub.start,'actor_selected_import',{'actor_id':a['id'],'preview_id':'fixture-preview','codes':[e['code'] for e in entries],'confirmed':True,'_resume_entries':entries})

def test_exact_old_shadowing_reproduced_and_fixed(env):
    _,s,a,entries,_=env;record=s.multi_source.adapter().catalog_detail(entries[0]['origins'][0]['row']);payload=s.multi_source.merge(record.code,[record]);payload['records']=[record.public()]
    from app.metasources.service import MultiSource
    source=textwrap.dedent(inspect.getsource(MultiSource.save_work)).replace('FIELDS as SUMMARY_FIELDS','FIELDS').replace('in SUMMARY_FIELDS','in FIELDS')
    namespace=dict(MultiSource.save_work.__globals__);exec(source,namespace)
    with pytest.raises(UnboundLocalError,match='FIELDS'):
        with s.db.connect() as con:namespace['save_work'](s.multi_source,con,payload)
    assert s.db.image_work(record.code) is None
    with s.db.connect() as con:s.multi_source.save_work(con,payload)
    assert s.db.image_work(record.code)

def test_66_items_one_database_failure_and_retry_only_failed(env,monkeypatch):
    c,s,a,entries,calls=env;original=s.actor_workspace.commit_import
    def commit(payload,actor_id,origin_members=()):
        if payload['code']=='DEMO-007':raise sqlite3.OperationalError('database is locked')
        return original(payload,actor_id,origin_members)
    monkeypatch.setattr(s.actor_workspace,'commit_import',commit)
    result=wait(c,start(env));assert result['state']=='partial';assert result['done']==result['total']==66
    assert result['result']['failed']==1 and result['result']['new_count']==65
    assert len(result['result']['items'])==66;assert '数据库被锁定' in result['result']['items'][6]['message']
    with s.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==65
    monkeypatch.setattr(s.actor_workspace,'commit_import',original);calls.clear()
    retry=c.post('/api/studio/tasks/'+result['id']+'/control',json={'action':'retry'});assert retry.status_code==200,retry.text
    completed=wait(c,retry.json());assert completed['state']=='completed';assert completed['done']==completed['total']==1;assert calls==['DEMO-007']
    with s.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==66

def test_66_success_then_skip_without_network(env):
    c,s,a,entries,calls=env
    result=wait(c,start(env));assert result['state']=='completed';assert result['done']==66;assert len(calls)==66
    calls.clear();again=wait(c,start(env));assert again['done']==again['total']==66;assert again['result']['skipped']==66;assert not calls

def test_source_unavailable_one_work_does_not_stop_others(env,monkeypatch):
    c,s,a,entries,calls=env;env[3][:]=entries[:3];original=s.actor_workspace._import_selected
    async def item(ctx,args):
        if args['codes']==['DEMO-002']:raise SourceError('source_unavailable','来源处于冷却中')
        return await original(ctx,args)
    monkeypatch.setattr(s.actor_workspace,'_import_selected',item)
    result=wait(c,start(env));assert result['done']==result['total']==3;assert result['result']['new_count']==2;assert result['result']['failed']==1

def test_initialization_error_specific_and_traceback(env,monkeypatch,caplog):
    c,s,*_=env;monkeypatch.setattr(s.backups,'snapshot',Mock(side_effect=OSError('backup disk unavailable')))
    result=wait(c,start(env));assert result['state']=='failed';assert '初始化' in result['message'];assert '缓存或文件读写失败' in result['message'];assert 'Traceback' in caplog.text
    from pathlib import Path
    assert 'Traceback' in Path(s.multi_source.log_path).read_text('utf-8')

def test_nested_source_progress_does_not_replace_work_total():
    calls=[];parent=SimpleNamespace(progress=lambda **values:calls.append(values));ItemContext(parent).progress(1,2,'来源已返回')
    assert calls==[{'message':'来源已返回'}]

def test_log_redaction():
    raw='Authorization: Bearer private-secret\nCookie: secret=yes\nhttps://example.org/?token=private-secret'
    value=safe(raw);assert 'private-secret' not in value and 'secret=yes' not in value
    assert 'private-secret' not in safe("{'Cookie': 'private-secret', 'token': 'private-secret'}")

def test_partial_progress_survives_cancel(env,monkeypatch):
    c,s,a,entries,calls=env;original=s.actor_workspace._import_selected
    async def item(ctx,args):
        if args['codes']==['DEMO-003']:raise TaskCancelled()
        return await original(ctx,args)
    monkeypatch.setattr(s.actor_workspace,'_import_selected',item)
    result=wait(c,start(env));assert result['state']=='cancelled';assert result['done']==2;assert len(result['result']['items'])==2
    with s.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==2

def test_summary_branch_does_not_replace_metadata_fields(env):
    _,s,a,entries,_=env;record=s.multi_source.adapter().catalog_detail(entries[0]['origins'][0]['row']);payload=s.multi_source.merge(record.code,[record]);payload['records']=[record.public()]
    payload.update(summary_original='これは公開作品の背景を説明するための資料です。',summary_ja='これは公開作品の背景を説明するための資料です。',summary_language='ja')
    with s.db.connect() as con:s.multi_source.save_work(con,payload)
    assert s.db.image_work(record.code)
