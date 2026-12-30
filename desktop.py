"""Windows 桌面入口。窗口只管理自己启动的后端进程。"""
from __future__ import annotations

from project_runtime import DEFAULT_DATA_DIR, LEGACY_DATA_DIR, PROJECT_ROOT, within_project, core_location

import argparse
from contextlib import closing
import ctypes
from ctypes import wintypes
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from desktop_lifecycle import BackendJob
from fastapi import Request,HTTPException

VERSION='8.58.0'


def atomic_json(path,values):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(values,ensure_ascii=False,indent=2),'utf-8');temporary.replace(path)


def read_json(path):
    try:return json.loads(Path(path).read_text('utf-8'))
    except (OSError,ValueError):return {}


def default_data_dir():return DEFAULT_DATA_DIR


def migrate_legacy(source,target):
    """全目录校验迁移，SQLite 先备份；源文件由迁移器保留。"""
    from storage_migration import migrate_storage
    return bool(migrate_storage(source,target))


class SingleInstance:
    def __init__(self,data_dir):
        self.kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        for name,args,result in [('CreateMutexW',[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR],wintypes.HANDLE),
            ('CreateEventW',[ctypes.c_void_p,wintypes.BOOL,wintypes.BOOL,wintypes.LPCWSTR],wintypes.HANDLE),
            ('SetEvent',[wintypes.HANDLE],wintypes.BOOL),('WaitForSingleObject',[wintypes.HANDLE,wintypes.DWORD],wintypes.DWORD),
            ('CloseHandle',[wintypes.HANDLE],wintypes.BOOL)]:
            fn=getattr(self.kernel,name);fn.argtypes=args;fn.restype=result
        key=hashlib.sha256(str(Path(data_dir).resolve()).casefold().encode()).hexdigest()[:24]
        self.mutex=self.kernel.CreateMutexW(None,False,'Local\\AV-'+key)
        self.owner=ctypes.get_last_error()!=183
        self.event=self.kernel.CreateEventW(None,False,False,'Local\\AV-Activate-'+key)
        if not self.mutex or not self.event:raise RuntimeError('无法创建桌面应用单实例锁')
    def notify(self):self.kernel.SetEvent(self.event)
    def wait(self):return self.kernel.WaitForSingleObject(self.event,500)==0
    def close(self):
        self.kernel.CloseHandle(self.event);self.kernel.CloseHandle(self.mutex)


