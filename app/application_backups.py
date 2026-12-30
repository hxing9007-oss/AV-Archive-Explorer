"""Versioned app code and UI backups, independent of the user's media library."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
from threading import RLock
import time
from uuid import uuid4
import zipfile

from project_runtime import PROJECT_ROOT
from .database import now
from .maintenance import sha_file
from .studio_common import StudioError, require_confirmation


FORMAT = 'yingzang-application-v1'
ENTRY_FILES = {'desktop.py', 'desktop_lifecycle.py', 'desktop_theme.py', 'project_runtime.py',
               'storage_migration.py', 'import_r18_preview.py', 'manage_db.py', 'AV.spec',
               'requirements.txt', 'requirements-build.txt', 'build_exe.py', 'build_exe.bat'}
ASSETS = {'app': {'.py', '.json'}, 'templates': {'.html'},
          'static': {'.css', '.js', '.svg', '.ico', '.png', '.woff', '.woff2', '.txt'},
          'config': {'.json'}}
REQUIRED = {'desktop.py', 'project_runtime.py', 'app/main.py', 'app/config.py',
            'templates/index.html', 'templates/studio.html', 'static/studio.js'}
LIMIT = 128 * 1024**2
MAX_VERSIONS = 5


def allowed(name):
    parts = PurePosixPath(name).parts
    if not parts or '/'.join(parts) != name or any(not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', part) for part in parts):
        return False
    if any(part.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'{prefix}{i}' for prefix in ('COM', 'LPT') for i in range(10))} or part.endswith('.') for part in parts):
        return False
    return name in ENTRY_FILES or (len(parts) > 1 and PurePosixPath(name).suffix in ASSETS.get(parts[0], ()))


class ApplicationBackups:
    def __init__(self, data_dir, project=PROJECT_ROOT, source=None):
        self.project = Path(project).resolve()
        self.source = Path(source or Path(__file__).resolve().parents[1])
        if not (self.source / 'desktop.py').is_file():
            self.source = self.project
        self.root = Path(data_dir) / 'application-backups'
        self.root.mkdir(exist_ok=True)
        self.versions = self.project / 'data/app_versions'
        self.previews = {}
        self.lock = RLock()
        self.observed = None

    def path(self, identity):
        path = self.root / identity
        if not re.fullmatch(r'[a-f0-9]{32}\.zip', identity) or not path.is_file() or path.is_symlink():
            raise StudioError('应用备份不存在', 404)
        return path

    def source_files(self):
        paths = [self.source / name for name in ENTRY_FILES]
        for relative in ASSETS:
            paths.extend((self.source / relative).rglob('*'))
        source = self.source.resolve()
        return [(file.relative_to(self.source).as_posix(), file) for file in sorted(paths)
                if allowed(file.relative_to(self.source).as_posix()) and file.is_file()
                and not file.is_symlink() and file.resolve().is_relative_to(source)]

    def create(self):
        with self.lock:
            return self._snapshot('manual')

    def automatic(self):
        with self.lock:
            files = self.source_files()
            stamp = [(name, info.st_size, info.st_mtime_ns) for name, file in files if (info := file.stat())]
            if stamp == self.observed:
                return None
            result = self._snapshot('automatic', files)
            self.observed = stamp
            return result

    def _snapshot(self, origin, files=None):
        sources = self.source_files() if files is None else files
        contents = {name: file.read_bytes() for name, file in sources}
        hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in contents.items()}
        version = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
        marker = self.root / '.last-application-version'
        self._prune()
        try:
            previous = marker.read_text('ascii')
        except FileNotFoundError:
            previous = ''
        if origin == 'automatic' and previous == version:
            return None
        latest = self._list()
        if latest and latest[0]['manifest'].get('files') == hashes:
            result = latest[0]
        else:
            result = self._write(contents, hashes, origin)
        temporary = marker.with_suffix('.tmp')
        try:
            temporary.write_text(version, 'ascii')
            temporary.replace(marker)
        finally:
            temporary.unlink(missing_ok=True)
        return result

    def _write(self, contents, hashes, origin):
        identity = uuid4().hex + '.zip'
        path = self.root / (identity + '.part')
        manifest = {'format': FORMAT, 'created_at': now(), 'origin': origin, 'files': hashes}
        try:
            with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
                for name, raw in contents.items():
                    archive.writestr(name, raw)
                archive.writestr('manifest.json', json.dumps(manifest))
            self.validate_archive(path)
            return self._store(path, identity, manifest)
        finally:
            path.unlink(missing_ok=True)

    def _store(self, staged, identity, manifest):
        final = self.root / identity
        staged.touch()
        staged.replace(final)
        try:
            self._prune()
        except StudioError:
            final.unlink(missing_ok=True)
            raise
        return {'id': identity, 'size': final.stat().st_size, 'manifest': manifest}

    def import_archive(self, staged, identity):
        manifest = self.validate_archive(staged)
        with self.lock:
            return self._store(staged, identity, manifest)

    def _prune(self):
        for item in self.list()[MAX_VERSIONS:]:
            self.delete(item['id'], True)

    def delete(self, identity, confirmed=False):
        require_confirmation(confirmed)
        with self.lock:
            path = self.path(identity)
            try:
                path.unlink()
            except OSError as error:
                raise StudioError('备份正在使用，请关闭下载或恢复预览后重试', 409) from error
            self.previews = {key: value for key, value in self.previews.items() if value[0] != identity}
        return {'deleted': True, 'id': identity}

    def list(self):
        with self.lock:
            return self._list()

    def _list(self):
        result = []
        for path in sorted(self.root.glob('*.zip'), key=lambda file: file.stat().st_mtime, reverse=True):
            try:
                with zipfile.ZipFile(self.path(path.name)) as archive:
                    if archive.getinfo('manifest.json').file_size > 1024**2:
                        continue
                    manifest = json.loads(archive.read('manifest.json'))
                if manifest.get('format') == FORMAT:
                    result.append({'id': path.name, 'size': path.stat().st_size, 'manifest': manifest})
            except (StudioError, OSError, ValueError, KeyError, zipfile.BadZipFile):
                continue
        return result

    def validate_archive(self, path, destination=None):
        try:
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                if len(entries) > 5000 or sum(info.file_size for info in entries) > LIMIT:
                    raise StudioError('应用备份超过大小限制')
                names = {info.filename.lower() for info in entries}
                if len(names) != len(entries) or archive.getinfo('manifest.json').file_size > 1024**2:
                    raise StudioError('应用备份包含重复条目或清单过大')
                manifest = json.loads(archive.read('manifest.json'))
                files = manifest.get('files')
                if manifest.get('format') != FORMAT or not isinstance(files, dict) or not REQUIRED <= files.keys():
                    raise StudioError('此处只接受完整的应用代码与界面备份')
                if {info.filename for info in entries} != {'manifest.json', *files}:
                    raise StudioError('应用备份与清单不一致')
                for name, expected in files.items():
                    if not allowed(name):
                        raise StudioError('应用备份包含不允许恢复的路径')
                    raw = archive.read(name)
                    if hashlib.sha256(raw).hexdigest() != expected:
                        raise StudioError('应用备份文件校验失败')
                    if destination is not None:
                        if name.endswith('.py'):
                            compile(raw, name, 'exec')
                        path = destination / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(raw)
                return manifest
        except (OSError, ValueError, TypeError, AttributeError, KeyError, SyntaxError, RuntimeError, zipfile.BadZipFile) as error:
            raise StudioError('应用备份损坏或缺少可运行的代码与界面') from error

    def preview(self, identity):
        with self.lock:
            return self._preview(identity)

    def _preview(self, identity):
        path = self.path(identity)
        manifest = self.validate_archive(path)
        token = uuid4().hex
        now_mono = time.monotonic()
        self.previews = {key: value for key, value in self.previews.items() if value[2] > now_mono}
        self.previews[token] = identity, sha_file(path), now_mono + 900
        return {'preview_id': token, 'backup_id': identity, 'manifest': manifest}

    def restore(self, token, confirmed=False, phrase=''):
        with self.lock:
            return self._restore(token, confirmed, phrase)

    def _restore(self, token, confirmed=False, phrase=''):
        require_confirmation(confirmed)
        if phrase != '恢复应用界面':
            raise StudioError('请输入“恢复应用界面”完成确认', 428)
        preview = self.previews.get(token)
        if not preview or preview[2] < time.monotonic():
            raise StudioError('恢复预览已过期，请重新预览', 409)
        path = self.path(preview[0])
        if sha_file(path) != preview[1]:
            raise StudioError('备份在预览后发生变化，请重新预览', 409)
        if not (self.project / '.venv/Scripts/pythonw.exe').is_file():
            raise StudioError('找不到项目现有虚拟环境，无法启动恢复版', 409)
        if not self.versions.resolve().is_relative_to(self.project):
            raise StudioError('应用版本目录超出项目范围')
        self.versions.mkdir(parents=True, exist_ok=True)
        version = uuid4().hex
        target = self.versions / version
        selection = self.versions / 'selected.json'
        temporary = self.versions / (version + '.tmp')
        target.mkdir()
        try:
            self.validate_archive(path, target)
            if sha_file(path) != preview[1]:
                raise StudioError('备份在恢复期间发生变化，请重新预览', 409)
            temporary.write_text(json.dumps({'version': version}), 'utf-8')
            temporary.replace(selection)
        except BaseException:
            temporary.unlink(missing_ok=True)
            shutil.rmtree(target)
            raise
        self.previews.pop(token, None)
        return {'restored': True, 'requires_restart': True,
                'message': '应用代码及界面已校验并准备好。关闭窗口后从原快捷方式重新打开。'}
