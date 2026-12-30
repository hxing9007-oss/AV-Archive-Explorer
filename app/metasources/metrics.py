"""Counters reuse metadata_config; no work-table migration or personal data edits."""
import json
from ..database import now

class SourceMetrics:
    def __init__(self,db):self.db=db
    def all(self):
        with self.db.connect() as con:return {r[0][len('source-metrics:'):]:json.loads(r[1]) for r in con.execute("SELECT key,value FROM metadata_config WHERE key LIKE 'source-metrics:%'")}
    def add(self,key,state,seconds,contributions=()):
        identity='source-metrics:'+key
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE');row=con.execute('SELECT value FROM metadata_config WHERE key=?',(identity,)).fetchone()
            value=json.loads(row[0]) if row else {'queries':0,'matched':0,'failed':0,'timeouts':0,'seconds':0,'contributed_fields':0,'fields':{}}
            value['queries']+=1;value['seconds']+=max(0,seconds)
            value['matched']+=int(state=='matched');value['failed']+=int(state!='matched');value['timeouts']+=int(state=='timeout')
            for field in set(contributions):value['fields'][field]=value['fields'].get(field,0)+1;value['contributed_fields']+=1
            value['last_state']=state;value['last_checked_at']=now()
            if state=='matched':value['last_success_at']=now()
            con.execute('INSERT INTO metadata_config VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(identity,json.dumps(value,ensure_ascii=False)))
