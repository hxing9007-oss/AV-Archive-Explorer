"""离线迁移工具。先复制、逐文件校验和数据库校验，再发布新目录。"""
from __future__ import annotations
from project_runtime import PROJECT_ROOT, DEFAULT_DATA_DIR, within_project
from contextlib import closing
from pathlib import Path
import hashlib
import json
import shutil
import sqlite3
import time
from uuid import uuid4


def database_inventory(path):
    with closing(sqlite3.connect('file:' + Path(path).resolve().as_posix() + '?mode=ro', uri=True)) as con:
        if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('源数据库完整性检查失败，未执行迁移')
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        result = {}
        for name in tables:
            quoted = '"' + name.replace('"', '""') + '"'
            rows = sorted(repr(tuple(row)) for row in con.execute('SELECT * FROM ' + quoted))
            digest = hashlib.sha256('\n'.join(rows).encode('utf-8')).hexdigest()
            result[name] = {'count': len(rows), 'sha256': digest}
        return result


def digest(path):
    hasher = hashlib.sha256()
    with Path(path).open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            hasher.update(block)
    return hasher.hexdigest()


def ensure_default_storage():
    """首次启动识别旧目录；绝不以旧副本覆盖已经迁好的默认资料库。"""
    from project_runtime import LEGACY_DATA_DIR
    if (DEFAULT_DATA_DIR/'library.sqlite3').is_file():return
    for source in (LEGACY_DATA_DIR,PROJECT_ROOT/'data'):
        if not (source/'library.sqlite3').is_file():continue
        temporary=PROJECT_ROOT/('.migration-'+uuid4().hex)
        if not migrate_storage(source,temporary):continue
        if DEFAULT_DATA_DIR.exists():
            if any(DEFAULT_DATA_DIR.iterdir()):
                raise ValueError('默认资料目录已有文件，已保留迁移副本，请先核对目录：'+str(temporary))
            DEFAULT_DATA_DIR.rmdir()
        DEFAULT_DATA_DIR.parent.mkdir(parents=True,exist_ok=True)
        temporary.rename(DEFAULT_DATA_DIR)
        return


def migrate_storage(source, target=DEFAULT_DATA_DIR):
    source = Path(source).resolve()
    target = within_project(target)
    if source == target or (target / 'library.sqlite3').exists():
        return False
    if not (source / 'library.sqlite3').is_file():
        return False
    if target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError('迁移目录不能相互包含')
    before = database_inventory(source / 'library.sqlite3')
    archives = PROJECT_ROOT / 'data' / 'migration-backups'
    archives.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8]
    backup = archives / (stamp + '.sqlite3')
    with closing(sqlite3.connect('file:' + (source / 'library.sqlite3').as_posix() + '?mode=ro', uri=True)) as original:
        with closing(sqlite3.connect(backup)) as copied:
            original.backup(copied)
    if database_inventory(backup) != before:
        raise ValueError('安全备份校验失败，源数据未修改')
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.parent / ('.migrating-' + uuid4().hex)
    staging.mkdir()
    verified = 0
    try:
        for item in source.rglob('*'):
            if item.is_symlink() or (hasattr(item,'is_junction') and item.is_junction()):
                raise ValueError('迁移中发现符号链接，请先检查：' + str(item))
            relative = item.relative_to(source)
            if relative.as_posix() in {'library.sqlite3', 'library.sqlite3-wal', 'library.sqlite3-shm'}:
                continue
            destination = staging / relative
            if item.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            elif item.is_file():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, destination)
                if digest(item) != digest(destination):
                    raise ValueError('文件复制校验失败：' + str(relative))
                verified += 1
        shutil.copy2(backup, staging / 'library.sqlite3')
        if database_inventory(staging / 'library.sqlite3') != before or database_inventory(source / 'library.sqlite3') != before:
            raise ValueError('迁移期间源数据库发生变化，请关闭应用后重试')
        desktop = staging / 'desktop.json'
        if desktop.exists():
            shutil.copy2(desktop,archives/(stamp+'-desktop.json'))
            desktop.write_text(json.dumps({'data_dir': str(target)}, ensure_ascii=False, indent=2), 'utf-8')
        if (staging/'migration.json').is_file():
            shutil.copy2(staging/'migration.json',archives/(stamp+'-previous-migration.json'))
        report = {'source': str(source), 'target': str(target), 'backup': str(backup),
                  'verified_files': verified, 'tables': before, 'completed_at': time.time(),
                  'rollback': '关闭应用，将当前 library 目录改名保留，再从安全备份恢复数据库；原始源目录未由迁移器删除。'}
        (staging / 'migration.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf-8')
        # 不覆盖已有目标资料库。
        if target.exists():
            if any(target.iterdir()):
                raise ValueError('目标目录非空，未覆盖任何现有文件')
            target.rmdir()
        staging.rename(target)
        (archives / (stamp + '.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf-8')
        return report
    except Exception:
        # 未发布的副本留在项目内，方便排查；源文件和安全备份始终保留。
        raise


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('--target', default=str(DEFAULT_DATA_DIR))
    args = parser.parse_args()
    result = migrate_storage(args.source, args.target)
    print(json.dumps({'migrated': bool(result), 'target': str(args.target),
                      'verified_files': result.get('verified_files', 0) if result else 0}, ensure_ascii=False))
