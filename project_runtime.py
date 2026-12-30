"""项目内的持久化及运行时目录；资源目录与可写目录分离。"""
from __future__ import annotations

import os
import sys
import json
from pathlib import Path


def project_root() -> Path:
    if not getattr(sys, 'frozen', False):
        source = Path(__file__).resolve().parent
        if (source.parent.name == 'app_versions' and source.parent.parent.name == 'data'
                and (source.parents[2] / 'AV.spec').is_file()):
            return source.parents[2]
        return source
    binary = Path(sys.executable).resolve().parent
    marker = binary / 'project-root.txt'
    if marker.is_file():
        root = Path(marker.read_text(encoding='utf-8').strip()).resolve()
        if (root / 'AV.spec').is_file() and (root / 'app/config.py').is_file() and storage_root(root) == binary.parent:
            return root
        raise RuntimeError('桌面程序的项目位置配置不匹配')
    for parent in (binary, *binary.parents):
        if (parent / 'AV.spec').is_file() and (parent / 'app/config.py').is_file():
            return parent
    return binary


def storage_root(root: Path) -> Path | None:
    config = root / '.desktop-storage.json'
    if not config.exists():
        return None
    value = Path(json.loads(config.read_text(encoding='utf-8'))['core_root'])
    if not value.is_absolute() or value == Path(value.anchor):
        raise ValueError('固态存储目录必须是独立的绝对路径')
    return value.resolve()


PROJECT_ROOT = project_root()
DEFAULT_DATA_DIR = PROJECT_ROOT / 'data' / 'library'


def core_location(data_dir: Path, name: str) -> Path:
    if name not in {'library.sqlite3', 'webview'}:
        raise ValueError('未知的核心存储项目')
    core = storage_root(PROJECT_ROOT) if data_dir.resolve() == DEFAULT_DATA_DIR.resolve() else None
    return (core or data_dir) / name
LEGACY_DATA_DIR = Path(os.environ.get('AV_LEGACY_DATA_DIR') or
                       str(Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'AV'))


def within_project(value: str | Path) -> Path:
    path = Path(value)
    path = (path if path.is_absolute() else PROJECT_ROOT / path).resolve()
    if not path.is_relative_to(PROJECT_ROOT.resolve()):
        raise ValueError('数据和缓存只能保存到当前项目目录：' + str(PROJECT_ROOT))
    return path


def configure_runtime() -> None:
    cache = PROJECT_ROOT / '.cache'
    paths = {'TEMP': cache / 'tmp', 'TMP': cache / 'tmp', 'TMPDIR': cache / 'tmp',
             'XDG_CACHE_HOME': cache, 'PYTHONPYCACHEPREFIX': cache / 'python',
             'PYINSTALLER_CONFIG_DIR': cache / 'build', 'DOTNET_CLI_HOME': cache / 'dotnet',
             'APPDATA': cache / 'appdata', 'LOCALAPPDATA': cache / 'localappdata'}
    os.environ.setdefault('AV_LEGACY_DATA_DIR', str(LEGACY_DATA_DIR))
    for name, path in paths.items():
        path.mkdir(parents=True, exist_ok=True)
        os.environ[name] = str(path)
    sys.dont_write_bytecode = True
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    import tempfile
    tempfile.tempdir = str(cache / 'tmp')
    if os.environ.get('AV_DATA_DIR'):
        os.environ['AV_DATA_DIR'] = str(within_project(os.environ['AV_DATA_DIR']))


configure_runtime()
