import ctypes,json,os,socket,subprocess,sys,time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from desktop import Backend


def test_health_advertises_features_instead_of_a_minor_version_allowlist(tmp_path):
    with TestClient(create_app(tmp_path/'library.sqlite3')) as c:
        health=c.get('/api/health').json()
        assert {'studio','actor_avatars','actor_work_sync'}.issubset(health['capabilities'])
        script=c.get('/static/studio.js').text
        assert 'health.capabilities' in script and '/^8\\.[1234]\\./' not in script


@pytest.mark.skipif(os.name!='nt',reason='Windows desktop lifecycle')
def test_close_before_start_cannot_spawn_a_late_service(tmp_path):
    backend=Backend(tmp_path);assert backend.stop()
    with pytest.raises(RuntimeError,match='关闭'):backend.start()
    assert backend.process is None and not backend.session.exists()


@pytest.mark.skipif(os.name!='nt',reason='Windows desktop lifecycle')
def test_owned_backend_exits_and_releases_port_and_stops_idempotently(tmp_path):
    backend=Backend(tmp_path)
    try:
        url=backend.start();port=int(url.rsplit(':',1)[1]);process=backend.process
        assert backend.stop() and process.poll() is not None
        assert backend.stop()
        with socket.socket() as sock:assert sock.connect_ex(('127.0.0.1',port))!=0
        assert not backend.session.exists()
    finally:backend.stop()


@pytest.mark.skipif(os.name!='nt',reason='Windows desktop lifecycle')
def test_os_reaps_backend_if_desktop_owner_is_terminated(tmp_path):
    state=tmp_path/'child.json'
    script="from desktop import Backend;from pathlib import Path;import json,time,os;b=Backend(Path("+repr(str(tmp_path))+"));u=b.start();Path("+repr(str(state))+").write_text(json.dumps({'owner':os.getpid(),'pid':b.service_pid,'url':u}));time.sleep(60)"
    owner=subprocess.Popen([sys.executable,'-c',script],cwd=Path(__file__).resolve().parents[1],creationflags=subprocess.CREATE_NO_WINDOW)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[ctypes.c_uint32,ctypes.c_int,ctypes.c_uint32];kernel.OpenProcess.restype=ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_uint32];kernel.WaitForSingleObject.restype=ctypes.c_uint32
    kernel.CloseHandle.argtypes=[ctypes.c_void_p];kernel.TerminateProcess.argtypes=[ctypes.c_void_p,ctypes.c_uint32];handle=None;owner_handle=None
    try:
        deadline=time.monotonic()+30
        while not state.exists() and time.monotonic()<deadline:
            assert owner.poll() is None,'后台测试父进程意外退出';time.sleep(.1)
        assert state.exists(),'后台测试未能启动';child=json.loads(state.read_text());handle=kernel.OpenProcess(0x00100000,False,child['pid']);assert handle
        owner_handle=kernel.OpenProcess(0x00100000|0x0001,False,child['owner']);assert owner_handle
        assert kernel.TerminateProcess(owner_handle,1);owner.wait(timeout=5)
        assert kernel.WaitForSingleObject(handle,5000)==0,'桌面所有者退出后后台未结束'
        deadline=time.monotonic()+2
        while True:
            with socket.socket() as sock:closed=sock.connect_ex(('127.0.0.1',int(child['url'].rsplit(':',1)[1])))!=0
            if closed:break
            assert time.monotonic()<deadline,'服务退出后端口仍在监听';time.sleep(.05)
    finally:
        if owner.poll() is None:owner.kill();owner.wait(timeout=5)
        if handle:kernel.CloseHandle(handle)
        if owner_handle:kernel.CloseHandle(owner_handle)
