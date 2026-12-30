"""Explicit alias consolidation preserving canonical records and actor relationships."""
import json
from .code_aliases import canonical
from .work_purge import columns
from .database import now
from .studio_common import audit

def consolidate(db):
    merged=[];renamed=[]
    with db.maintenance_lock,db.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        con.execute('PRAGMA defer_foreign_keys=ON')
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for old in con.execute('SELECT * FROM works').fetchall():
            target=canonical(old['code']);source=old['code']
            if target==source:continue
            existing=con.execute('SELECT * FROM works WHERE code=?',(target,)).fetchone()
            if not existing:
                values=dict(old);values['code']=target
                if not values.get('catalog_code') or canonical(values['catalog_code'])==target:values['catalog_code']=target
                con.execute('INSERT INTO works('+','.join('"'+k+'"' for k in values)+') VALUES('+','.join('?' for _ in values)+')',list(values.values()));renamed.append(source)
            else:
                merged.append(source)
                overrides=json.loads(existing['metadata_overrides'] or '{}')
                for field in ('title','title_zh','title_ja','description','summary_original','summary_zh','cover_url','large_cover_url','release_date','studio','publisher','series','duration','director'):
                    if field not in overrides and field in old.keys() and old[field] and not existing[field]:con.execute('UPDATE works SET '+field+'=? WHERE code=?',(old[field],target))
                if old['favorite']:con.execute('UPDATE works SET favorite=1 WHERE code=?',(target,))
            for table in sorted(tables-{'works','sqlite_sequence','work_search','video_files'}):
                cols=columns(con,table)
                if 'code' not in cols:continue
                info=con.execute('PRAGMA table_info("'+table+'")').fetchall();omit={r[1] for r in info if r[1]=='id' and r[2].upper()=='INTEGER' and r[5]==1}
                for row in con.execute('SELECT * FROM "'+table+'" WHERE code=?',(source,)).fetchall():
                    values={k:row[k] for k in row.keys() if k not in omit};values['code']=target
                    if table=='work_images' and existing:
                        work=con.execute('SELECT cover_url,large_cover_url FROM works WHERE code=?',(target,)).fetchone()
                        if row['downloaded_url'] not in set(work):continue
                    con.execute('INSERT OR IGNORE INTO "'+table+'"('+','.join('"'+k+'"' for k in values)+') VALUES('+','.join('?' for _ in values)+')',list(values.values()))
                if table=='work_preferences':
                    previous=con.execute('SELECT * FROM work_preferences WHERE code=?',(source,)).fetchone();current=con.execute('SELECT * FROM work_preferences WHERE code=?',(target,)).fetchone()
                    if previous and current:
                        if previous['notes'] and previous['notes'] not in current['notes']:con.execute('UPDATE work_preferences SET notes=? WHERE code=?',('\n'.join(v for v in [current['notes'],previous['notes']] if v),target))
                        for field in ('rating','watched_at','watch_state'):
                            if previous[field] not in (None,'') and current[field] in (None,''):con.execute('UPDATE work_preferences SET '+field+'=? WHERE code=?',(previous[field],target))
                con.execute('DELETE FROM "'+table+'" WHERE code=?',(source,))
            if 'video_files' in tables:con.execute('UPDATE video_files SET code=? WHERE code=?',(target,source))
            if 'work_search' in tables:con.execute('DELETE FROM work_search WHERE code=?',(source,))
            con.execute('DELETE FROM works WHERE code=?',(source,))
        audit(con,'work.normalize.aliases','library',after={'merged':len(merged),'renamed':len(renamed)})
    return {'merged':len(merged),'renamed':len(renamed),'removed_aliases':merged+renamed}
