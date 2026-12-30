import asyncio,json
from fastapi.testclient import TestClient
from app.main import create_app
from app.database import Database
from app.display_settings import DetailCoverSettings,SampleVisibilitySettings


def test_default_independence_and_restart_persistence(tmp_path):
    path=tmp_path/'library.sqlite3';cover='/api/studio/detail-cover-settings';sample='/api/studio/sample-visibility-settings'
    with TestClient(create_app(path)) as c:
        assert c.get(cover).json()['hidden'] and c.get(sample).json()['hidden']
        c.put(cover,json={'hidden':False})
        assert c.get(sample).json()['hidden']
        c.put(sample,json={'hidden':False})
        c.put(cover,json={'hidden':True})
        assert not c.get(sample).json()['hidden'] and c.get(cover).json()['hidden']
        assert c.put(sample,json={'hidden':'false'}).status_code==422
    with TestClient(create_app(path)) as c:
        assert not c.get(sample).json()['hidden'] and c.get(cover).json()['hidden']
        c.put(sample,json={'hidden':True});assert c.get(cover).json()['hidden']


def test_legacy_cover_value_is_not_used_for_new_sample_default(tmp_path):
    db=Database(tmp_path/'library.sqlite3')
    async def scenario():
        cover=DetailCoverSettings(db);sample=SampleVisibilitySettings(db)
        await cover.update(False)
        assert sample.get()['hidden'] and not cover.get()['hidden']
        assert cover.key!=sample.key and cover.subscribers is not sample.subscribers
        await sample.update(False);await cover.update(True)
        assert not sample.get()['hidden']
        await sample.close();assert not cover.closed
    asyncio.run(scenario())
