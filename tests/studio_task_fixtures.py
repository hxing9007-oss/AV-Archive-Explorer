import time
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.models import Work


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with TestClient(create_app(tmp_path_factory.mktemp('studio-task-tests')/'library.sqlite3')) as c:yield c


@pytest.fixture
def env(client,monkeypatch):
    app=client.app
    with app.state.db.connect() as con:
        con.execute('DELETE FROM review_previews');con.execute('DELETE FROM works');con.execute('DELETE FROM actors')
    actor=app.state.actor_center.create_manual('测试演员',['公开别名'],confirmed=True)
    app.state.db.upsert(actor['id'],Work('DEMO-001','本地最新','','https://example.org/one',release_date='2026-10-01'),None)
    monkeypatch.setattr(app.state.multi_source.private_sources,'options',lambda:None)
    monkeypatch.setattr('app.network.send_once',lambda *a,**k:(_ for _ in ()).throw(AssertionError('不得发送真实网络请求')))
    return client,app.state,actor


def wait(c,task):
    for _ in range(600):
        d=c.get('/api/studio/tasks/'+task['id']).json()
        if d['state'] not in ['queued','running','paused','cancelling']:return d
        time.sleep(.01)
    raise AssertionError('任务未完成')