class Backend:
    def __init__(self,data_dir):
        self.data_dir=Path(data_dir).resolve();self.token=secrets.token_urlsafe(32);self.process=None;self.url=None
        self.session=self.data_dir/('.desktop-session-'+secrets.token_hex(8));self.session.mkdir(parents=True)
        self.stopping=threading.Event();self.state_lock=threading.RLock();self.stop_lock=threading.Lock();self.job=BackendJob();self.shutdown_graceful=None;self.service_pid=None
    def request_stop(self):self.stopping.set()
    def start(self):
        environment=os.environ.copy();environment.update(AV_DATA_DIR=str(self.data_dir),AV_DESKTOP_TOKEN=self.token,
            AV_PARENT_PID=str(os.getpid()),AV_READY_FILE=str(self.session/'ready.json'),PYTHONUTF8='1')
        command=[sys.executable]+([] if getattr(sys,'frozen',False) else [str(Path(__file__).resolve())])+['--serve']
        with self.state_lock:
            if self.stopping.is_set():raise RuntimeError('窗口正在关闭，不再启动后台服务')
            self.log=(self.session/'backend.log').open('wb')
            self.process=subprocess.Popen(command,env=environment,cwd=self.data_dir,stdout=self.log,stderr=self.log,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),close_fds=True)
            try:self.job.attach(self.process.pid)
            except BaseException:
                self.process.terminate();self.process.wait(timeout=5);raise
        import httpx
        with httpx.Client(trust_env=False,timeout=1) as client:
            for _ in range(300):
                if self.stopping.is_set():raise RuntimeError('窗口正在关闭，已取消服务启动')
                if self.process.poll() is not None:raise RuntimeError('本地服务启动失败，请检查数据目录权限及必要资源')
                ready=read_json(self.session/'ready.json')
                if ready.get('port'):
                    with self.state_lock:
                        if self.stopping.is_set():raise RuntimeError('窗口正在关闭，已取消服务启动')
                        if ready.get('pid') and self.service_pid!=int(ready['pid']):
                            self.job.attach(int(ready['pid']));self.service_pid=int(ready['pid'])
                    url='http://127.0.0.1:'+str(ready['port'])
                    try:
                        response=client.get(url+'/api/health');response.raise_for_status()
                        if response.json().get('version')==VERSION:
                            with self.state_lock:
                                if self.stopping.is_set():raise RuntimeError('窗口正在关闭，已取消服务启动')
                                self.url=url;return url
                    except Exception:pass
                time.sleep(.1)
        raise RuntimeError('本地服务启动超时，请检查数据目录或重新启动软件')
    def stop(self):
        self.request_stop()
        with self.stop_lock:return self._stop()
    def _stop(self):
        if self.shutdown_graceful is not None:return self.shutdown_graceful
        graceful=True
        with self.state_lock:process=self.process
        if process and process.poll() is None:
            ready=read_json(self.session/'ready.json')
            url=self.url or ('http://127.0.0.1:'+str(ready['port']) if ready.get('port') else None)
            if url:
                import httpx
                try:
                    with httpx.Client(trust_env=False,timeout=1) as client:client.post(url+'/api/desktop/shutdown',headers={'X-Desktop-Key':self.token})
                except Exception:pass
            try:process.wait(timeout=6)
            except subprocess.TimeoutExpired:
                graceful=False;self.job.close()
                try:process.wait(timeout=2)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=3)
        self.job.close()
        if hasattr(self,'log'):self.log.close()
        # 只清理本次实例生成的临时目录。
        if self.session.resolve().parent==self.data_dir and self.session.name.startswith('.desktop-session-'):
            shutil.rmtree(self.session,ignore_errors=True)
        self.shutdown_graceful=graceful
        return graceful


def serve():
    import uvicorn
    from fastapi import Request,HTTPException
    from app.main import create_app
    app=create_app();server=None
    @app.post('/api/desktop/shutdown')
    async def shutdown(request:Request):
        expected=os.environ.get('AV_DESKTOP_TOKEN','')
        if not expected or not hmac.compare_digest(request.headers.get('X-Desktop-Key',''),expected):raise HTTPException(403,'此操作仅允许桌面主进程调用')
        # Release each live preference stream before Uvicorn begins draining requests.
        # Otherwise the lifespan shutdown cannot run until its own timeout expires.
        for channel in (app.state.detail_covers,app.state.sample_visibility,app.state.actor_avatar_settings):
            await channel.close()
        server.should_exit=True;return {'state':'stopping'}
    sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(128)
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=sock.getsockname()[1],access_log=False,log_config=None,timeout_graceful_shutdown=6))
    parent=int(os.environ.get('AV_PARENT_PID','0'))
    def watch_parent():
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];kernel.WaitForSingleObject.restype=wintypes.DWORD
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x00100000,False,parent)
        if not handle:server.should_exit=True;return
        try:
            while not server.should_exit:
                if kernel.WaitForSingleObject(handle,500)==0:server.should_exit=True;break
        finally:kernel.CloseHandle(handle)
    if parent:threading.Thread(target=watch_parent,daemon=True).start()
    atomic_json(Path(os.environ['AV_READY_FILE']),{'port':sock.getsockname()[1],'pid':os.getpid()})
    try:server.run(sockets=[sock])
    finally:sock.close()


