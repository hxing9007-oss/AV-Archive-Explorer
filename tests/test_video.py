import base64
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import Database
from app.main import create_app
from app.models import Work
from app.video import LinkVerifier, VideoLibrary, checked_url, codes_in_name


def seed(path):
    db=Database(path);actor=db.ensure_actor('测试演员')
    for code in ('ABC-123','ABC-124','ABC-125'):
        db.upsert(actor['id'],Work(code=code,title='测试资料 '+code,cover_url='',detail_url='https://example.org/'+code,source='javbus'),None)
    return db,actor


class Verifier(LinkVerifier):
    def fetch(self,url):
        if 'expired' in url:return 404,{},b''
        if 'login' in url:return 403,{},b''
        if 'html' in url:return 200,{'content-type':'text/html'},b'<html>login</html>'
        if '.m3u8' in url:return 200,{'content-type':'application/vnd.apple.mpegurl'},b'#EXTM3U\n'
        return 206,{'content-type':'video/mp4','accept-ranges':'bytes'},b'\x00\x00\x00\x18ftypmp42'




@pytest.mark.parametrize('name',['ABC-123.mp4','abc123.mkv','ABC_123_1080P.mp4','[HD]ABC-123.mp4','ABC 123-CD1.avi'])
def test_filename_normalization(name):
    assert 'ABC-123' in codes_in_name(name)


def test_candidate_ranking_ambiguity_boundary_and_no_auto_bind(tmp_path):
    db,actor=seed(tmp_path/'db.sqlite3');service=VideoLibrary(db)
    for name in ('ABC-123.mp4','ABC123.mkv','ABC-123-ABC-124.mp4','ABC-1234.mp4'):
        service.save_file({'name':name})
    found=service.candidates('ABC-123')
    assert len(found)==3 and found[0]['name']=='ABC-123.mp4'
    assert found[-1]['ambiguous'] and found[-1]['score']<found[0]['score']
    assert not service.bindings('ABC-123')
    service.save_file({'name':'ABC-123-other.mp4','code':'ABC-124'})
    conflict=[item for item in service.candidates('ABC-123') if item['name']=='ABC-123-other.mp4'][0]
    assert conflict['ambiguous'] and conflict['score']==65


def test_binding_persistence_replace_unbind_and_filter_before_pagination(tmp_path):
    path=tmp_path/'db.sqlite3';db,actor=seed(path);service=VideoLibrary(db)
    first=service.save_file({'name':'ABC-123.mp4','official_url':'https://example.org/document/test'})
    second=service.save_file({'name':'ABC-123-CD2.mkv'})
    service.bind('ABC-123',first);service.bind('ABC-123',second)
    assert len(service.bindings('ABC-123'))==2
    assert len(VideoLibrary(Database(path)).bindings('ABC-123'))==2
    assert db.works(actor['id'],page_size=1,video_status='linked')['total']==1
    assert db.works(actor['id'],page_size=1,video_status='unlinked')['total']==2
    assert db.works(actor['id'],video_status='linked')['items'][0]['video_bindings'][0]['name']=='ABC-123.mp4'
    service.bind('ABC-123',second,replace=True)
    assert len(service.bindings('ABC-123'))==1
    with db.connect() as con: con.execute('DELETE FROM work_video_links')
    assert db.works(actor['id'],video_status='unlinked')['total']==3
    assert service.file(first)['name']=='ABC-123.mp4'


def test_import_csv_json_atomic_dedup_no_non_video(tmp_path):
    db,_=seed(tmp_path/'db.sqlite3');service=VideoLibrary(db)
    raw='\ufeffname,file_id,official_url\nABC-123.mp4,F1,https://example.org/document/test'
    assert service.import_list(raw,'csv')['added']==1
    assert service.import_list(raw,'csv')['existing']==1
    with pytest.raises(ValueError):service.import_list(json.dumps([{'name':'ABC-124.mp4'},{'name':'password.txt'}]),'json')
    with db.connect() as con:assert con.execute('SELECT COUNT(*) FROM video_files').fetchone()[0]==1
    assert service.import_list('{"files":[{"name":"ABC124.mkv"}]}','json')['added']==1






def test_verification_status_and_private_target_guard(tmp_path):
    db,_=seed(tmp_path/'db.sqlite3');service=VideoLibrary(db,Verifier())
    cases=[('https://media.example/expired.mp4','expired'),('https://media.example/login.mp4','login_required'),
           ('https://media.example/html.mp4','unavailable'),('https://media.example/video.mp4','media_ready'),
           ('https://media.example/video.m3u8','media_ready')]
    for index,(url,status) in enumerate(cases):
        file=service.save_file({'name':f'ABC-{index+100}.mp4','media_url':url})
        assert service.verify(file)['status']==status
        assert service.file(file)['verification_status']==status
    assert LinkVerifier().check({'media_url':'http://127.0.0.1/private','official_url':''})['status']=='unavailable'
    assert LinkVerifier().check({'media_url':'http://[::1]/private','official_url':''})['status']=='unavailable'






