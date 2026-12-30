import asyncio,json,sqlite3,hashlib
from threading import Event
from types import SimpleNamespace
import pytest
from pathlib import Path
from app.models import Work
from app.work_purge import WorkPurger,fingerprint
from app.work_normalization import consolidate
from test_work_management import manager,seed_delete

def test_numeric_vendor_cid_is_removed_from_cached_urls():
    assert WorkPurger.contains('https://example.org/9sone00219/9sone00219pl.jpg',{fingerprint('9SONE-219')})

def test_daily_delete_only_cleans_owned_local_data(manager):
    _,app,_,_=manager;seed_delete(app);root=app.state.db.path.parent
    url='https://example.org/owned.jpg';key=hashlib.sha256(('original:cover:'+url).encode()).hexdigest()
    with app.state.db.connect() as con:con.execute("UPDATE works SET cover_url=? WHERE code='ABC-001'",(url,))
    app.state.db.save_image('ABC-001','cover',url,url,key,'image/jpeg')
    cover=root/'images'/(key+'.img');cover.write_bytes(b'cover')
    sample=root/'samples/ABC-001/sample.jpg';sample.parent.mkdir(parents=True);sample.write_bytes(b'sample')
    prefix=root/'openlist-startup/ABC-001'/('a'*32+'.prefix');prefix.parent.mkdir(parents=True);prefix.write_bytes(b'prefix')
    snapshot=app.state.backups.snapshot();backup=root/'backups'/snapshot;original=backup.read_bytes()
    purger=app.state.work_management.purger
    preview=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']})
    app.state.work_management.apply_delete(preview['id'],True)
    progress=[];result=purger.run(progress=lambda done,total,message:progress.append((done,total)),include_backups=False)
    assert not result['errors'] and not cover.exists() and not sample.exists()
    assert prefix.exists()
    assert backup.read_bytes()==original and result['backup_files']==0
    assert progress==[(0,3),(1,3),(2,3),(3,3)] and not purger.local_pending()
    with app.state.db.connect() as con:
        assert not con.execute("SELECT 1 FROM works WHERE code='ABC-001'").fetchone()
        assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==2

def test_local_purge_stop_keeps_remaining_cleanup_for_retry(manager,monkeypatch):
    from app.task_hub import TaskCancelled
    _,app,_,_=manager;seed_delete(app);purger=app.state.work_management.purger
    preview=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']})
    app.state.work_management.apply_delete(preview['id'],True)
    gate=Event();gate.set()
    ctx=SimpleNamespace(gate=gate,cancelled=False,progress=lambda *args:None)
    original=purger.clean_network
    def stop(*args,checkpoint,**options):
        ctx.cancelled=True
        checkpoint()
    monkeypatch.setattr(purger,'clean_network',stop)
    with pytest.raises(TaskCancelled):asyncio.run(purger.task(ctx,{}))
    assert purger.local_pending()==[] and purger.local_pending(include_paused=True)==['ABC-001']
    monkeypatch.setattr(purger,'clean_network',original);ctx.cancelled=False
    assert asyncio.run(purger.task(ctx,{}))['state']=='completed'
    assert not purger.local_pending(include_paused=True)

def test_purge_removes_exclusive_image_preview_and_backup_records(manager,tmp_path):
    _,app,_,_=manager;a,b=seed_delete(app);root=app.state.db.path.parent;url='https://example.org/deleted.jpg';key=hashlib.sha256(('original:cover:'+url).encode()).hexdigest()
    with app.state.db.connect() as con:con.execute('UPDATE works SET cover_url=? WHERE code=\'ABC-001\'',(url,))
    app.state.db.save_image('ABC-001','cover',url,url,key,'image/jpeg');image=root/'images'/(key+'.img');image.write_bytes(b'owned-image')
    archive=app.state.backups.create(True)['id'];snapshot=app.state.backups.snapshot()
    preview=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']});app.state.work_management.apply_delete(preview['id'],True)
    result=app.state.work_management.purger.run()
    assert not result['errors'] and not image.exists()
    with sqlite3.connect(root/'backups'/snapshot) as con:assert not con.execute("SELECT 1 FROM works WHERE code='ABC-001'").fetchone()
    import zipfile
    with zipfile.ZipFile(root/'backups'/archive) as z:
        manifest=json.loads(z.read('manifest.json'));data=z.read('library.sqlite3');assert manifest['database_sha256']==hashlib.sha256(data).hexdigest();assert 'images/'+key+'.img' not in z.namelist()
        check=tmp_path/'check.sqlite3';check.write_bytes(data)
        with sqlite3.connect(check) as con:assert not con.execute("SELECT 1 FROM works WHERE code='ABC-001'").fetchone()
    with app.state.db.connect() as con:assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==2

