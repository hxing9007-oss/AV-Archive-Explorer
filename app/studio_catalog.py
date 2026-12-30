"""全库只读检索与由用户明确提交的个人偏好。AI 只获得结构化检索入口。"""
from __future__ import annotations
import json,re,sqlite3
from functools import lru_cache
from unicodedata import normalize
from pathlib import Path
from datetime import datetime
from urllib.parse import quote
from pydantic import BaseModel,ConfigDict,Field
from typing import Literal
from .database import now
from .language import match_key
from .studio_common import StudioError,audit,bounded_text,digest,dumps,page_values,sql_like,require_confirmation


@lru_cache(maxsize=16384)
def searchable_code(value):
    compact=re.sub(r'[-_\s]+','',normalize('NFKC',value or '').upper())
    match=re.fullmatch(r'([0-9A-Z]*[A-Z])([0-9]+)',compact)
    return match[1]+(match[2].lstrip('0') or '0') if match else None

class SearchFilters(BaseModel):
    model_config=ConfigDict(extra='forbid')
    q:str=Field(default='',max_length=300)
    actor_ids:list[int]=Field(default_factory=list,max_length=30)
    actor_names:list[str]=Field(default_factory=list,max_length=20)
    actor_mode:Literal['any','all']='any'
    include_tags:list[str]=Field(default_factory=list,max_length=40)
    exclude_tags:list[str]=Field(default_factory=list,max_length=40)
    year_min:int|None=Field(default=None,ge=1900,le=2100)
    year_max:int|None=Field(default=None,ge=1900,le=2100)
    rating_min:float|None=Field(default=None,ge=0,le=10)
    rating_max:float|None=Field(default=None,ge=0,le=10)
    favorite:bool|None=None
    watch_state:Literal['all','unwatched','watching','want','watched']='all'
    interested:int|None=Field(default=None,ge=-1,le=1)
    has_local:bool|None=None
    details_complete:bool|None=None
    similar_to:str=Field(default='',max_length=100)
    sort:Literal['release','latest','rating','code']='release'
    limit:int=Field(default=12,ge=1,le=30)

WATCH_SQL="""CASE WHEN COALESCE(p.watch_state,'')<>'' THEN p.watch_state
 WHEN EXISTS(SELECT 1 FROM work_video_links lv JOIN video_playback vp ON vp.video_id=lv.video_id WHERE lv.code=w.code AND vp.completed=1) THEN 'watched'
 WHEN EXISTS(SELECT 1 FROM work_video_links lv JOIN video_playback vp ON vp.video_id=lv.video_id WHERE lv.code=w.code AND vp.position>0) THEN 'watching'
 ELSE 'unwatched' END"""

def file_exists(value):
    try:return bool(value and Path(value).is_file())
    except OSError:return False

