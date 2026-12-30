import asyncio
from io import BytesIO
import os
import sqlite3
from PIL import Image

from app.system_diagnostics import recent_errors
from test_studio import studio


def test_cached_cover_revalidates_without_loading_work_detail(studio,monkeypatch):
    client,app,db,*_=studio
    raw=BytesIO()
    Image.new('RGB',(36,24),'#202e27').save(raw,'PNG')
    app.state.library.cache_cover('DEMO-001',raw.getvalue(),'https://example.invalid/cover')

    def unexpected(*args):
        raise AssertionError('cover must not build the full detail payload')

    monkeypatch.setattr(app.state.library,'work',unexpected)
    url='/api/library/works/demo-001/cover'
    first=client.get(url)
    assert first.status_code==200 and first.content.startswith(b'\x89PNG')
    cached=client.get(url,headers={'If-None-Match':first.headers['etag']})
    assert cached.status_code==304 and not cached.content
    assert 'private' in cached.headers['cache-control']
    assert client.get('/api/library/works/MISSING-001/cover').status_code==404


def test_diagnostics_redacts_raw_error_and_reads_local_state(studio):
    client,app,db,*_=studio
    app.state.multi_source.logger.error('Network timeout password=never-expose-this')
    response=client.get('/api/studio/system-diagnostics')
    assert response.status_code==200
    assert 'never-expose-this' not in response.text
    assert 'Network timeout' not in response.text
    result=response.json()
    assert result['services']['library']=='available'
    assert result['tasks']=={}
    assert {'category','time','level'}==set(result['errors'][0])
    assert any(row['label']=='封面、剧照和头像' for row in result['caches'])


def test_diagnostic_errors_ignore_continuation_lines(tmp_path):
    log=tmp_path/'online.log'
    log.write_text('2026-12-02 01:02:03,456 ERROR password=secret\ntraceback contains a secret\n',encoding='utf-8')
    assert recent_errors(log)==[{'time':'2026-12-02 01:02:03,456','level':'ERROR','category':'后台处理'}]


def test_managed_tasks_merge_active_duplicates_keep_history_and_release_references(tmp_path):
    from app.database import Database
    from app.task_hub import TaskHub

    async def scenario():
        hub=TaskHub(Database(tmp_path/'library.sqlite3'))
        barrier=asyncio.Event()

        async def handler(ctx,args):
            await barrier.wait()
            return {'completed':args['code']}

        hub.register('test',handler)
        first=await hub.start('test',{'code':'DEMO-001'})
        second=await hub.start('test',{'code':'DEMO-001'})
        assert first['id']==second['id']
        worker=hub.tasks[first['id']]
        barrier.set()
        await worker
        await asyncio.sleep(0)
        assert not hub.tasks and not hub.contexts
        saved=hub.get(first['id'])
        assert saved['state']=='completed' and saved['result']=={'completed':'DEMO-001'}

    asyncio.run(scenario())


def test_r18_catalog_cache_reuses_page_ids_and_invalidates_on_replacement(tmp_path):
    from contextlib import closing
    from app.metasources.r18local import catalog_row_ids

    path=tmp_path/'r18.db'
    base=' FROM derived_video w JOIN derived_video_actor l ON l.content_id=w.content_id WHERE l.actor_id=?'

    def make(target,rows):
        with closing(sqlite3.connect(target)) as con:
            con.executescript('''CREATE TABLE derived_video(content_id,dvd_id,release_date);
                                 CREATE TABLE derived_video_actor(content_id,actor_id);''')
            con.executemany('INSERT INTO derived_video VALUES (?, ?, ?)',rows)
            con.executemany('INSERT INTO derived_video_actor VALUES (?, 1)',[(row[0],) for row in rows])
            con.commit()

    make(path,[('a','DEMO-1','2022-01-01')])
    trace=[]
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        con.set_trace_callback(trace.append)
        assert catalog_row_ids(con,path,'actor','1',base)==(1,)
        assert catalog_row_ids(con,path,'actor','1',base)==(1,)
    assert sum(sql.startswith('WITH chosen') for sql in trace)==1
    fresh=tmp_path/'fresh.db'
    make(fresh,[('a','DEMO-1','2022-01-01'),('b','DEMO-2','2023-01-01')])
    os.replace(fresh,path)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        assert catalog_row_ids(con,path,'actor','1',base)==(2,1)
