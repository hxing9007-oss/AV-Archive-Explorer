from app.models import Work
from test_work_management import manager,seed_delete


def prepare(app):
    a,b=seed_delete(app)
    for code,tags in [('ABC-009',['タグ甲']),('OTHER-010',[])]:
        app.state.db.upsert(b['id'],Work(code,'其他演员作品','','https://example.org/'+code,genres=tags,detail_complete=True),None)
    return a,b


def test_actor_scoped_tag_and_prefix_preview_never_includes_other_only_works(manager):
    c,app,_,_=manager;a,b=prepare(app)
    for criteria,expected in [({'kind':'tags','mode':'include','tags':['中文甲']},{'ABC-001'}),
                              ({'kind':'tags','mode':'exclude','tags':['保留标签']},{'ABC-001','DEF-003'}),
                              ({'kind':'prefix','prefix':'abc-'},{'ABC-001','ABC-002'})]:
        response=c.post('/api/studio/works/delete-preview',json={**criteria,'actor_id':a['id']})
        assert response.status_code==200,response.text
        result=response.json();assert {r['code'] for r in result['sample']}==expected
        assert result['criteria']['actor_id']==a['id'] and result['shared_count']==1
    global_result=c.post('/api/studio/works/delete-preview',json={'kind':'prefix','prefix':'ABC-'}).json()
    assert global_result['count']==3
    assert c.post('/api/studio/works/delete-preview',json={'kind':'prefix','prefix':'ABC-','actor_id':0}).status_code==422
    assert c.post('/api/studio/works/delete-preview',json={'kind':'prefix','prefix':'ABC-','actor_id':999999}).status_code==404


def test_actor_delete_requires_confirmation_keeps_other_works_and_reports_shared_deletion(manager):
    c,app,_,_=manager;a,b=prepare(app)
    preview=c.post('/api/studio/works/delete-preview',json={'actor_id':a['id'],'kind':'tags','mode':'exclude','tags':['保留标签']}).json()
    url='/api/studio/works/delete-preview/'+preview['id']+'/apply'
    assert preview['count']==2 and preview['shared_count']==1 and preview['actor_count']==2
    assert c.post(url,json={}).status_code==428
    result=c.post(url,json={'confirmed':True});assert result.status_code==200,result.text
    assert result.json()['deleted']==2 and result.json()['cleanup_task']
    assert 'safety_backup' not in result.json()
    with app.state.db.connect() as con:
        assert {r[0] for r in con.execute('SELECT code FROM works')}=={'ABC-002','ABC-009','OTHER-010'}
        assert con.execute('SELECT COUNT(*) FROM actors').fetchone()[0]==2
        assert not con.execute('PRAGMA foreign_key_check').fetchall()
    assert c.post(url,json={'confirmed':True}).status_code==409


def test_actor_scope_is_revalidated_when_membership_or_actor_state_changes(manager):
    c,app,_,_=manager;a,b=prepare(app)
    values={'actor_id':a['id'],'kind':'prefix','prefix':'ABC-'}
    preview=c.post('/api/studio/works/delete-preview',json=values).json()
    with app.state.db.connect() as con:con.execute('INSERT INTO actor_works VALUES(?,?)',(a['id'],'ABC-009'))
    assert c.post('/api/studio/works/delete-preview/'+preview['id']+'/apply',json={'confirmed':True}).status_code==409
    preview=c.post('/api/studio/works/delete-preview',json=values).json()
    app.state.db.delete_actor(a['id'])
    assert c.post('/api/studio/works/delete-preview/'+preview['id']+'/apply',json={'confirmed':True}).status_code==409
    assert c.post('/api/studio/works/delete-preview',json=values).status_code==409
    with app.state.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==5
