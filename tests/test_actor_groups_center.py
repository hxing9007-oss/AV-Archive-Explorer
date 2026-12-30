from fastapi.testclient import TestClient
from app.main import create_app

def test_groups_filter_membership_and_delete_preserve_actors(tmp_path):
 with TestClient(create_app(tmp_path/'library.sqlite3')) as c:
  a=c.post('/api/studio/actors',json={'name':'演员甲','confirmed':True}).json();b=c.post('/api/studio/actors',json={'name':'演员乙','confirmed':True}).json()
  g=c.post('/api/groups',json={'name':'我的精选'}).json()
  assert c.patch('/api/actors/'+str(a['id']),json={'group_ids':[g['id']]}).status_code==200
  assert [r['id'] for r in c.get('/api/studio/actors',params={'group_id':g['id']}).json()['items']]==[a['id']]
  assert [r['id'] for r in c.get('/api/studio/actors',params={'group_id':0}).json()['items']]==[b['id']]
  assert c.get('/api/groups').json()[0]['actor_count']==1
  assert c.put('/api/groups/'+str(g['id']),json={'name':'重新命名'}).status_code==200
  assert c.delete('/api/groups/'+str(g['id'])).status_code==200
  assert c.get('/api/studio/actors').json()['total']==2
  assert c.get('/api/studio/actors',params={'group_id':0}).json()['total']==2
