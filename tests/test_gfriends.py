import io
import json
import time
from urllib.parse import unquote

from fastapi.testclient import TestClient
from PIL import Image

from app.database import Database
from app.gfriends import CDN, RAW, Gfriends, match_portraits, parse_index, portrait_key
from app.main import create_app
from app.metadata import MetadataError


INDEX = json.dumps({
    'Information': {'Timestamp': 1234567},
    'Content': {
        'z-Low': {'测试美纪.jpg': 'テスト美紀.jpg?t=100', 'テスト美紀.jpg': 'テスト美紀.jpg?t=100'},
        '0-厂牌 %(样本)': {
            '測試美紀.jpg': 'テスト美紀-2.jpg?t=200',
            'Confirmed Alias.jpg': 'テスト美紀-2.jpg?t=200',
            'テスト美紀-2.jpg': 'テスト美紀-2.jpg?t=200',
            '不安全.jpg': '../不安全.jpg?t=300',
        }
    },
}, ensure_ascii=False).encode()


def jpeg(size):
    image = io.BytesIO()
    Image.new('RGB', size, '#607880').save(image, 'JPEG')
    return image.getvalue()


def test_index_alias_real_filename_and_shared_alias():
    index, count = parse_index(INDEX)
    names = ['测试美纪', 'Confirmed Alias', 'テスト美紀']
    owners = {portrait_key(name): {1} for name in names}
    candidates = match_portraits(index, names, owners, 1)
    assert count == len(candidates) == 2
    assert candidates[0].timestamp == '200'
    assert unquote(candidates[0].url(CDN)).endswith('/Content/0-厂牌 %(样本)/テスト美紀-2.jpg?t=200')
    assert not index.get(portrait_key('不安全'))
    assert not match_portraits(index, ['测试美纪'], {**owners, portrait_key('テスト美紀'): {2}}, 1)
    assert not match_portraits(index, names, {portrait_key(name): {1, 2} for name in names}, 1)


def test_cache_restart_failed_refresh_and_mirror_fallback(tmp_path):
    db = Database(tmp_path / 'library.sqlite3')
    calls = []

    def fetch(url, limit):
        calls.append(url)
        if url.startswith(RAW):
            raise MetadataError('网络超时', 504)
        if url.endswith('Filetree.json'):
            return INDEX, {}, url
        return jpeg((500, 620)), {}, url

    repo = Gfriends(db, None, fetch)
    assert repo.index()
    assert len(calls) == 2
    assert Gfriends(db, None, fetch).index()
    assert len(calls) == 2
    def blocked(url, limit):
        calls.append(url)
        raise MetadataError('HTTP 403', 403)
    other = Gfriends(db, None, blocked)
    assert other.index(refresh=True)
    assert len(calls) == 3 and other.status()['state'] == 'cached'
    other.status(enabled=False)
    assert not other.index() and len(calls) == 3


def test_public_panel_api_completes_missing_and_preserves_existing(tmp_path, monkeypatch):
    def wait(client, response):
        assert response.status_code == 202
        key = response.json()['id']
        for _ in range(160):
            result = client.get('/api/studio/tasks/' + key).json()
            if result['state'] not in {'queued', 'running'}:
                assert result['state'] == 'completed', result
                return result
            time.sleep(.025)
        raise AssertionError('头像任务未完成')

    app = create_app(tmp_path / 'library.sqlite3')
    path = '/api/studio/avatar-sources/gfriends'
    with TestClient(app) as client:
        db = app.state.db
        actor = db.ensure_actor('测试美纪')
        existing = db.ensure_actor('保留演员')
        key = 'd' * 64
        (tmp_path / 'images' / (key + '.img')).write_bytes(jpeg((360, 460)))
        with db.connect() as con:
            con.execute('INSERT INTO actor_profiles(actor_id,avatar_key) VALUES(?,?)', (existing['id'], key))
        repo = app.state.actor_avatars.gfriends
        calls = []

        def fetch(url, limit):
            calls.append(url)
            body = INDEX if url.endswith('Filetree.json') else jpeg((680, 800) if '-2.jpg' in url else (300, 400))
            return body, {}, url

        monkeypatch.setattr(repo, 'fetch', fetch)
        assert client.get(path).json()['state'] == 'unchecked'
        assert client.put(path, json={'enabled': False}).json()['enabled'] is False
        assert client.put(path, json={'enabled': True}).json()['enabled'] is True
        assert wait(client, client.post(path + '/check'))['result']['count'] == 2
        task = wait(client, client.post('/api/studio/actor-avatars', json={}))
        result = task['result']
        assert task['done'] == task['total'] == 2
        assert (result['downloaded'], result['cached'], result['failed']) == (1, 1, 0)
        assert result['items'][0]['short_side'] == 680
        row = client.get('/api/studio/actors/' + str(actor['id'])).json()
        assert client.get(row['avatar_image']).status_code == 200
        assert client.get('/api/studio/actors/' + str(existing['id'])).json()['avatar_key'] == key
        assert len(calls) == 3
        assert wait(client, client.post('/api/studio/actor-avatars', json={}))['result']['cached'] == 2
        assert len(calls) == 3
