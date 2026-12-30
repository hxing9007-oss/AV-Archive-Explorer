"""Read-only, batch catalogue classification from verified local work identities."""
import json,re,time
from collections import defaultdict
from pathlib import Path
from .metasources.identity import query_code
from .code_aliases import variants
from .private_sources import read_r18
from .metasources.r18local import CODE_KEY

REVISION=1

def labels(value):
    if isinstance(value,str):
        text=value.strip()
        if text.startswith(('[','{')):
            try:return labels(json.loads(text))
            except ValueError:pass
        value=re.split(r'[,，;；|\n]+',text)
    elif isinstance(value,dict):
        value=[value.get('name_ja') or value.get('name') or value.get('label') or value.get('title') or value.get('name_en') or '']
    if not isinstance(value,(list,tuple)):return []
    result=[]
    for item in value:
        if isinstance(item,(dict,list,tuple)):result.extend(labels(item));continue
        if not isinstance(item,str):continue
        item=item.strip()
        if item and len(item)<=150 and item.casefold() not in {'unknown','none','null','n/a','未知','暂无','暂无标签'} and item not in result:result.append(item)
    return list(dict.fromkeys(result))

def row_labels(row):
    return labels([label for field in ('genres','tags','categories') for label in labels(row.get(field))])

def chunks(values,size=300):
    values=list(values)
    for offset in range(0,len(values),size):yield values[offset:offset+size]

class CatalogTags:
    def __init__(self,db,multi):self.db=db;self.multi=multi
    def stamp(self):
        config=self.multi.private_sources.config()
        if not config.get('enabled'):return ''
        path=Path(config.get('database_path',''))
        try:s=path.stat();return str(path.resolve())+':'+str(s.st_size)+':'+str(s.st_mtime_ns)
        except OSError:return ''
    def enrich(self,entries,previous=None):
        started=time.monotonic();before=sum(bool(row_labels(e)) for e in entries);counts=defaultdict(int)
        for entry in entries:
            entry['genres']=row_labels(entry)
            if not entry['genres']:
                entry['genres']=labels([g for origin in entry.get('origins',[]) for g in row_labels(origin.get('row',{}))])
        missing={e['code']:e for e in entries if not e['genres']}
        # Local user classifications always have priority. No per-work connections.
        with self.db.connect() as con:
            for batch in chunks(missing):
                for row in con.execute('SELECT code,name FROM work_terms WHERE code IN ('+','.join('?' for _ in batch)+')',batch):
                    missing[row['code']]['genres']=labels([*missing[row['code']]['genres'],row['name']])
            for batch in chunks([code for code,e in missing.items() if not e['genres']]):
                rows=con.execute('SELECT code,payload FROM source_work_previews WHERE code IN ('+','.join('?' for _ in batch)+') AND expires_at>? ORDER BY created_at DESC',batch+[time.time()])
                for row in rows:
                    entry=missing[row['code']]
                    if entry['genres']:continue
                    try:payload=json.loads(row['payload'])
                    except (ValueError,TypeError):continue
                    for record in payload.get('records',[]):
                        try:match=query_code(record.get('code',''))==entry['code']
                        except ValueError:match=False
                        if match and row_labels(record):entry['genres']=row_labels(record);entry['genre_source']=record.get('source','cache');break
        stamp=self.stamp();previous=previous or {}
        skip_private=previous.get('revision')==REVISION and previous.get('private_stamp')==stamp and time.time()-previous.get('checked_at',0)<3600
        missing={code:e for code,e in missing.items() if not e['genres']}
        if missing and stamp and not skip_private:
            try:self.private(missing,counts)
            except Exception as error:
                from .studio_common import StudioError
                if not isinstance(error,(OSError,ValueError,StudioError)):raise
                counts['private_failed']=len(missing)
                for entry in missing.values():entry['genre_error']='私人源分类读取失败，现有资料保留'
        for entry in entries:
            entry['genre_status']='ready' if entry['genres'] else 'identity_pending' if entry.get('genre_identity_pending') else 'missing'
        return {'revision':REVISION,'private_stamp':stamp,'checked_at':time.time(),'total':len(entries),'tagged':sum(bool(e['genres']) for e in entries),
                'filled':sum(bool(e['genres']) for e in entries)-before,'missing':sum(not e['genres'] for e in entries),'local_only':True,'seconds':round(time.monotonic()-started,3),**counts}
    def private(self,missing,counts):
        options=self.multi.private_sources.config();keys=set()
        for code,entry in missing.items():
            keys.add(re.sub(r'[-_\s]','',code.upper()))
            for origin in entry.get('origins',[]):
                if origin.get('source')=='r18local' and origin.get('row',{}).get('dvd_id'):
                    keys.add(re.sub(r'[-_\s]','',origin['row']['dvd_id'].upper()))
        candidates=defaultdict(list)
        with read_r18(options['database_path']) as con:
            def lookup(search):
                counts['private_lookup_keys']+=len(search)
                for batch in chunks(search):
                    rows=con.execute('SELECT content_id,dvd_id,title_ja,title_en FROM derived_video WHERE '+CODE_KEY+' COLLATE NOCASE IN ('+','.join('?' for _ in batch)+')',batch)
                    for row in rows:
                        try:code=query_code(row['dvd_id'])
                        except ValueError:continue
                        if code in missing:candidates[code].append(dict(row))
            lookup(keys)
            # Canonical releases are preferred. Decorations are only queried for
            # works absent from the first indexed batch, rather than every work.
            extra={re.sub(r'[-_\s]','',v.upper()) for code in missing if code not in candidates for v in variants(code)}-keys
            if extra:lookup(extra)
            chosen={}
            for code,rows in candidates.items():
                trusted={o.get('row',{}).get('content_id') for o in missing[code].get('origins',[]) if o.get('source')=='r18local'}
                exact=[r for r in rows if r['content_id'] in trusted]
                if exact:rows=exact
                # Similar display IDs are insufficient to choose between different titles.
                titles={re.sub(r'\s+','',r['title_ja'] or r['title_en'] or '') for r in rows}
                if len(titles)>1 and not exact:
                    missing[code]['genre_identity_pending']=True;counts['identity_pending']+=1;continue
                chosen[code]=rows
            cid_to_code={r['content_id']:code for code,rows in chosen.items() for r in rows}
            found=defaultdict(list)
            for batch in chunks(cid_to_code):
                rows=con.execute('SELECT l.content_id,c.name_ja,c.name_en FROM derived_video_category l JOIN derived_category c ON c.id=l.category_id WHERE l.content_id IN ('+','.join('?' for _ in batch)+')',batch)
                for row in rows:found[cid_to_code[row['content_id']]].extend(labels(row['name_ja'] or row['name_en']))
            for code,values in found.items():
                entry=missing[code];entry['genres']=labels(values);entry['genre_source']='r18local'
                entry['genre_evidence']=[{'code':r['dvd_id'],'cid':r['content_id']} for r in chosen[code]]
                counts['private_filled']+=1
