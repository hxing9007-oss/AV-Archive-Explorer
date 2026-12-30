"""Local-only, dynamic field assessment. Reading a report never starts a crawler."""
import hashlib,json,re,time
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image
from .database import now
from .studio_common import StudioError,dumps,audit
from .synopsis_text import clean,language,invalid_reason
from .metasources.identity import query_code

LABELS={'code':'作品番号','title_ja':'日文标题','title_zh':'中文标题','actors':'演员','release_date':'发行日期','duration':'时长',
        'studio':'制作商','publisher':'发行商','series':'系列','director':'导演','genres':'分类标签','cover':'封面','samples':'官方剧照',
        'summary_original':'简介原文','summary_ja':'日文简介','summary_zh':'中文简介'}
STATES={'complete':'完整','missing':'缺失','invalid':'无效','pending':'待验证','not_applicable':'不适用','not_provided':'来源未提供','failed':'获取失败'}
GROUPS=[('番号',10,['code']),('标题信息',10,['title_ja','title_zh']),('演员',10,['actors']),('发行日期',8,['release_date']),
        ('时长',5,['duration']),('厂商',7,['studio','publisher']),('系列与导演',5,['series','director']),('分类',5,['genres']),
        ('封面',10,['cover']),('剧照',10,['samples']),('简介',15,['summary_zh','summary_ja']),('中文翻译',5,['title_zh','summary_zh'])]
OPTIONAL={'publisher','series','director','summary_ja','samples'}
PLACEHOLDERS={'','none','null','n/a','unknown','---','-','不明','未知','暂无','暂无资料','未提供','无资料','待补齐','未定','mitei','tbd','无','なし'}

def decode(value,default=None):
    try:return json.loads(value) if isinstance(value,str) else value
    except (ValueError,TypeError):return default

def valid_text(value):return isinstance(value,str) and value.strip().casefold() not in PLACEHOLDERS

def minutes(value):
    match=re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(?:分[钟鐘]?|minutes?|mins?)?\s*',str(value or ''),re.I)
    if match:return float(match[1])
    match=re.fullmatch(r'(\d{1,2}):(\d{2})(?::(\d{2}))?',str(value or ''))
    return int(match[1])*60+int(match[2])+(int(match[3] or 0)/60) if match else None

def valid_field(field,value):
    if field=='code':
        try:return bool(value and not str(value).startswith('LOCAL-') and query_code(value))
        except Exception:return False
    if field=='duration':return minutes(value) is not None and 1<=minutes(value)<=2880
    if field=='release_date':
        try:return 1900<=date.fromisoformat(str(value).replace('/','-')).year<=date.today().year+3
        except (ValueError,TypeError):return False
    if field in {'actors','genres'}:return bool(value) and any(valid_text(v.get('name','') if isinstance(v,dict) else v) for v in value)
    if field.startswith('summary_'):
        return bool(clean(value)) and not invalid_reason(value) and (field not in {'summary_ja','summary_zh'} or language(value) in ({'ja','zh'} if field=='summary_ja' else {'zh'}))
    if field.startswith('title_'):
        if field=='title_zh' and language(value or '')!='zh':return False
        if field=='title_ja' and language(value or '') not in {'zh','ja'}:return False
        if field=='title_en' and language(value or '')=='ja':return False
        return valid_text(value) and not re.fullmatch(r'[A-Za-z0-9]+[-_]\d+',str(value).strip())
    return valid_text(value)