def run_desktop(args):
    import webview
    if args.self_test:
        import logging
        logging.basicConfig(level=logging.INFO)
        logging.getLogger('pywebview').setLevel(logging.DEBUG)
        webview.settings['OPEN_DEVTOOLS_IN_DEBUG']=False
    from app.config import ROOT
    bootstrap_dir=within_project(args.data_dir) if args.data_dir else default_data_dir()
    bootstrap=read_json(bootstrap_dir/'desktop.json')
    data_dir=within_project(args.data_dir or bootstrap.get('data_dir') or bootstrap_dir);data_dir.mkdir(parents=True,exist_ok=True)
    browser_dir=core_location(data_dir,'webview')
    os.environ['WEBVIEW2_USER_DATA_FOLDER']=str(browser_dir)
    instance=SingleInstance(data_dir)
    if not instance.owner:instance.notify();instance.close();return 0
    if (data_dir/'.purge-browser-cache').exists():
        from app.work_purge import clear_browser_cache
        clear_browser_cache(data_dir,browser_dir)
    if browser_dir.parent==data_dir and not (data_dir/'library.sqlite3').exists() and not args.self_test:
        candidates=[Path(bootstrap['pending_source'])] if bootstrap.get('pending_source') else []
        from project_runtime import PROJECT_ROOT
        candidates += [LEGACY_DATA_DIR,PROJECT_ROOT/'data']
        for candidate in candidates:
            # 旧开发资料目录包含新默认目录，先迁至同级中转目录再发布。
            if candidate.resolve()==(PROJECT_ROOT/'data').resolve() and candidate.resolve().is_relative_to(data_dir.resolve().parent):
                temporary=PROJECT_ROOT/('.migration-'+secrets.token_hex(8))
                if migrate_legacy(candidate,temporary):
                    if data_dir.exists() and not any(data_dir.iterdir()):data_dir.rmdir()
                    temporary.rename(data_dir);break
            elif migrate_legacy(candidate,data_dir):break
    backend=Backend(data_dir);closed=threading.Event();state=read_json(data_dir/'desktop_state.json');report={'version':VERSION,'shown':False,'details':False,'activations':0}
    report['restored_window']={key:state.get(key) for key in ('x','y','width','height')}
    state_path=data_dir/'desktop_state.json';window=None
    fullscreen_lock=threading.Lock()
    def cloud_video_fullscreen(enabled):
        with fullscreen_lock:
            if bool(window.native.is_fullscreen)!=enabled:
                window.toggle_fullscreen()
            return bool(window.native.is_fullscreen)

    class Api:
        def trusted(self):
            if not backend.url or not str(window.get_current_url()).startswith(backend.url+'/'):raise ValueError('此功能只允许本机应用页面调用')
        def choose_video(self):
            self.trusted();paths=window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,file_types=('视频文件 (*.mp4;*.mkv;*.avi;*.mov;*.webm;*.m4v;*.ts)','所有文件 (*.*)'))
            return list(paths or [])
        def choose_r18_database(self):
            self.trusted();paths=window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('R18 数据库及备份 (*.db;*.sqlite;*.sqlite3;*.sql;*.sql.gz;*.db.gz;*.sqlite.gz;*.sqlite3.gz)','所有文件 (*.*)'))
            return str(paths[0]) if paths else None
        def desktop_settings(self):
            self.trusted()
            return {'data_dir':str(data_dir),'remember_window':state.get('remember_window',True)}
        def remember_window(self,value):
            self.trusted();state['remember_window']=bool(value);atomic_json(state_path,state);return {'saved':True}
        def set_cloud_video_fullscreen(self,enabled):
            self.trusted()
            if not isinstance(enabled,bool) or (enabled and not window.get_current_url().startswith(backend.url+'/works/')):
                raise ValueError('只能在作品播放页切换全屏')
            return {'fullscreen':cloud_video_fullscreen(enabled)}
        def choose_data_dir(self):
            self.trusted();paths=window.create_file_dialog(webview.FileDialog.FOLDER)
            if not paths:return {'changed':False}
            target=within_project(paths[0])
            if target==data_dir:return {'changed':False}
            # 不覆盖已有数据库；迁移在下次启动、后端未打开数据库时执行。
            atomic_json(bootstrap_dir/'desktop.json',{'data_dir':str(target),'pending_source':str(data_dir)})
            return {'changed':True,'message':'新目录已记录，下次启动迁移；原目录会保留'}
    width=int(state.get('width',1320));height=int(state.get('height',860));x=state.get('x');y=state.get('y')
    if not state.get('remember_window',True):width,height,x,y=1320,860,None,None
    width=max(960,min(width,2400));height=max(650,min(height,1500))
    if x is not None and (x<-100 or x>ctypes.windll.user32.GetSystemMetrics(78)-100):x=None
    if y is not None and (y<-100 or y>ctypes.windll.user32.GetSystemMetrics(79)-100):y=None
    window=webview.create_window('映藏',html='<html lang="zh-CN"><meta charset="utf-8"><meta name="color-scheme" content="dark"><body style="background:#10141c;font:18px Segoe UI,Microsoft YaHei,sans-serif;padding:60px;color:#e8edf5"><h1>映藏</h1><p style="color:#a6b4c9">正在准备本地资料库和桌面服务…</p></body></html>',
        js_api=Api(),width=width,height=height,x=x,y=y,min_size=(960,650),maximized=bool(state.get('maximized',False)),background_color='#10141c')
    from desktop_theme import WindowFrameTheme
    frame_theme=WindowFrameTheme(window)
    window.events.before_show+=frame_theme.attach
    window.events.shown+=frame_theme.attach
    window.events.closed+=frame_theme.close
    from desktop_tray import DesktopTray
    tray=DesktopTray(window,ROOT/'static/app.ico')
    if not args.self_test:window.events.shown+=tray.attach
    def leave_cloud_fullscreen(*_):
        if window.native and getattr(window.native,'is_fullscreen',False):
            cloud_video_fullscreen(False)
    window.events.before_load+=leave_cloud_fullscreen
    def remember(*_):
        if state.get('remember_window',True):
            try:
                maximized=str(window.native.WindowState)=='Maximized'
                minimized=str(window.native.WindowState)=='Minimized'
                bounds=window.native.RestoreBounds if maximized or minimized else window.native.Bounds
                state.update(x=int(bounds.X),y=int(bounds.Y),width=int(bounds.Width),height=int(bounds.Height),maximized=maximized)
            except Exception:pass
        atomic_json(state_path,state)
    window.events.shown+=lambda *a:report.update(shown=True)
    def on_closing(*_):
        if tray.ready and not tray.exiting:
            # The closing callback runs on the UI thread and must return False
            # to keep PyWebView and its backend alive.
            remember()
            tray.hide()
            return False
        closed.set();backend.request_stop()
        try:
            leave_cloud_fullscreen();remember()
        finally:backend.stop()
    window.events.closing+=on_closing
    window.events.closed+=lambda *a:closed.set()
    def boot():
        try:
            started=time.monotonic()
            url=backend.start()
            if closed.is_set():return
            window.load_url(url+'/')
            deadline=time.monotonic()+25
            while not window.events.loaded.wait(.1):
                if closed.is_set():return
                if time.monotonic()>deadline:raise RuntimeError('WebView2 未能加载本地页面，请检查运行时是否完整，以及安全软件是否阻止其子进程')
            if closed.is_set():return
            def activate():
                while not closed.is_set():
                    if instance.wait():
                        report['activations']+=1
                        try:
                            if tray.ready:tray.show()
                            else:window.restore();window.show()
                        except Exception:pass
            threading.Thread(target=activate,daemon=True).start()
            if args.self_test:
                deadline=time.monotonic()+15
                while time.monotonic()<deadline:
                    if window.evaluate_js("location.pathname==='/'&&document.querySelectorAll('#launch-lobby [data-mode-switch]').length===3"):
                        report['launch_lobby']=True
                        report['launch_lobby_ms']=round((time.monotonic()-started)*1000)
                        window.evaluate_js("document.querySelector('#launch-lobby [data-mode-switch=reading]').click()")
                        break
                    time.sleep(.15)
                if not report.get('launch_lobby'):raise RuntimeError('桌面启动未显示模式选择大厅')
                deadline=time.monotonic()+20
                while time.monotonic()<deadline:
                    try:
                        counts=window.evaluate_js("({works:document.getElementById('stat-works')?.textContent||document.querySelector('.studio-metric strong')?.textContent, cards:document.querySelectorAll('.work-card,.studio-work-card').length})")
                        report['last_counts']=str(counts)[:300]
                        if counts and counts.get('cards'):report['catalog']=counts;break
                    except Exception as error:report['last_eval_error']=str(error)[:300]
                    time.sleep(.2)
                else:
                    report['diagnostic_url']=window.get_current_url()
                    report['diagnostic']=window.evaluate_js("({status:document.getElementById('app-status-message')?.textContent,body:document.body.innerText.slice(-600),scripts:[...document.scripts].map(s=>s.src)})")
                    raise RuntimeError('桌面页面未能加载作品列表')
                atomic_json(data_dir/'selftest-ready.json',{'pid':os.getpid(),'url':url,'shown':report['shown']})
                report['home']=bool(window.evaluate_js("!!document.querySelector('#studio-navigation .active[href=\"/center/home\"]')"));report['list_mode']=bool(window.evaluate_js("!!document.querySelector('.studio-work-list')"));window.evaluate_js("(document.querySelector('.studio-work-card h3 a')||document.querySelector('[data-open-work]'))?.click()")
                deadline=time.monotonic()+20
                while time.monotonic()<deadline:
                    try:
                        if window.evaluate_js("!!document.querySelector('[data-detail-ready]')"):
                            report['details']=True;break
                    except Exception:pass
                    time.sleep(.2)
                if not report['details']:raise RuntimeError('作品详情未能在桌面窗口加载')
                window.resize(1120,740);window.move(80,80)
                report['window_memory_test']=True
                if args.self_test_hold:time.sleep(min(args.self_test_hold,15))
                window.destroy()
        except Exception as error:
            if closed.is_set():return
            report['error']=str(error)
            if args.self_test:report['error_trace']=traceback.format_exc()
            if args.self_test:window.destroy()
            else:
                import html
                if not window.events.loaded.is_set():
                    ctypes.windll.user32.MessageBoxW(None,str(error)+'\n原数据库没有被清空。','映藏 启动失败',0x10)
                    window.destroy()
                else:window.load_html('<html><meta charset="utf-8"><body style="font:16px sans-serif;padding:50px"><h2>启动失败</h2><p>'+html.escape(str(error))+'</p><p>请确认数据目录可写，且软件目录中的 _internal 文件完整。原数据库没有被清空。</p></body></html>')
    try:
        webview.start(boot,gui='edgechromium',debug=bool(args.self_test),private_mode=False,storage_path=str(browser_dir),icon=str(ROOT/'static/app.ico'))
    except Exception as error:report['error']=str(error)
    finally:
        closed.set()
        frame_theme.close()
        if args.self_test and report.get('error'):
            try:report['backend_log']=(backend.session/'backend.log').read_text('utf-8',errors='replace')[-4000:]
            except OSError:pass
        report['graceful_shutdown']=backend.stop();report['backend_exited']=not backend.process or backend.process.poll() is not None
        instance.close()
        if args.self_test:atomic_json(data_dir/'selftest-result.json',report)
    return 1 if report.get('error') else 0