def test_purge_preserves_shared_images_and_original_video_file(manager,tmp_path):
    _,app,_,_=manager;a,b=seed_delete(app);root=app.state.db.path.parent;url='https://example.org/shared.jpg';key=hashlib.sha256(('original:cover:'+url).encode()).hexdigest()
    for code in ('ABC-001','ABC-002'):
        with app.state.db.connect() as con:con.execute('UPDATE works SET cover_url=? WHERE code=?',(url,code))
        app.state.db.save_image(code,'cover',url,url,key,'image/jpeg')
    image=root/'images'/(key+'.img');image.write_bytes(b'shared-image');original=tmp_path/'ABC-001.mp4';original.write_bytes(b'original')
    app.state.library.register_local(str(original),'ABC-001')
    p=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']});app.state.work_management.apply_delete(p['id'],True)
    result=app.state.work_management.purger.run()
    assert not result['errors'] and image.exists() and original.exists()

def test_alias_consolidation_keeps_notes_actors_and_preferences(manager):
    _,app,_,_=manager;a=app.state.db.ensure_actor('演员甲');b=app.state.db.ensure_actor('演员乙')
    app.state.db.upsert(a['id'],Work('TKSNOS-001','来源别名作品','','https://example.org/old',source='one',genres=['旅行'],detail_complete=True),None)
    app.state.db.upsert(b['id'],Work('SNOS-001','规范作品','','https://example.org/new',source='two',genres=['自然'],detail_complete=True),None)
    app.state.catalog.update_preference('TKSNOS-001',{'notes':'保留旧备注','rating':8})
    app.state.catalog.update_preference('SNOS-001',{'notes':'保留新备注'})
    result=consolidate(app.state.db);assert result['merged']==1
    with app.state.db.connect() as con:
        assert con.execute('SELECT COUNT(*) FROM works').fetchone()[0]==1
        assert con.execute('SELECT COUNT(*) FROM actor_works').fetchone()[0]==2
        notes=con.execute('SELECT notes FROM work_preferences WHERE code=\'SNOS-001\'').fetchone()[0]
        assert '保留旧备注' in notes and '保留新备注' in notes
        assert not con.execute('PRAGMA foreign_key_check').fetchall()

def test_locked_image_cleanup_resumes_after_restarting_purger(manager,monkeypatch):
    _,app,_,_=manager;a,b=seed_delete(app);url='https://example.org/locked.jpg';key=hashlib.sha256(('original:cover:'+url).encode()).hexdigest();root=app.state.db.path.parent
    with app.state.db.connect() as con:con.execute('UPDATE works SET cover_url=? WHERE code=\'ABC-001\'',(url,))
    app.state.db.save_image('ABC-001','cover',url,url,key,'image/jpeg');image=root/'images'/(key+'.img');image.write_bytes(b'cached-image')
    preview=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']});app.state.work_management.apply_delete(preview['id'],True)
    original=Path.unlink
    def locked(path,*args,**kwargs):
        if path==image:raise PermissionError('in use')
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'unlink',locked);first=app.state.work_management.purger.run();assert first['errors'] and image.exists()
    monkeypatch.setattr(Path,'unlink',original);second=WorkPurger(app.state.db).run();assert not second['errors'] and not image.exists()

def test_owned_cached_video_is_removed_without_touching_original_files(manager):
    _,app,_,_=manager;a,b=seed_delete(app);root=app.state.db.path.parent;directory=root/'video_cache';directory.mkdir();video=directory/'owned-cache.mp4';video.write_bytes(b'cached-video')
    app.state.library.register_local(str(video),'ABC-001')
    p=app.state.work_management.preview_delete({'kind':'codes','codes':['ABC-001']});app.state.work_management.apply_delete(p['id'],True)
    result=app.state.work_management.purger.run();assert not result['errors'] and not video.exists()
