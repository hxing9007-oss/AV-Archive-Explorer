"""纯元数据迁移。备份在任何字段/旧功能数据变更之前完成。"""
import json
from .studio_common import audit

def install(db,backups):
    with db.connect() as con:
        columns={r['name'] for r in con.execute('PRAGMA table_info(works)')}
        marker=con.execute("SELECT 1 FROM studio_settings WHERE key='metadata-only-v1'").fetchone()
    if marker and {'summary_original','summary_zh','summary_language','summary_status','summary_updated_at'}<=columns:return
    snapshot=backups.snapshot('before-metadata-only-v1')
    def clean(value):
        if isinstance(value,dict):return {k:clean(v) for k,v in value.items() if not any(w in k.lower() for w in ('magnet','torrent'))}
        if isinstance(value,list):return [clean(v) for v in value if not isinstance(v,str) or not v.lower().startswith('magnet:')]
        return '' if isinstance(value,str) and value.lower().startswith('magnet:') else value
    with db.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        for name in ('summary_original','summary_zh','summary_language','summary_status','summary_updated_at'):
            if name not in columns:con.execute('ALTER TABLE works ADD COLUMN '+name+" TEXT NOT NULL DEFAULT ''")
        con.execute("UPDATE works SET summary_original=description WHERE summary_original='' AND description!=''")
        con.execute('DROP TABLE IF EXISTS work_magnets')
        con.execute("DELETE FROM managed_tasks WHERE kind='actor_magnets'")
        # 兼容不同旧版任务表列名，不执行存储在 JSON 中的任何内容。
        for table in ('managed_tasks','review_previews','source_work_previews'):
            cols={r['name'] for r in con.execute('PRAGMA table_info('+table+')')}
            for field in ('payload','args'):
                if field not in cols:continue
                for row in con.execute('SELECT rowid,'+field+' FROM '+table).fetchall():
                    try:value=clean(json.loads(row[1]))
                    except (ValueError,TypeError):continue
                    con.execute('UPDATE '+table+' SET '+field+'=? WHERE rowid=?',(json.dumps(value,ensure_ascii=False),row[0]))
        con.execute("INSERT OR REPLACE INTO studio_settings VALUES('metadata-only-v1','true')")
        audit(con,'schema.metadata-only','v1',after={'backup':snapshot,'summary_fields_added':True,'retired_feature_removed':True})