@lru_cache(maxsize=8192)
def _inspect(path,mtime,size):
    try:
        with Image.open(path) as image:
            if image.width*image.height>30_000_000:return {'decoded':False,'reason':'图片尺寸超过安全上限'}
            width,height=image.size;fmt=image.format;image.verify()
        with Image.open(path) as image:image.load()
        return {'decoded':True,'width':width,'height':height,'format':fmt,'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest(),'reason':''}
    except (OSError,ValueError,SyntaxError,Image.DecompressionBombError):return {'decoded':False,'reason':'图片损坏或无法完整解码'}

def inspect(path,root):
    try:
        path=Path(path).resolve()
        if not path.is_relative_to(Path(root).resolve()):return {'file_exists':False,'decoded':False,'reason':'图片缓存路径越界'}
        stat=path.stat()
        return {'file_exists':True,**_inspect(str(path),stat.st_mtime_ns,stat.st_size)}
    except (OSError,ValueError):return {'file_exists':False,'decoded':False,'reason':'本地图片未缓存'}

def install(db,backup):
    with db.connect() as con:exists=con.execute("SELECT 1 FROM sqlite_master WHERE name='quality_field_records'").fetchone()
    if exists:return
    backup('before-work-quality-v1')
    with db.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        con.execute('''CREATE TABLE quality_field_records(code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,
            field TEXT NOT NULL,kind TEXT NOT NULL,source TEXT NOT NULL DEFAULT '',state TEXT NOT NULL,value_json TEXT NOT NULL DEFAULT 'null',
            evidence_json TEXT NOT NULL DEFAULT '{}',checked_at TEXT NOT NULL,expires_at REAL NOT NULL DEFAULT 0,
            PRIMARY KEY(code,field,kind,source))''')
        con.execute('CREATE INDEX quality_record_codes ON quality_field_records(code,kind)')

class WorkQuality:
    def __init__(self,db,catalog):self.db=db;self.catalog=catalog
    def dataset(self,codes=None):
        args=() if codes is None else (json.dumps(sorted(codes)),)
        def limit(sql,column):
            if codes is None:return sql
            connector=' AND ' if ' WHERE ' in sql else ' WHERE '
            return sql+connector+column+' IN (SELECT value FROM json_each(?))'
        with self.db.connect() as con:
            works={r['code']:dict(r) for r in con.execute(limit('SELECT * FROM works','code'),args)}
            tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            result={'works':works}
            for name,sql in {
                'actors':'SELECT aw.code,a.id,a.name,a.name_ja,a.name_zh,a.deleted_at FROM actor_works aw JOIN actors a ON a.id=aw.actor_id',
                'genres':"SELECT code,name FROM work_terms WHERE kind IN ('category','genre','tag')",
                'images':"SELECT * FROM work_images WHERE kind='cover'",'samples':'SELECT * FROM work_samples',
                'records':'SELECT * FROM quality_field_records','observations':'SELECT * FROM source_observations'}.items():
                table={'actors':'actor_works','genres':'work_terms','images':'work_images','samples':'work_samples','records':'quality_field_records','observations':'source_observations'}[name]
                rows=con.execute(limit(sql,'aw.code' if name=='actors' else 'code'),args) if table in tables else []
                grouped={}
                for r in rows:
                    if r['code'] in works:grouped.setdefault(r['code'],[]).append(dict(r))
                result[name]=grouped
        return result
    def record(self,con,code,field,kind,source,state,value=None,evidence=None,ttl=0):
        con.execute('''INSERT INTO quality_field_records VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(code,field,kind,source)
            DO UPDATE SET state=excluded.state,value_json=excluded.value_json,evidence_json=excluded.evidence_json,checked_at=excluded.checked_at,expires_at=excluded.expires_at''',
            (code,field,kind,source,state,dumps(value),dumps(evidence or {}),now(),time.time()+ttl if ttl else 0))
    def annotate(self,code,field,state,reason='',confirmed=False):
        code=self.catalog.require_code(code)
        if field not in LABELS or state not in {'auto','not_applicable','locked'}:raise StudioError('字段或标记无效')
        if state=='not_applicable' and field not in OPTIONAL:raise StudioError('此核心字段不能标为不适用')
        if not confirmed:raise StudioError('修改完整度标记需要确认',428)
        with self.db.connect() as con:
            if state=='auto':con.execute("DELETE FROM quality_field_records WHERE code=? AND field=? AND kind='override'",(code,field))
            else:self.record(con,code,field,'override','',state,None,{'reason':reason[:500]})
            audit(con,'quality.annotate',code,after={'field':field,'state':state,'reason':reason[:500]})
        return self.assess(code)
    def assess(self,code,data=None):
        data=data or self.dataset({code});w=data['works'].get(code)
        if not w:raise StudioError('作品不存在',404)
        notes=data['records'].get(code,[]);extras={r['field']:decode(r['value_json']) for r in notes if r['kind']=='extra' and r['state']=='verified'}
        actors=[r for r in data['actors'].get(code,[]) if not r.get('deleted_at')]
        cast=[r['name_ja'] or r['name_zh'] or r['name'] for r in actors]
        if not cast:cast=decode(w.get('performers_json','[]'),[]) or []
        genres=[r['name'] for r in data['genres'].get(code,[])]
        raw=w.get('summary_original') or w.get('description') or '';lang=w.get('summary_language') or language(raw)
        ja=w.get('title_ja') or (w.get('title') if language(w.get('title',''))=='ja' else '')
        zh=w.get('title_zh') or (w.get('title') if language(w.get('title',''))=='zh' else '')
        values={'code':w.get('catalog_code') or code,'title_ja':ja,'title_zh':zh,
            'actors':cast,'genres':genres,'summary_original':raw,'summary_ja':w.get('summary_ja') or (raw if lang=='ja' else ''),
            'summary_zh':w.get('summary_zh') or (raw if lang=='zh' else ''),
            **{f:w.get(f,'') for f in ['release_date','duration','studio','publisher','series','director']}}
        fields={}
        overrides=decode(w.get('metadata_overrides','{}'),{}) or {}
        for name,value in values.items():
            exists=bool(value and (not isinstance(value,str) or value.strip()))
            state='complete' if valid_field(name,value) else 'invalid' if exists else 'missing'
            machine=name=='summary_ja' and bool(w.get('summary_ja_machine')) or name=='summary_zh' and lang!='zh'
            fields[name]={'state':state,'value':value,'machine_translation':bool(machine),'original_language':lang if name.startswith('summary') else '',
                          'locked':name in overrides or name.startswith('summary_') and 'description' in overrides or name=='actors' and 'performers' in overrides or name in {'title_ja','title_zh'} and w.get('title_translation_status')=='manual'}
        if fields['summary_original']['state']=='complete' and invalid_reason(raw,w.get('title',''),code):fields['summary_original']['state']='invalid'
        image=next(iter(data['images'].get(code,[])),None);cover={'url_exists':bool(w.get('cover_url') or w.get('large_cover_url')),'file_exists':False,'decoded':False,'identity_verified':False}
        if image and re.fullmatch('[a-f0-9]{64}',image.get('cache_key') or ''):
            cover.update(inspect(self.db.data_dir/'images'/(image['cache_key']+'.img'),self.db.data_dir/'images'))
            expected=hashlib.sha256(('original:cover:'+image['downloaded_url']).encode()).hexdigest()
            cover['identity_verified']=bool(image['status']=='complete' and image['cache_key']==expected and image['downloaded_url'] in {w.get('cover_url'),w.get('large_cover_url')})
        fields['cover']={'state':'complete' if cover['decoded'] and cover['identity_verified'] else 'invalid' if cover['file_exists'] and not cover['decoded'] else 'pending' if cover['url_exists'] or cover['file_exists'] else 'missing',
                         'value':w.get('large_cover_url') or w.get('cover_url',''),'image':cover,'locked':bool({'cover_url','large_cover_url'}&set(overrides))}
        pictures=[]
        for row in data['samples'].get(code,[]):
            diag=decode(row.get('diagnostics_json','{}'),{}) or {};file=inspect(self.db.data_dir/'images/samples'/code/(row.get('cache_name') or '__missing__'),self.db.data_dir/'images/samples')
            if row.get('sha256') and file.get('sha256')!=row['sha256']:file.update(decoded=False,reason='图片缓存校验和不匹配')
            identity=diag.get('identity_status') in {'verified','source_validated'} and bool(diag.get('match_evidence') or diag.get('identity_basis'))
            pictures.append({'position':row['position'],'url_exists':bool(row.get('url')),'identity_verified':identity,'state':row['state'],**file})
        verified=[r for r in pictures if r['decoded'] and r['identity_verified'] and r['state']=='complete']
        partial=bool(verified) and any(r['state']!='duplicate' and not (r['decoded'] and r['identity_verified'] and r['state']=='complete') for r in pictures)
        fields['samples']={'state':'pending' if partial else 'complete' if verified else 'invalid' if any(r['file_exists'] and not r['decoded'] for r in pictures) else 'pending' if pictures or decode(w.get('sample_images','[]'),[]) else 'missing',
                           'value':len(verified),'images':pictures,'candidate_count':len(pictures)}
        for field in LABELS:
            f=fields[field];f.update(field=field,label=LABELS[field],reason=f.get('image',{}).get('reason',''))
            f['sources']=[{'source':r['source'],'evidence':decode(r['evidence_json'],{}),'checked_at':r['checked_at']} for r in notes if r['field']==field and r['kind'] in {'selected','extra'}]
            settings=[r for r in notes if r['field']==field and r['kind']=='override']
            if settings:
                note=settings[-1]
                if note['state']=='not_applicable':f['state']='not_applicable'
                f['locked']=note['state']=='locked' or f.get('locked',False)
                f['annotation']=decode(note['evidence_json'],{})
            conflicts=[r for r in notes if r['field']==field and r['kind']=='conflict' and r['state']=='pending']
            if conflicts:
                f['conflicts']=[{'candidate':decode(r['value_json']),'source':r['source'],'evidence':decode(r['evidence_json'],{})} for r in conflicts]
                if f['state']!='not_applicable':f['state']='pending';f['reason']='存在来源差异，已保留本地值，等待核对'
            checks=[r for r in notes if r['field']==field and r['kind']=='check' and (not r['expires_at'] or r['expires_at']>time.time())]
            if f['state'] in {'missing','invalid'} and checks:
                if any(r['state']=='pending' for r in checks):f['state']='pending'
                elif any(r['state']=='failed' for r in checks):f['state']='failed'
                elif all(r['state']=='not_provided' for r in checks):f['state']='not_provided'
                f['checks']=[{'source':r['source'],'state':r['state'],'evidence':decode(r['evidence_json'],{})} for r in checks]
            f['status_label']=STATES[f['state']]
        total=earned=0;groups=[]
        for label,weight,names in GROUPS:
            applicable=[fields[n] for n in names if fields[n]['state']!='not_applicable']
            if not applicable:continue
            factor=sum(float(f['state']=='complete') for f in applicable)/len(applicable)
            total+=weight;earned+=weight*factor;groups.append({'name':label,'weight':weight,'earned':round(weight*factor,2)})
        return {'code':code,'title':w.get('title_zh') or w.get('title') or code,'score':round(earned*100/total,1) if total else 100,
            'fields':fields,'groups':groups,'complete_count':sum(f['state']=='complete' for n,f in fields.items() if n!='summary_original'),
            'missing_count':sum(f['state'] in {'missing','invalid','not_provided','failed'} for n,f in fields.items() if n!='summary_original'),
            'pending_count':sum(f['state']=='pending' for n,f in fields.items() if n!='summary_original'),'needs':[n for n,f in fields.items() if f['state'] in {'missing','invalid','failed','not_provided'} and not f.get('locked')],
            'pending':[n for n,f in fields.items() if f['state']=='pending'],'checked_at':now(),'local_only':True}
    def listing(self,codes=None,q='',max_score=100,missing='',sort='score',page=1,size=24):
        data=self.dataset(set(codes) if codes is not None else None)
        items=[self.assess(code,data) for code in data['works']]
        items=[r for r in items if (not q or q.casefold() in (r['code']+' '+r['title']).casefold()) and r['score']<=max_score and (not missing or r['fields'].get(missing,{}).get('state') not in {'complete','not_applicable'})]
        items.sort(key=lambda r:(-r['score'] if sort=='score_desc' else r['code'] if sort=='code' else r['score'],r['code']))
        total=len(items);return {'items':items[(page-1)*size:page*size],'total':total,'page':page,'page_size':size,'local_only':True}