class CatalogService:
    def __init__(self,db,library):self.db=db;self.library=library
    def require_code(self,code):
        with self.db.connect() as con:row=con.execute('SELECT code FROM works WHERE code=? COLLATE NOCASE',(code,)).fetchone()
        if not row:raise StudioError('本地作品不存在',404)
        return row[0]
    def resolve_actors(self,filters):
        from .actor_identity import primary
        result=list(dict.fromkeys(filters.actor_ids))
        if not result and not filters.actor_names:return []
        with self.db.connect() as con:
            for actor_id in result:
                if not con.execute('SELECT 1 FROM actors WHERE id=?',(actor_id,)).fetchone():raise StudioError('演员筛选包含不存在的记录')
            for name in filters.actor_names:
                rows=con.execute('''SELECT DISTINCT m.actor_id FROM actors a JOIN actor_identity_map m ON m.member_id=a.id LEFT JOIN actor_profiles ap ON ap.actor_id=a.id
                    LEFT JOIN actor_fusion_display fd ON fd.actor_id=m.actor_id
                    LEFT JOIN actor_aliases al ON al.actor_id=a.id WHERE a.deleted_at IS NULL AND
                    (al.normalized=? OR a.name=? OR a.name_zh=? OR a.name_ja=? OR a.custom_name=? OR ap.stage_name=? OR fd.name=?
                    OR EXISTS(SELECT 1 FROM metadata_labels ml WHERE ml.kind='actor_name' AND ml.original IN(a.name,a.name_zh,a.name_ja,a.custom_name,ap.stage_name) AND ml.zh=?))''',
                    (match_key(name),name,name,name,name,name,name,name)).fetchall()
                if not rows:raise StudioError('本地没有演员“'+bounded_text(name,100)+'”，请在演员中心确认姓名')
                if len(rows)>1:raise StudioError('演员“'+bounded_text(name,100)+'”存在多个档案，请使用演员筛选明确选择')
                result.append(rows[0][0])
            return list(dict.fromkeys(primary(con,actor) for actor in result))
    def conditions(self,filters,recommend=False):
        clauses=['1=1'];args=[];actor_ids=self.resolve_actors(filters)
        if actor_ids:
            if filters.actor_mode=='all':
                for actor_id in actor_ids:clauses.append('EXISTS(SELECT 1 FROM identity_works aw WHERE aw.code=w.code AND aw.actor_id=?)');args.append(actor_id)
            else:clauses.append('EXISTS(SELECT 1 FROM identity_works aw WHERE aw.code=w.code AND aw.actor_id IN ('+','.join('?' for _ in actor_ids)+'))');args.extend(actor_ids)
        for key,excluded in [('include_tags',False),('exclude_tags',True)]:
            for tag in getattr(filters,key):
                clauses.append(('NOT ' if excluded else '')+'''EXISTS(SELECT 1 FROM work_terms wt LEFT JOIN term_labels tl ON tl.original=wt.name
                    WHERE wt.code=w.code AND (wt.name=? COLLATE NOCASE OR tl.zh=? COLLATE NOCASE OR wt.name IN(SELECT canonical FROM tag_aliases WHERE alias=? COLLATE NOCASE)))''');args.extend([tag]*3)
        for key,operator in [('year_min','>='),('year_max','<=')]:
            value=getattr(filters,key)
            if value is not None:clauses.append('CAST(substr(w.release_date,1,4) AS INTEGER)'+operator+'?');args.append(value)
        for key,operator in [('rating_min','>='),('rating_max','<=')]:
            value=getattr(filters,key)
            if value is not None:clauses.append('COALESCE(p.rating,0)'+operator+'?');args.append(value)
        if filters.favorite is not None:clauses.append('w.favorite=?');args.append(int(filters.favorite))
        if filters.watch_state!='all':clauses.append('('+WATCH_SQL+')=?');args.append(filters.watch_state)
        if filters.interested is not None:clauses.append('COALESCE(p.interested,0)=?');args.append(filters.interested)
        elif recommend:clauses.append('COALESCE(p.interested,0)<>-1')
        if filters.details_complete is not None:clauses.append("(w.is_detail_fetched=1 OR w.metadata_status='complete')=?");args.append(int(filters.details_complete))
        if filters.has_local is not None:
            clauses.append(('' if filters.has_local else 'NOT ')+'''EXISTS(SELECT 1 FROM work_video_links l JOIN video_files v ON v.id=l.video_id
                WHERE l.code=w.code AND v.source_id IS NULL AND file_exists(v.local_path)=1)''')
        if filters.q.strip():
            query=filters.q.strip()
            tokens=[query] if searchable_code(query) and re.fullmatch(r'[A-Za-z0-9_ -]+',query) else query.split()[:8]
            for token in tokens:
                number=searchable_code(token)
                identifiers='OR search_code(w.code) LIKE ? OR search_code(w.catalog_code) LIKE ?' if number else ''
                clauses.append('''(w.code LIKE ? ESCAPE '\\' OR w.title LIKE ? ESCAPE '\\' OR w.title_zh LIKE ? ESCAPE '\\'
                 OR w.title_ja LIKE ? ESCAPE '\\' OR w.description LIKE ? ESCAPE '\\' OR COALESCE(p.notes,'') LIKE ? ESCAPE '\\'
                 '''+identifiers+'''
                 OR EXISTS(SELECT 1 FROM work_terms qt LEFT JOIN term_labels ql ON ql.original=qt.name WHERE qt.code=w.code AND (qt.name LIKE ? ESCAPE '\\' OR ql.zh LIKE ? ESCAPE '\\')))''')
                args.extend([sql_like(token)]*6+([number+'%']*2 if number else [])+[sql_like(token)]*2)
        if filters.year_min and filters.year_max and filters.year_min>filters.year_max:raise StudioError('起始年份不能晚于结束年份')
        if filters.rating_min is not None and filters.rating_max is not None and filters.rating_min>filters.rating_max:raise StudioError('最低评分不能高于最高评分')
        return ' AND '.join(clauses),args
    def search(self,filters,page=1,size=24,recommend=False):
        page,size=page_values(page,size);where,args=self.conditions(filters,recommend)
        order={'release':'w.release_date DESC,w.code','latest':'w.first_seen_at DESC,w.code','rating':'COALESCE(p.rating,-1) DESC,w.code','code':'w.code COLLATE NOCASE'}[filters.sort]
        with self.db.connect() as con:
            con.create_function('file_exists',1,file_exists)
            con.create_function('search_code',1,searchable_code,deterministic=True)
            total=con.execute('SELECT COUNT(*) FROM works w LEFT JOIN work_preferences p ON p.code=w.code WHERE '+where,args).fetchone()[0]
            rows=con.execute('''SELECT w.code,w.catalog_code,w.title,w.title_zh,w.title_ja,w.release_date,w.is_detail_fetched,
                w.metadata_status,w.favorite,p.rating,p.notes,p.interested,p.watched_at,'''+WATCH_SQL+''' AS watch_state,
                EXISTS(SELECT 1 FROM work_video_links l JOIN video_files v ON v.id=l.video_id
                    WHERE l.code=w.code AND file_exists(v.local_path)) AS has_local
                FROM works w LEFT JOIN work_preferences p ON p.code=w.code WHERE '''+where+' ORDER BY '+order+' LIMIT ? OFFSET ?',[*args,size,(page-1)*size]).fetchall()
            items=self.cards(con,rows)
        return {'items':items,'total':total,'page':page,'page_size':size,'filters':filters.model_dump()}

    def cards(self,con,rows):
        if not rows:return []
        from .bilingual import actor_label_lookup,actor_labels
        from .cover_quality import inspect_file
        from .images import local_image
        from collections import defaultdict
        codes=json.dumps([row['code'] for row in rows])
        actors,tags,images=defaultdict(list),defaultdict(list),defaultdict(list)
        for row in con.execute('''WITH page_cast AS (
            SELECT DISTINCT aw.code,COALESCE(f.primary_id,aw.actor_id) AS actor_id
            FROM json_each(?) j CROSS JOIN actor_works aw ON aw.code=j.value
            LEFT JOIN actor_fusions f ON f.member_id=aw.actor_id
            ORDER BY aw.code,actor_id
          )
          SELECT aw.code,a.id,COALESCE(fd.name,NULLIF(a.custom_name,''),NULLIF(a.name_zh,''),a.name) AS name,
            a.name_ja,a.custom_name,a.name AS source_name,fd.name AS fusion_name,ap.avatar_key
            FROM page_cast aw JOIN actors a ON a.id=aw.actor_id LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id
            LEFT JOIN actor_profiles ap ON ap.actor_id=COALESCE(fd.portrait_id,a.id)''',(codes,)):
            item=dict(row);code=item.pop('code');fused=item.pop('fusion_name')
            item['avatar_image']='/api/studio/actors/'+str(item['id'])+'/avatar' if item.pop('avatar_key') else ''
            actors[code].append((item,fused))
        actor_label=actor_label_lookup(con,(item for cast in actors.values() for item,_ in cast))
        for row in con.execute('''SELECT DISTINCT t.code,t.name,COALESCE(l.zh,t.name) AS zh FROM work_terms t
            LEFT JOIN term_labels l ON l.original=t.name WHERE t.code IN (SELECT value FROM json_each(?)) ORDER BY zh''',(codes,)):
            tags[row['code']].append({'original':row['name'],'ja':row['name'],'zh':row['zh']})
        for row in con.execute('''SELECT code,cache_key FROM work_images WHERE status='complete' AND kind IN ('cover','large')
            AND code IN (SELECT value FROM json_each(?)) ORDER BY kind''',(codes,)):
            images[row['code']].append(row['cache_key'])
        result=[]
        for row in rows:
            work=dict(row);code=work['code']
            for item,fused in actors[code]:
                actor_labels(con,item,actor_label)
                if fused:item['display_name']=item['display_name_zh']=fused
            work['actors']=[item for item,_ in actors[code]]
            work['genre_labels']=tags[code];work['genres']=list(dict.fromkeys(tag['zh'] for tag in tags[code]))
            work['display_code']=work['catalog_code'] or (code if not code.startswith('LOCAL-') else '')
            work['image_url']='/api/library/works/'+quote(code,safe='')+'/cover'
            for key in images[code]:
                cached=local_image(self.db.data_dir/'images',key)
                if cached:
                    revision=inspect_file(cached[0])['revision']
                    if revision:work['image_url']+='?cover='+revision
                    break
            result.append(self.card_payload(work,self.preference_payload(work),bool(work['has_local'])))
        return result
    def selected_codes(self,filters):
        where,args=self.conditions(filters)
        with self.db.connect() as con:
            con.create_function('file_exists',1,file_exists)
            con.create_function('search_code',1,searchable_code,deterministic=True)
            codes=[row[0] for row in con.execute('SELECT w.code FROM works w LEFT JOIN work_preferences p ON p.code=w.code WHERE '+where+' ORDER BY w.code',args)]
        return {'codes':codes,'total':len(codes)}
    def candidate_codes(self,filters):
        where,args=self.conditions(filters,True)
        with self.db.connect() as con:
            con.create_function('file_exists',1,file_exists)
            con.create_function('search_code',1,searchable_code,deterministic=True)
            return [r[0] for r in con.execute('SELECT w.code FROM works w LEFT JOIN work_preferences p ON p.code=w.code WHERE '+where+' ORDER BY w.release_date DESC,w.code LIMIT 5000',args)]
    def preference(self,code):
        code=self.require_code(code)
        with self.db.connect() as con:
            row=con.execute('SELECT w.favorite,p.rating,p.notes,p.interested,p.watched_at,'+WATCH_SQL+''' AS watch_state FROM works w
                LEFT JOIN work_preferences p ON p.code=w.code WHERE w.code=?''',(code,)).fetchone()
        return self.preference_payload(row)

    @staticmethod
    def preference_payload(row):
        return {'favorite':bool(row['favorite']),'rating':row['rating'],'notes':row['notes'] or '',
                'interested':row['interested'] or 0,'watched_at':row['watched_at'],'watch_state':row['watch_state']}
    def card(self,code):
        work=self.library.work(code)
        return self.card_payload(work,self.preference(code),any(v.get('local_path') and v['available'] for v in work['videos']))

    @staticmethod
    def card_payload(work,preference,has_local):
        return {'code':work['code'],'display_code':work['display_code'],'title':work['title_zh'] or work['title'],'title_ja':work['title_ja'],'title_original':work['title'],'genre_labels':work.get('genre_labels',[]),
                'release_date':work['release_date'],'actors':work['actors'],'genres':work['genres'],'image_url':work['image_url'],
                'is_detail_fetched':bool(work['is_detail_fetched']),'details_complete':bool(work['is_detail_fetched'] or work['metadata_status']=='complete'),'has_local':has_local,
                'preference':preference,'detail_url':'/works/'+quote(work['code'],safe='')}
    def update_preference(self,code,values):
        code=self.require_code(code);before=self.preference(code);allowed={'watch_state','interested','rating','notes','watched_at','favorite'}
        if set(values)-allowed:raise StudioError('包含不支持的偏好字段')
        if 'favorite' in values and not isinstance(values['favorite'],bool):raise StudioError('收藏状态必须为布尔值')
        if 'watch_state' in values and values['watch_state'] not in {'','unwatched','watching','want','watched'}:raise StudioError('观看状态无效')
        if values.get('rating') is not None and not 0<=float(values['rating'])<=10:raise StudioError('评分范围为 0～10')
        if 'interested' in values and values['interested'] not in {-1,0,1}:raise StudioError('兴趣反馈无效')
        if 'notes' in values:values['notes']=bounded_text(values['notes'],20000)
        if values.get('watched_at'):
            try:datetime.fromisoformat(values['watched_at'].replace('Z','+00:00'))
            except ValueError:raise StudioError('观看时间应为有效 ISO 日期时间') from None
        if values.get('watch_state')=='watched' and not values.get('watched_at'):values['watched_at']=now()
        with self.db.connect() as con:
            con.execute('INSERT OR IGNORE INTO work_preferences(code,updated_at) VALUES(?,?)',(code,now()))
            if 'favorite' in values:con.execute('UPDATE works SET favorite=? WHERE code=?',(int(values['favorite']),code))
            changes={k:v for k,v in values.items() if k!='favorite'};changes['updated_at']=now()
            con.execute('UPDATE work_preferences SET '+','.join(k+'=?' for k in changes)+' WHERE code=?',[*changes.values(),code])
            audit(con,'work.preference',code,before,values)
        self.refresh_text([code]);return self.preference(code)
    def feedback(self,code,action):
        values={'interested':{'interested':1},'not_interested':{'interested':-1},'watched':{'watch_state':'watched'},
                'want':{'watch_state':'want'},'favorite':{'favorite':True},'unfavorite':{'favorite':False},'neutral':{'interested':0}}
        if action not in values:raise StudioError('反馈操作不在白名单中')
        result=self.update_preference(code,values[action])
        with self.db.connect() as con:con.execute('INSERT INTO recommendation_feedback(code,action,created_at) VALUES(?,?,?)',(code,action,now()))
        return result
    def clear_history(self,code,confirmed=False):
        require_confirmation(confirmed);code=self.require_code(code)
        with self.db.connect() as con:
            before=[dict(r) for r in con.execute('SELECT * FROM video_playback WHERE video_id IN(SELECT video_id FROM work_video_links WHERE code=?)',(code,))]
            con.execute('DELETE FROM video_playback WHERE video_id IN(SELECT video_id FROM work_video_links WHERE code=?)',(code,))
            con.execute("UPDATE work_preferences SET watch_state='',watched_at=NULL,updated_at=? WHERE code=?",(now(),code))
            audit(con,'history.clear',code,{'records':len(before)},None)
        return self.preference(code)
    def link_actor(self,code,actor_id,remove=False,confirmed=False):
        require_confirmation(confirmed);code=self.require_code(code)
        with self.db.connect() as con:
            if not con.execute('SELECT 1 FROM actors WHERE id=?',(actor_id,)).fetchone():raise StudioError('演员不存在',404)
            if remove:con.execute('DELETE FROM actor_works WHERE code=? AND actor_id=?',(code,actor_id))
            else:con.execute('INSERT OR IGNORE INTO actor_works VALUES(?,?)',(actor_id,code))
            audit(con,'actor.unlink' if remove else 'actor.link',code,None,{'actor_id':actor_id})
        self.refresh_text([code]);return self.library.work(code)['actors']
    def documents(self,codes=None):
        selected=' IN (SELECT value FROM json_each(?))'
        args=() if codes is None else (json.dumps(list(codes)),)
        def restricted(column):
            return '' if codes is None else ' WHERE '+column+selected
        with self.db.connect() as con:
            works=[dict(r) for r in con.execute('''SELECT w.*,p.notes,p.rating,p.interested FROM works w LEFT JOIN work_preferences p ON p.code=w.code'''+restricted('w.code'),args)]
            tags={};actors={};actor_ids={};aliases={}
            alias_filter='' if codes is None else ' WHERE actor_id IN (SELECT actor_id FROM actor_works'+restricted('code')+')'
            for row in con.execute('SELECT actor_id,alias FROM actor_aliases'+alias_filter,args):aliases.setdefault(row[0],[]).append(row[1])
            for row in con.execute('''SELECT t.code,t.name,COALESCE(l.zh,t.name) AS label FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name'''+restricted('t.code'),args):
                tags.setdefault(row['code'],set()).update([row['name'],row['label']])
            for row in con.execute('''SELECT aw.code,a.id,COALESCE(NULLIF(a.custom_name,''),NULLIF(ap.stage_name,''),NULLIF(a.name_zh,''),a.name) AS name,a.name_ja
                FROM actor_works aw JOIN actors a ON a.id=aw.actor_id LEFT JOIN actor_profiles ap ON ap.actor_id=a.id'''+restricted('aw.code'),args):
                actors.setdefault(row['code'],set()).update([row['name'],row['name_ja'],*aliases.get(row['id'],[])])
                actor_ids.setdefault(row['code'],set()).add(row['id'])
        result={}
        for work in works:
            code=work['code'];genres=sorted(tags.get(code,set()));cast=sorted(n for n in actors.get(code,set()) if n)
            body='\n'.join(filter(None,[code,work['title_zh'],work['title_ja'],work['title'],work['release_date'],
                '演员：'+'、'.join(cast),'标签：'+'、'.join(genres),work['series'],work['studio'],work['description'],work['notes']]))[:9000]
            result[code]={'code':code,'body':body,'hash':digest(body),'tags':set(genres),'actor_ids':actor_ids.get(code,set()),
                          'favorite':bool(work['favorite']),'rating':work['rating'],'interested':work['interested'] or 0}
        return result
    def refresh_text(self,codes=None):
        if codes is not None:codes=tuple(dict.fromkeys(codes))
        docs=self.documents(codes)
        with self.db.connect() as con:
            sql='SELECT code,content_hash FROM search_documents'
            rows=con.execute(sql) if codes is None else con.execute(sql+' WHERE code IN (SELECT value FROM json_each(?))',(json.dumps(codes),))
            old=dict(rows)
            for code,doc in docs.items():
                if old.get(code)==doc['hash']:continue
                con.execute('DELETE FROM work_search WHERE code=?',(code,));con.execute('INSERT INTO work_search(code,body) VALUES(?,?)',(code,doc['body']))
                con.execute('INSERT INTO search_documents VALUES(?,?) ON CONFLICT(code) DO UPDATE SET content_hash=excluded.content_hash',(code,doc['hash']))
            for code in set(old)-set(docs):con.execute('DELETE FROM work_search WHERE code=?',(code,));con.execute('DELETE FROM search_documents WHERE code=?',(code,))
        return len(docs)

    def repair_text_batch(self, after, size=96):
        with self.db.maintenance_lock:
            with self.db.connect() as con:
                codes=tuple(row[0] for row in con.execute(
                    '''SELECT w.code FROM works w LEFT JOIN search_documents s ON s.code=w.code
                    WHERE w.code>? AND s.code IS NULL ORDER BY w.code LIMIT ?''', (after, size)
                ))
            if codes:
                self.refresh_text(codes)
        return codes

    def fulltext(self,query,docs):
        tokens=re.findall(r'[\w\u3400-\u9fff]{3,}',query)[:8]
        if not tokens:return set()
        expression=' OR '.join('"'+t.replace('"','""')+'"' for t in tokens)
        try:
            with self.db.connect() as con:
                rows=con.execute('''SELECT ws.code,sd.content_hash FROM work_search ws JOIN search_documents sd ON sd.code=ws.code
                    WHERE work_search MATCH ? ORDER BY rank LIMIT 200''',(expression,)).fetchall()
            return {r[0] for r in rows if r[0] in docs and docs[r[0]]['hash']==r[1]}
        except sqlite3.OperationalError:return set()
    def save_search(self,name,filters):
        name=bounded_text(name,100)
        if not name:raise StudioError('请填写筛选名称')
        with self.db.connect() as con:
            identity=con.execute('INSERT INTO saved_searches(name,filters,created_at) VALUES(?,?,?)',(name,dumps(filters.model_dump()),now())).lastrowid
            audit(con,'search.save',identity,None,{'name':name})
        return {'id':identity,'name':name,'filters':filters.model_dump()}
    def saved(self):
        with self.db.connect() as con:return [{**dict(r),'filters':json.loads(r['filters'])} for r in con.execute('SELECT * FROM saved_searches ORDER BY id DESC')]
    def delete_search(self,identity,confirmed=False):
        require_confirmation(confirmed)
        with self.db.connect() as con:
            con.execute('DELETE FROM saved_searches WHERE id=?',(identity,));audit(con,'search.delete',identity)
