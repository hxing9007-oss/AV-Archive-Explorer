"""生成 Windows 桌面包，并回收旧构建与开发缓存。"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
EXE = '映藏.exe'
LEGACY_BUILDS = {'AV', 'AV-actor-timeline', 'AV-app-health', 'AV-group-order',
                 'AV-local-delete', 'AV-task-speed', 'AV-year-filters'}


def is_reparse_point(path):
    return bool(getattr(path.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def checked_size(root, path):
    if not path.is_relative_to(root) or path == root or path.resolve() != path:
        raise ValueError('路径不在项目目录内，或指向其他目录')
    for item in (path, *path.parents):
        if item == root:
            break
        if is_reparse_point(item):
            raise ValueError('检测到链接或重解析点')
    if path.is_file():
        return path.stat().st_size

    def fail(error):
        raise error

    size = 0
    for folder, dirs, files in os.walk(path, onerror=fail):
        for name in dirs + files:
            item = Path(folder) / name
            if is_reparse_point(item):
                raise ValueError('检测到链接或重解析点')
        size += sum((Path(folder) / name).stat().st_size for name in files)
    return size


def desktop_targets(root):
    batch = (root / 'start.bat').read_text(encoding='utf-8-sig')
    target = re.search(r'^set "APP_EXE=([^"]+)"\s*$', batch, re.M | re.I)
    launchers = {(root / target[1]).resolve()} if target else set()
    script = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$shortcut = Join-Path (Get-Location) '映藏.lnk'
$target = if (Test-Path -LiteralPath $shortcut) {
    (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut).TargetPath
}
$active = @(Get-CimInstance Win32_Process -Filter "Name = '映藏.exe' OR Name = 'AV.exe'")
if ($active | Where-Object { -not $_.ExecutablePath }) { throw '无法核对运行中的桌面程序路径' }
@{shortcut=$target; active=@($active | ForEach-Object ExecutablePath)} | ConvertTo-Json -Compress
"""
    result = subprocess.run(
        [str(Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'),
         '-NoProfile', '-NonInteractive', '-Command', script],
        cwd=root, check=True, capture_output=True, encoding='utf-8', timeout=20,
    )
    paths = json.loads(result.stdout)
    if paths['shortcut']:
        launchers.add(Path(paths['shortcut']).resolve())
    if not launchers or any(not path.is_file() for path in launchers):
        raise ValueError('无法验证现有启动入口，保留所有桌面构建')
    return launchers, {Path(value).resolve() for value in paths['active']}


def build_cleanup_plan(root, launchers, running, newest=None):
    dist = root / 'dist'
    if not dist.exists():
        return []
    if is_reparse_point(dist):
        raise ValueError('构建目录指向其他位置')
    builds = []
    for path in dist.iterdir():
        known = path.name in LEGACY_BUILDS or re.fullmatch(
            r'AV-app-\d+\.\d+\.\d+|映藏-8\.56(?:-\d{8}-\d{6})?', path.name)
        if (known and not is_reparse_point(path) and path.is_dir()
                and {item.name for item in path.iterdir()} == {EXE, '_internal'}
                and (path / EXE).is_file() and (path / '_internal').is_dir()):
            builds.append(path)
    builds.sort(key=lambda path: ((path / EXE).stat().st_mtime_ns, path.name), reverse=True)
    launcher_dirs = {path.parent for path in launchers}
    rollbacks = [path for path in builds if path not in launcher_dirs]
    if newest in rollbacks:
        rollbacks.remove(newest)
        rollbacks.insert(0, newest)
    keep = launcher_dirs | {path.parent for path in running} | set(rollbacks[:2])
    return [path for path in builds if path not in keep]


def development_cache(root):
    cache = root / '.cache'
    if cache.is_dir() and not is_reparse_point(cache):
        pytest = cache / 'pytest'
        if (pytest / 'CACHEDIR.TAG').is_file():
            yield pytest
        tmp = cache / 'tmp'
        if tmp.is_dir() and not is_reparse_point(tmp):
            for path in tmp.glob('playwright-artifacts-*'):
                if path.stat().st_mtime < time.time() - 86400:
                    yield path
    for folder in (root, root / 'app', root / 'tests'):
        if not folder.is_dir() or is_reparse_point(folder):
            continue
        entries = [folder / '__pycache__'] if folder == root else folder.rglob('__pycache__')
        for path in entries:
            if path.is_dir() and all(item.is_file() and item.suffix == '.pyc' for item in path.iterdir()):
                yield path


def cleanup(root, *, dry_run=False, newest=None):
    total = 0
    try:
        launchers, running = desktop_targets(root)
        obsolete = build_cleanup_plan(root, launchers, running, newest)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'桌面构建已保留（{error}）')
        obsolete = []
    caches = list(development_cache(root)) if newest is None else []
    for path in [*obsolete, *caches]:
        try:
            size = checked_size(root, path)
            if not dry_run:
                shutil.rmtree(path)
            total += size
            print(f'{"可清理" if dry_run else "已清理"} {path.relative_to(root)} · {size:,} 字节')
        except (OSError, ValueError) as error:
            print(f'已跳过 {path.relative_to(root)}（{error}）')
    print(f'{"预计释放" if dry_run else "已清理文件大小"} {total:,} 字节')


def build(root):
    import project_runtime  # 配置项目内的运行时目录

    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--no-cache-dir',
                           '-r', str(root / 'requirements-build.txt')], cwd=root)
    staging = root / 'dist' / ('.package-' + uuid4().hex)
    target = root / 'dist/映藏-8.56'
    if target.exists():
        target = root / 'dist' / ('映藏-8.56-' + time.strftime('%Y%m%d-%H%M%S'))
    if staging.resolve() != staging or target.resolve() != target:
        raise ValueError('构建目录不能指向其他位置')
    subprocess.check_call([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
                           '--workpath', str(staging / 'work'), '--distpath', str(staging / 'output'),
                           str(root / 'AV.spec')], cwd=root)
    package = staging / 'output/AV'
    if not (package / EXE).is_file() or not (package / '_internal').is_dir():
        raise ValueError('构建结果不完整，保留现有版本')
    package.rename(target)
    checked_size(root, staging)
    shutil.rmtree(staging)
    print(f'已生成 {target / EXE}，请保留整个目录。')
    cleanup(root, newest=target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cleanup', action='store_true', help='只清理旧构建和可重新生成的开发缓存')
    parser.add_argument('--dry-run', action='store_true', help='预览清理范围')
    args = parser.parse_args()
    if os.name != 'nt':
        parser.exit(1, '请在 Windows 中运行此脚本\n')
    if args.cleanup or args.dry_run:
        cleanup(ROOT, dry_run=args.dry_run)
    else:
        build(ROOT)


if __name__ == '__main__':
    main()
