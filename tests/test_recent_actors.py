from fastapi.testclient import TestClient
from app.main import create_app

def test_recent_actor_order_persistence_and_deleted_visibility(tmp_path):
 path=tmp_path/'library.sqlite3'
 with TestClient(create_app(path)) as c:
  a=c.post('/api/studio/actors',json={'name':'演员甲','confirmed':True}).json()['id'];b=c.post('/api/studio/actors',json={'name':'演员乙','confirmed':True}).json()['id']
  for identity in [a,b,a]:assert c.post('/api/studio/recent-actors',json={'actor_id':identity}).status_code==200
  assert [r['id'] for r in c.get('/api/studio/recent-actors').json()]==[a,b]
 with TestClient(create_app(path)) as c:
  assert [r['id'] for r in c.get('/api/studio/recent-actors').json()]==[a,b]
  c.delete('/api/studio/actors/'+str(a)+'?confirmed=true')
  assert [r['id'] for r in c.get('/api/studio/recent-actors').json()]==[b]
