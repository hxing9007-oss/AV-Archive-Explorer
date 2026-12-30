# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all,collect_submodules
from pathlib import Path
import ssl
root=Path(SPECPATH)
datas=[(str(root/'static'),'static'),(str(root/'templates'),'templates'),(str(root/'config'),'config')]
datas.append((str(root/'third_party/javinizer-go.LICENSE'),'third_party'))
# 某些 Python 发行版的 ssl 模块自带证书策略文件，冻结后需保留其相邻资源。
policy=Path(ssl.__file__).with_name('codex-rejected-cas.pem')
if policy.is_file():datas.append((str(policy),'.'))
binaries=[];hidden=['uvicorn.logging','uvicorn.loops.auto','uvicorn.protocols.http.auto','uvicorn.protocols.websockets.auto','uvicorn.lifespan.on']
hidden+=collect_submodules('uvicorn')
for package in ('webview','clr_loader','pythonnet','curl_cffi','opencc'):
 d,b,h=collect_all(package);datas+=d;binaries+=b;hidden+=h
a=Analysis([str(root/'desktop.py')],pathex=[str(root)],binaries=binaries,datas=datas,
    hiddenimports=hidden,hookspath=[],runtime_hooks=[],excludes=['pytest','tkinter','PyQt5','PyQt6','PySide2','PySide6','matplotlib','IPython'])
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='映藏',debug=False,bootloader_ignore_signals=False,strip=False,upx=False,
    console=False,icon=str(root/'static/app.ico'))
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='AV')
