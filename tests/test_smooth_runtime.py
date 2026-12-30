import asyncio,sqlite3,threading,time
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from app.metasources.r18local import R18Local
from app.request_manager import REFRESH
from app.models import Work
from test_private_sources import private_file
from test_work_management import manager
from test_cover_fallback import Context


def test_readonly_actor_pages_group_once_keep_order_tags_and_check_identity(private_file):
    with sqlite3.connect(private_file) as con:
        for i in range(3,208):
            cid=f'demo{i:05d}';con.execute("INSERT INTO derived_video VALUES(?,?,?,?,'2026-03-01',100,1,1,1,'','','','','digital')",(cid,f'DEMO-{i:03d}','作品','Work'))
            con.execute('INSERT INTO derived_video_actress VALUES(?,1)',(cid,));con.execute('INSERT INTO derived_video_category VALUES(?,1)',(cid,))
    before=private_file.read_bytes();adapter=R18Local({'database_path':str(private_file)});original=adapter.read;sql=[]
    @contextmanager
    def traced():
        with original() as con:con.set_trace_callback(sql.append);yield con
    adapter.read=traced
    pages=[adapter.actor_catalog('actress:1',['演员甲'],page) for page in [1,2,3]]
    assert [len(p['items']) for p in pages]==[100,100,7]
    assert all(p['total']==207 for p in pages) and pages[0]['has_more'] and not pages[-1]['has_more']
    codes=[w['dvd_id'] for p in pages for w in p['items']];assert len(codes)==len(set(codes))==207
    assert codes[:2]==['DEMO-207','DEMO-206'] and codes[-2:]==['DEMO-002','DEMO-001']
    assert all(w['genres']==['旅行'] for p in pages for w in p['items'])
    assert sum('WITH chosen AS' in statement for statement in sql)==1
    import pytest
    with pytest.raises(Exception,match='身份'):adapter.actor_catalog('actress:1',['另一位演员'],2)
    assert private_file.read_bytes()==before


def test_directory_cache_invalidated_when_private_file_changes(private_file):
    adapter=R18Local({'database_path':str(private_file)})
    assert adapter.actor_catalog('actress:1',['演员甲'])['total']==2
    with sqlite3.connect(private_file) as con:con.execute("DELETE FROM derived_video_actress WHERE content_id='demo00002'")
    assert adapter.actor_catalog('actress:1',['演员甲'])['total']==1


def test_http_audit_does_not_block_health_requests(manager,monkeypatch):
    client,app,_,_=manager;actor=app.state.db.ensure_actor('测试演员甲')
    from app import studio_common
    original=studio_common.audit;entered=threading.Event();release=threading.Event()
    def audit(con,action,*args,**kwargs):
        if action=='http.PATCH':entered.set();assert release.wait(10)
        return original(con,action,*args,**kwargs)
    monkeypatch.setattr(studio_common,'audit',audit)
    with ThreadPoolExecutor(max_workers=2) as pool:
        update=pool.submit(client.patch,f"/api/studio/actors/{actor['id']}",json={'notes':'保留审计'})
        try:
            assert entered.wait(10)
            health=pool.submit(client.get,'/api/health').result(timeout=2)
            assert health.status_code==200
        finally:release.set()
        assert update.result(timeout=10).status_code==200
    with app.state.db.connect() as con:assert con.execute("SELECT count(*) FROM audit_log WHERE action='http.PATCH'").fetchone()[0]>0


def test_cover_fill_reuses_cache_context_but_explicit_refresh_still_refreshes(manager,monkeypatch):
    client,app,pages,_=manager;actor=app.state.db.ensure_actor('测试演员甲');seen=[]
    import io
    from PIL import Image
    buffer=io.BytesIO();Image.new('RGB',(1600,1000),'#334455').save(buffer,'PNG');raw=buffer.getvalue()
    def fetch(url,*args,**kwargs):seen.append(REFRESH.get());return raw,{'content-type':'image/png'},url
    pages.fetch=fetch
    for i,refresh in [(1,False),(2,True)]:
        code=f'TEST-{i:03d}'
        app.state.db.upsert(actor['id'],Work(code,'作品','https://a.example.org/'+code+'.png','https://a.example.org/detail'),None)
        token=REFRESH.set(True)
        try:
            result=asyncio.run(app.state.actor_work_tools.cover_resolver.resolve(Context(),code,refresh=refresh))
            assert result['available'] and REFRESH.get()
        finally:REFRESH.reset(token)
    assert seen==[False,True]
