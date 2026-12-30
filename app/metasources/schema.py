"""增量扩展：不修改既有演员、作品及关联表。"""
def install(db,backup):
    statements=[
        '''CREATE TABLE IF NOT EXISTS source_observations(code TEXT NOT NULL,field TEXT NOT NULL,source TEXT NOT NULL,source_url TEXT NOT NULL,value_json TEXT NOT NULL,fetched_at TEXT NOT NULL,selected INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(code,field,source,source_url))''',
        '''CREATE TABLE IF NOT EXISTS source_health(source TEXT PRIMARY KEY,state TEXT NOT NULL,checked_at TEXT,last_error TEXT NOT NULL DEFAULT '',http_status INTEGER)''',
        '''CREATE TABLE IF NOT EXISTS source_work_previews(id TEXT PRIMARY KEY,code TEXT NOT NULL,config_hash TEXT NOT NULL,payload TEXT NOT NULL,created_at REAL NOT NULL,expires_at REAL NOT NULL)''',
        '''CREATE TABLE IF NOT EXISTS metadata_actor_identities(source TEXT NOT NULL,external_id TEXT NOT NULL,actor_id INTEGER NOT NULL REFERENCES actors(id),profile_url TEXT NOT NULL DEFAULT '',updated_at TEXT NOT NULL,PRIMARY KEY(source,external_id))'''
    ]
    with db.connect() as con:
        existing={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if all(name in existing for name in ('source_observations','source_health','source_work_previews','metadata_actor_identities')):return
    backup('before-multi-source-extension')
    with db.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        for statement in statements:con.execute(statement)
