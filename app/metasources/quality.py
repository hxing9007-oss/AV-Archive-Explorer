"""Metadata completeness and missing-field detection; no generated facts."""
import math,re
from datetime import date
from urllib.parse import urlsplit

FIELDS=('title','cover_url','release_date','actors','studio','publisher','duration','series','genres','description','director')
DEFAULT={'enabled':True,'default_mode':'smart','threshold':85,'max_sources':4,'total_timeout':30,
         'optional_fields':False,'core_fields':['title','cover_url','release_date','actors','genres'],
         'weights':{'title':25,'cover_url':20,'release_date':15,'actors':20,'genres':15,'studio':2,'duration':2,'series':1}}
PLACEHOLDERS={'','null','none','unknown','n/a','na','---','不明','未知','暂无','暂无资料','未提供','无资料','待补齐'}

def valid(field,value):
    if value is None:return False
    if isinstance(value,(int,float)) and not isinstance(value,bool):return math.isfinite(value) and value>=0
    if isinstance(value,str):
        value=value.strip()
        if value.casefold() in PLACEHOLDERS:return False
        if field=='title' and re.fullmatch(r'[A-Z0-9]+[-_]\d+',value,re.I):return False
        if field in {'cover_url','large_cover_url'}:
            p=urlsplit(value)
            return p.scheme in {'http','https'} and bool(p.hostname) and not re.search(r'placeholder|no[-_]?image|nowprinting',p.path,re.I)
        if field=='release_date':
            try:date.fromisoformat(value.replace('/','-')[:10]);return True
            except ValueError:return False
        return True
    if isinstance(value,(list,tuple,set)):return any(valid('item',v) for v in value)
    return True

def clean_record(record):
    for field in FIELDS:
        value=getattr(record,field,None)
        if not valid(field,value):setattr(record,field,[] if field in {'actors','genres'} else '')
    return record

def policy(config):
    value={**DEFAULT,**config.get('enrichment',{})}
    value['weights']={k:max(0,min(100,float(v))) for k,v in value.get('weights',DEFAULT['weights']).items() if k in FIELDS}
    value['threshold']=max(0,min(100,float(value.get('threshold',85))))
    value['max_sources']=max(1,min(16,int(value.get('max_sources',4))))
    value['total_timeout']=max(3,min(180,float(value.get('total_timeout',30))))
    value['core_fields']=[f for f in value.get('core_fields',DEFAULT['core_fields']) if f in FIELDS]
    return value

def assess(payload,settings=None):
    settings=settings or DEFAULT;weights=settings['weights'];denominator=sum(weights.values())
    score=round(100*sum(w for f,w in weights.items() if valid(f,payload.get(f)))/denominator,1) if denominator else 100.
    missing=[f for f in FIELDS if not valid(f,payload.get(f))]
    core_missing=[f for f in settings['core_fields'] if f in missing]
    return {'score':score,'missing':missing,'core_missing':core_missing,
            'satisfied':not core_missing and score>=settings['threshold'],'cover_verification':'URL 已记录，未据此认定图片下载成功'}
