from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from app.main import create_app


def test_launch_lobby_uses_local_assets_and_each_mode_has_a_return_path(tmp_path):
    with TestClient(create_app(tmp_path/'library.sqlite3')) as client:
        response=client.get('/')
        assert response.status_code==200 and response.headers['cache-control']=='no-store'
        page=BeautifulSoup(response.text,'html.parser')
        choices=page.select('#launch-lobby [data-mode-switch]')
        assert [(choice['data-mode-switch'],choice['href']) for choice in choices]==[
            ('reading','/center/home'),('cinema','/center/cinema'),('epoch','/center/epoch')]
        assert len(page.select('script[src]'))==1 and not page.select('iframe')
        assert len(client.get('/static/lobby-scenes.webp').content)<200_000
        for choice in choices:
            mode=BeautifulSoup(client.get(choice['href']).text,'html.parser')
            assert mode.select_one('script[src^="/static/mode-switch.js?"]')
            assert not mode.select_one('nav.mode-navigation')
        common=client.get('/static/mode-switch.js').text
        assert "['lobby','大厅','/']" in common
        assert page.select_one('a[data-mode-switch="epoch"]')['href']!='/center/epoch/sky'


def test_home_and_scripts_refresh_together_instead_of_using_stale_startup(tmp_path):
    with TestClient(create_app(tmp_path/'library.sqlite3')) as client:
        assert 'studio-navigation' in client.get('/center/home').text
        response=client.get('/browse')
        assert response.status_code==200
        assert response.headers['cache-control']=='no-store'
        page=BeautifulSoup(response.text,'html.parser')
        assert page.select_one('#app-status-message')
        assert page.select_one('#app-retry')
        scripts=[node['src'] for node in page.select('script[src]')]
        assert scripts
        assert any('/static/work-delete.js?' in url for url in scripts)
        for url in scripts:
            assert '?v=' in url
            script=client.get(url)
            assert script.status_code==200
            assert script.headers['cache-control']=='no-cache'
