import asyncio,time
from types import SimpleNamespace
import pytest
from studio_task_fixtures import client,env,wait

def start(env,kind='actor_work_sync'):
    c,s,a=env
    async def running(ctx,args):
        ctx.progress(2,10,'测试中的资料任务')
        while True:await asyncio.sleep(.01);await ctx.checkpoint()
    s.task_hub.register(kind,running)
    return c.post('/api/studio/actors/'+str(a['id'])+'/sync-works',json={}).json()

def test_conflict_reports_task_actor_progress_and_cancel_allows_restart(env):
    c,s,a=env;task=start(env)
    items=c.get('/api/studio/task-conflicts').json()['items']
    item=next(t for t in items if t['id']==task['id'])
    assert item['name']=='补齐演员作品' and item['actors'][0]['name']=='测试演员'
    assert item['done']==2 and item['total']==10 and item['engine']=='managed'
    conflict=c.post(f"/api/studio/actors/{a['id']}/catalog-scan",json={})
    assert conflict.status_code==409 and conflict.json()['detail']['code']=='task_conflict'
    assert conflict.json()['detail']['tasks'][0]['id']==task['id']
    assert c.post('/api/studio/tasks/'+task['id']+'/control',json={'action':'cancel'}).status_code==200
    assert wait(c,task)['state']=='cancelled'
    assert not c.get('/api/studio/task-conflicts').json()['items']
    async def done(ctx,args):return {'message':'完成'}
    s.task_hub.register('actor_catalog_scan',done)
    new=c.post(f"/api/studio/actors/{a['id']}/catalog-scan",json={})
    assert new.status_code==202 and wait(c,new.json())['state']=='completed'
    assert c.post('/api/studio/tasks/'+task['id']+'/control',json={'action':'cancel'}).status_code==200

def test_declining_does_not_cancel_worker_and_other_actor_remains_visible(env):
    c,s,a=env;task=start(env)
    for _ in range(3):assert c.get('/api/studio/task-conflicts').json()['items']
    assert c.get('/api/studio/tasks/'+task['id']).json()['state']=='running'
    c.post('/api/studio/tasks/'+task['id']+'/control',json={'action':'cancel'});wait(c,task)

def test_finished_worker_with_stale_payload_is_not_busy(env):
    c,s,a=env
    async def done(ctx,args):return {}
    s.task_hub.register('actor_catalog_scan',done)
    task=c.post(f"/api/studio/actors/{a['id']}/catalog-scan",json={}).json();wait(c,task)
    completed=s.task_hub.get(task['id'])
    s.task_hub.save({**completed,'state':'running'})
    assert not c.get('/api/studio/task-conflicts').json()['items']
    s.task_hub.save(completed)

def test_cancel_paused_task_releases_actor(env):
    c,s,a=env;task=start(env)
    c.post('/api/studio/tasks/'+task['id']+'/control',json={'action':'pause'})
    assert c.get('/api/studio/task-conflicts').json()['items'][0]['state']=='paused'
    c.post('/api/studio/tasks/'+task['id']+'/control',json={'action':'cancel'})
    assert wait(c,task)['state']=='cancelled'

def test_snapshot_masks_credentials(env):
    c,s,a=env;task=start(env)
    ctx=s.task_hub.contexts[task['id']];ctx.data['message']='Cookie: PRIVATE_CREDENTIAL'
    assert 'PRIVATE_CREDENTIAL' not in c.get('/api/studio/task-conflicts').text
    c.post('/api/studio/tasks/'+task['id']+'/control',json={'action':'cancel'});wait(c,task)

def test_metadata_and_legacy_engines_include_actor_and_correct_controls(env,monkeypatch):
    c,s,a=env;metadata=s.metadata
    metadata.live['fixture-meta']={'id':'fixture-meta','state':'running','codes':['DEMO-001'],'done':1,'total':3,'message':'补全资料'}
    metadata.tasks['fixture-meta']=SimpleNamespace(done=lambda:False)
    monkeypatch.setattr(s.jobs,'status',lambda:{'id':'fixture-legacy','state':'cancelling','actor_ids':[a['id']],'processed':2,'detail_total':4,'message':'正在停止'})
    try:
        items=c.get('/api/studio/task-conflicts').json()['items'];assert {t['engine'] for t in items}=={'metadata','legacy'}
        assert all(t['actors'][0]['id']==a['id'] for t in items)
        assert next(t for t in items if t['engine']=='legacy')['total']==4
    finally:metadata.live.pop('fixture-meta');metadata.tasks.pop('fixture-meta')
