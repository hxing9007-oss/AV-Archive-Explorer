"""离线数据库检查与回滚；不会因预览而运行应用迁移。"""
from __future__ import annotations
from project_runtime import DEFAULT_DATA_DIR,within_project
import argparse,json,sqlite3,time
from contextlib import closing
from pathlib import Path

def inspect(path):
    with closing(sqlite3.connect('file:'+path.resolve().as_posix()+'?mode=ro',uri=True)) as con:
        con.execute('PRAGMA trusted_schema=OFF')
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('数据库完整性检查失败')
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'works','actors','actor_works'}<=tables:raise ValueError('不是本项目数据库')
        return {'path':str(path.resolve()),'schema':con.execute('PRAGMA user_version').fetchone()[0],
                'counts':{name:con.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in ('works','actors','actor_works','work_terms') if name in tables}}

def main():
    parser=argparse.ArgumentParser(description='关闭所有应用进程后使用。默认只预览；回滚先保存当前数据库。')
    parser.add_argument('--database',type=Path,default=DEFAULT_DATA_DIR/'library.sqlite3')
    parser.add_argument('--rollback-from',type=Path)
    parser.add_argument('--confirm-rollback',action='store_true')
    args=parser.parse_args();current=inspect(args.database);output={'current':current}
    if args.rollback_from:
        output['backup']=inspect(args.rollback_from)
        if args.rollback_from.resolve()==args.database.resolve():raise ValueError('回滚来源不能是当前数据库')
        if args.confirm_rollback:
            within_project(args.database)
            # 应用关闭是必要前提；排它写锁进一步阻止与正在写入的连接冲突。
            with closing(sqlite3.connect(args.database,timeout=1)) as destination:
                destination.execute('PRAGMA locking_mode=EXCLUSIVE');destination.execute('BEGIN EXCLUSIVE');destination.rollback()
                safety=args.database.with_name(args.database.stem+'.before-rollback-'+time.strftime('%Y%m%d-%H%M%S')+'.sqlite3')
                if safety.exists():raise ValueError('安全备份已存在，请稍后重试')
                with closing(sqlite3.connect(safety)) as target:destination.backup(target)
                with closing(sqlite3.connect('file:'+args.rollback_from.resolve().as_posix()+'?mode=ro',uri=True)) as source:source.backup(destination)
            output.update(rolled_back=True,safety_backup=str(safety.resolve()),after=inspect(args.database))
        else:output['message']='仅预览。关闭应用后添加 --confirm-rollback 才会回滚。若回滚到旧架构，应配合旧版程序运行。'
    print(json.dumps(output,ensure_ascii=False,indent=2))

if __name__=='__main__':
    try:main()
    except (OSError,sqlite3.Error,ValueError) as error:raise SystemExit('操作未完成：'+str(error))
