import json,os
from ..studio_common import StudioError

class Credentials:
    fields={'javinfo_key':'JAVINFO_API_KEY','dmm_api_id':'DMM_API_ID','dmm_affiliate_id':'DMM_AFFILIATE_ID','javstash_key':'JAVSTASH_API_KEY'}
    def __init__(self,db):self.db=db
    def values(self):
        with self.db.connect() as con:row=con.execute("SELECT value FROM metadata_config WHERE key='online_credentials'").fetchone()
        saved=json.loads(row[0]) if row else {}
        return {k:str(saved.get(k,os.getenv(env,'')) or '') for k,env in self.fields.items()}
    def public(self):return {k+'_configured':bool(v) for k,v in self.values().items()}
    def save(self,values):
        current=self.values()
        for key,value in values.items():
            if key not in self.fields or value is None:continue
            value=str(value).strip()
            if len(value)>1000 or any(ord(c)<32 for c in value):raise StudioError('API 标识格式无效')
            if key=='javinfo_key' and value and not value.startswith('jvi_'):raise StudioError('JAVINFO API Key 应以 jvi_ 开头')
            current[key]=value
        with self.db.connect() as con:con.execute("INSERT INTO metadata_config VALUES('online_credentials',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(current),))
        return self.public()