def main():
    for stream in ('stdout','stderr'):
        if getattr(sys,stream) is None:setattr(sys,stream,open(os.devnull,'w'))
    parser=argparse.ArgumentParser();parser.add_argument('--serve',action='store_true');parser.add_argument('--data-dir');parser.add_argument('--self-test',action='store_true');parser.add_argument('--self-test-hold',type=int,default=0)
    args=parser.parse_args()
    if args.serve:serve();return 0
    if os.name!='nt':raise RuntimeError('桌面应用需要 Windows 和 WebView2 运行时')
    if getattr(sys,'frozen',False) and not args.self_test:
        versions=PROJECT_ROOT/'data/app_versions'
        version=read_json(versions/'selected.json').get('version','')
        if isinstance(version,str) and len(version)==32 and all(char in '0123456789abcdef' for char in version):
            script=versions/version/'desktop.py'
            python=PROJECT_ROOT/'.venv/Scripts/pythonw.exe'
            if script.is_file() and python.is_file() and script.resolve()==script and script.is_relative_to(PROJECT_ROOT):
                return subprocess.call([str(python),str(script),*sys.argv[1:]],cwd=PROJECT_ROOT)
    try:return run_desktop(args)
    except Exception as error:
        if args.self_test:
            path=within_project(args.data_dir or default_data_dir());atomic_json(path/'selftest-result.json',{'error':str(error),'trace':traceback.format_exc()});return 1
        ctypes.windll.user32.MessageBoxW(None,'桌面程序无法启动：'+str(error)+'\n请检查 WebView2 运行时和软件文件完整性。','映藏',0x10);return 1


if __name__=='__main__':
    exit_code=main()
    # 后端、日志、窗口状态和实例锁均已在 finally 中关闭，避免 CLR 的余留线程拖住主进程。
    if os.name=='nt' and '--serve' not in sys.argv:os._exit(exit_code)
    raise SystemExit(exit_code)
