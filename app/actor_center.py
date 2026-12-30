"""演员职业资料与按需目录。只采用公开响应，名称相同不会自动合并。"""
from __future__ import annotations
from collections import defaultdict
from dataclasses import asdict
from . import actor_identity
import asyncio,hashlib,io,json,re,time,logging
from urllib.parse import quote,urljoin,urlsplit,parse_qs,urlencode,urlunsplit
from uuid import uuid4
from bs4 import BeautifulSoup
from PIL import Image
from .database import now,actor_name
from .language import match_key
from .metadata import MetadataError,plain,names,image_value,parse_metadata,public_url
from .models import Work
from .sources import ADAPTERS,CrawlError,normalize_code
from .studio_common import StudioError,audit,bounded_text,digest,dumps,require_confirmation,sql_like
from .video import code_key

def get_path(value,path):
    for part in path.split('.'):
        if not isinstance(value,dict):return None
        value=value.get(part)
    return value

def json_items(raw,path=''):
    try:value=json.loads(raw)
    except ValueError:raise StudioError('资料源未返回有效 JSON') from None
    if path:value=get_path(value,path)
    if isinstance(value,dict):value=value.get('items',value.get('results',value.get('actors',value.get('works',value))))
    result=value if isinstance(value,list) else [value]
    if len(result)>100:raise StudioError('此页超过 100 条记录，请配置支持分页的公开资料接口')
    return result

def person_record(obj,url,label,mapping=None):
    mapping=mapping or {}
    def value(key,*defaults):
        for path in ([mapping[key]] if key in mapping else defaults):
            item=get_path(obj,path)
            if item not in (None,'',[]):return item
        return ''
    stage=plain(value('name','name','stage_name'))[:100]
    if not stage:return None
    profile=value('source_url','url','@id') or url
    try:profile=public_url(urljoin(url,str(profile)))
    except MetadataError:return None
    identifier=value('external_id','identifier','id')
    if isinstance(identifier,dict):identifier=identifier.get('value','')
    aliases=value('aliases','alternateName','aliases')
    if isinstance(aliases,str):aliases=re.split(r'[,，、;；/]',aliases)
    record={'name':stage,'aliases':names(aliases),'biography':plain(value('biography','description','biography'))[:12000],
        'occupation':'、'.join(names(value('occupation','jobTitle','hasOccupation','occupation'))),
        'activities':plain(value('activities','publicActivities','activities'))[:5000],
        'avatar_url':image_value(value('avatar_url','image','avatar'),profile),'source_url':profile,'source_name':label,
        'external_id':str(identifier).strip()[:250] or profile,'catalog_url':''}
    catalog=value('catalog_url','catalog_url')
    if catalog:
        try:record['catalog_url']=public_url(urljoin(profile,str(catalog)))
        except MetadataError:pass
    return record

def parse_people(raw,url,label,kind='html',mapping=None,items_path=''):
    if kind=='json':objects=json_items(raw,items_path)
    else:
        soup=BeautifulSoup(raw,'html.parser');title=soup.title.get_text(' ',strip=True).lower() if soup.title else ''
        if any(t in title for t in ('just a moment','captcha','access denied','verify you are human')) or soup.select_one('#challenge-form'):raise StudioError('资料源要求验证或禁止访问，已停止',403)
        objects=[]
        def walk(item):
            if isinstance(item,list):
                for child in item:walk(child)
            elif isinstance(item,dict):
                types=item.get('@type',[]);types=types if isinstance(types,list) else [types]
                if any(str(t).lower()=='person' for t in types):objects.append(item)
                for key in ('@graph','mainEntity','itemListElement','item'):
                    if isinstance(item.get(key),(list,dict)):walk(item[key])
        for script in soup.select('script[type="application/ld+json"]'):
            try:walk(json.loads(script.string or script.get_text()))
            except (ValueError,TypeError):continue
    result=[]
    for obj in objects:
        if isinstance(obj,dict):
            record=person_record(obj,url,label,mapping)
            if record:result.append(record)
    return result[:30]

class ActorCenter:
    def __init__(self,db,catalog,metadata,settings):self.db=db;self.catalog=catalog;self.metadata=metadata;self.settings=settings
    def decorate_avatar(self,actor,status=None):
        from .actor_avatars import ActorAvatars
        avatars=ActorAvatars(self.db,self);cached=avatars.cached(actor);status=avatars.status(actor['id']) if status is None else status
        actor['avatar_image']='/api/studio/actors/'+str(actor['id'])+'/avatar?v='+actor['avatar_key'] if cached else ''
        actor['avatar_status']={**status,'state':'complete' if cached and status['state']=='missing' else status['state'],'cached':cached}
        return actor
    def identity_display(self,con,data):
        pref=actor_identity.display(con,data['id'])
        if not pref:return
        data['display_name']=data['display_name_zh']=pref['name']
        data['avatar_key']=con.execute("SELECT COALESCE((SELECT avatar_key FROM actor_profiles WHERE actor_id=?),'')",(pref['portrait_id'],)).fetchone()[0]
        names=con.execute('SELECT name,name_zh,name_ja,custom_name,stage_name,alias FROM identity_names WHERE actor_id=?',(data['id'],))
        data['aliases']=list(dict.fromkeys(value for row in names for value in row if value))
    def sources(self):
        deleted=self.multi_source.deleted_keys() if hasattr(self,'multi_source') else set()
        with self.db.connect() as con:return [{**dict(r),'profile_map':json.loads(r['profile_map']),'catalog_map':json.loads(r['catalog_map'])} for r in con.execute("SELECT * FROM public_actor_sources WHERE adapter NOT IN ('javbus','javdb') ORDER BY id") if 'custom:actor-'+str(r['id']) not in deleted]
    def create_manual(self,name,aliases=None,confirmed=False,create_new=False):
        require_confirmation(confirmed);name=actor_name(name);aliases=[actor_name(value) for value in (aliases or [])]
        matches=self.identity_matches({'name':name,'aliases':aliases,'external_id':'','source_url':''},-1)
        if matches and not create_new:raise StudioError('已有同名或别名候选，请选择已有档案或明确确认新建独立演员',409)
        with self.db.connect() as con:
            internal=name
            if con.execute('SELECT 1 FROM actors WHERE name=?',(internal,)).fetchone():internal+=' · '+uuid4().hex[:8]
            identity=con.execute('INSERT INTO actors(id,name,name_zh,created_at) VALUES(?,?,?,?)',(self.db.next_actor_id(con),internal,name,now())).lastrowid
            con.execute("INSERT INTO actor_profiles(actor_id,stage_name,status) VALUES(?,?,'manual')",(identity,name))
            for alias in [name,*aliases]:con.execute('INSERT OR IGNORE INTO actor_aliases VALUES(?,?,?)',(identity,alias,match_key(alias)))
            audit(con,'actor.create.manual',identity,None,{'stage_name':name})
        return self.get(identity)
    def seed_sources(self):
        cfg=self.settings.get()
        with self.db.connect() as con:
            for adapter in ('avgood',):
                if not con.execute('SELECT 1 FROM public_actor_sources WHERE adapter=?',(adapter,)).fetchone():
                    con.execute('INSERT INTO public_actor_sources(name,base_url,adapter,created_at) VALUES(?,?,?,?)',('AVGood 公开演员与作品','https://avgood.com',adapter,now()))
    def save_source(self,values,source_id=None):
        if source_id and hasattr(self,'multi_source') and 'custom:actor-'+str(source_id) in self.multi_source.deleted_keys():raise StudioError('资料源已删除，请重新添加',404)
        base=public_url(values['base_url']).rstrip('/');p=urlsplit(base)
        if p.query or p.fragment:raise StudioError('资料源基础地址不能包含查询参数或片段')
        if values.get('adapter','generic') not in {'generic','avgood','javbus','javdb'} or values.get('kind','html') not in {'html','json'}:raise StudioError('资料源适配类型无效')
        for key in ('search_template','catalog_template'):
            template=values.get(key,'')
            if template:
                test=template
                for placeholder in ('{query}','{actor_id}','{page}'):test=test.replace(placeholder,'demo')
                if urlsplit(public_url(test)).netloc!=p.netloc:raise StudioError('模板必须属于相同资料源')
        for key in ('profile_map','catalog_map'):
            mapping=values.get(key,{})
            if not isinstance(mapping,dict) or len(mapping)>30 or any(not isinstance(k,str) or not isinstance(v,str) for k,v in mapping.items()):raise StudioError('字段映射必须是 JSON 字符串键值对象')
        payload={'name':bounded_text(values['name'],100),'base_url':base,'adapter':values.get('adapter','generic'),'kind':values.get('kind','html'),
            'search_template':bounded_text(values.get('search_template',''),4096),'catalog_template':bounded_text(values.get('catalog_template',''),4096),
            'profile_map':dumps(values.get('profile_map',{})),'catalog_map':dumps(values.get('catalog_map',{})),
            'items_path':bounded_text(values.get('items_path',''),200),'permitted':int(values.get('permitted',False)),'enabled':int(values.get('enabled',True))}
        with self.db.connect() as con:
            if source_id:
                if not con.execute('SELECT 1 FROM public_actor_sources WHERE id=?',(source_id,)).fetchone():raise StudioError('资料源不存在',404)
                con.execute('UPDATE public_actor_sources SET '+','.join(k+'=?' for k in payload)+' WHERE id=?',[*payload.values(),source_id])
            else:source_id=con.execute('INSERT INTO public_actor_sources('+','.join(payload)+',created_at) VALUES('+','.join('?' for _ in range(len(payload)+1))+')',[*payload.values(),now()]).lastrowid
            audit(con,'actor.source.save',source_id,None,{'name':payload['name'],'base_url':base,'permitted':payload['permitted']})
        return next(s for s in self.sources() if s['id']==source_id)
    def source(self,identity):
        source=next((s for s in self.sources() if s['id']==int(identity) and s['enabled']),None)
        if not source:raise StudioError('演员资料源不存在或未启用',404)
        if not source['permitted'] and not self.settings.get().auto_confirm_rules:raise StudioError('请先在演员资料源中确认允许公开职业资料与目录采集',428)
        return source
    async def download(self,url):
        try:return await self.metadata.download(public_url(url))
        except MetadataError as error:raise StudioError(str(error),error.status) from None
    def list(self,q='',sort='name',favorite=False,followed=False,include_deleted=False,page=1,size=24,deleted_only=False,group_id=None,*,year_min=None,year_max=None):
        order={'name':'display_name COLLATE NOCASE','works':'work_count DESC,a.id','rating':'ap.rating DESC,a.id','latest':'a.created_at DESC'}
        if sort not in order:raise StudioError('演员排序无效')
        where='a.deleted_at IS NOT NULL' if deleted_only else '1=1' if include_deleted else 'a.deleted_at IS NULL';args=[]
        where+=' AND NOT EXISTS(SELECT 1 FROM actor_fusions f WHERE f.member_id=a.id)'
        if q:
            where+=''' AND (fd.name LIKE ? ESCAPE '\\' OR EXISTS(SELECT 1 FROM identity_names n WHERE n.actor_id=a.id AND
                (n.name LIKE ? ESCAPE '\\' OR n.name_zh LIKE ? ESCAPE '\\' OR n.name_ja LIKE ? ESCAPE '\\' OR n.custom_name LIKE ? ESCAPE '\\'
                 OR n.stage_name LIKE ? ESCAPE '\\' OR n.alias LIKE ? ESCAPE '\\'
                 OR EXISTS(SELECT 1 FROM metadata_labels ml WHERE ml.kind='actor_name' AND ml.original IN(n.name,n.name_zh,n.name_ja,n.custom_name,n.stage_name) AND ml.zh LIKE ? ESCAPE '\\'))))'''
            args.extend([sql_like(q)]*8)
        if favorite:where+=' AND ap.favorite=1'
        if followed:where+=' AND ap.followed=1'
        credits='''SELECT code FROM actor_works WHERE actor_id=a.id
            UNION SELECT aw.code FROM actor_fusions f JOIN actor_works aw ON aw.actor_id=f.member_id WHERE f.primary_id=a.id'''
        if year_min is not None or year_max is not None:
            where+=' AND EXISTS(SELECT 1 FROM ('+credits+') aw JOIN works w ON w.code=aw.code WHERE w.release_date>=? AND w.release_date<?)'
            args.extend((str(year_min or 1900),str((year_max or 2100)+1)))
        if group_id is not None:
            group_query='SELECT 1 FROM actor_group_members gm JOIN actor_identity_map i ON i.member_id=gm.actor_id WHERE i.actor_id=a.id'
            if group_id==0:where+=' AND NOT EXISTS('+group_query+')'
            else:where+=' AND EXISTS('+group_query+' AND gm.group_id=?)';args.append(group_id)
        base=' FROM actors a LEFT JOIN actor_profiles ap ON ap.actor_id=a.id LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id WHERE '+where
        with self.db.connect() as con:
            total=con.execute('SELECT COUNT(*)'+base,args).fetchone()[0]
            rows=[dict(r) for r in con.execute('''SELECT a.*,ap.favorite,ap.followed,ap.rating,ap.status,ap.synced_at,ap.source_name,ap.source_url,ap.avatar_key,
                fd.name AS fusion_name,fd.portrait_id,
                COALESCE(fd.name,NULLIF(a.custom_name,''),NULLIF(ap.stage_name,''),NULLIF(a.name_zh,''),a.name) AS display_name,
                (SELECT COUNT(*) FROM ('''+credits+''')) AS work_count'''+base+' ORDER BY '+order[sort]+' LIMIT ? OFFSET ?',[*args,size,(page-1)*size])]
            if not rows:return {'items':[],'total':total,'page':page,'page_size':size}
            ids=json.dumps([row['id'] for row in rows])
            aliases=defaultdict(list)
            for identity,alias in con.execute('SELECT actor_id,alias FROM actor_aliases WHERE actor_id IN (SELECT value FROM json_each(?))',(ids,)):
                aliases[identity].append(alias)
            fused_ids=[row['id'] for row in rows if row['fusion_name'] is not None]
            fused_aliases=defaultdict(dict)
            if fused_ids:
                for identity,*names in con.execute('''SELECT actor_id,name,name_zh,name_ja,custom_name,stage_name,alias
                    FROM identity_names WHERE actor_id IN (SELECT value FROM json_each(?))''',(json.dumps(fused_ids),)):
                    fused_aliases[identity].update((name,None) for name in names if name)
            portraits={identity:key or '' for identity,key in con.execute(
                'SELECT actor_id,avatar_key FROM actor_profiles WHERE actor_id IN (SELECT value FROM json_each(?))',
                (json.dumps([row['portrait_id'] for row in rows if row['portrait_id'] is not None]),))}
            from .bilingual import actor_label_lookup,actor_labels
            lookup=actor_label_lookup(con,rows)
            for row in rows:
                name,portrait=row.pop('fusion_name'),row.pop('portrait_id')
                row['aliases']=aliases[row['id']]
                row['favorite']=bool(row['favorite']);row['followed']=bool(row['followed'])
                actor_labels(con,row,lookup)
                if name is not None:
                    row['display_name']=row['display_name_zh']=name
                    row['avatar_key']=portraits.get(portrait,'')
                    row['aliases']=list(fused_aliases[row['id']])
            # Read status for the visible page together, instead of opening one
            # SQLite connection for every portrait during every list refresh.
            keys=['actor-avatar:'+str(row['id']) for row in rows]
            statuses={r['key']:json.loads(r['value']) for r in con.execute('SELECT key,value FROM studio_settings WHERE key IN ('+','.join('?' for _ in keys)+')',keys)} if keys else {}
        rows=[self.decorate_avatar(row,statuses.get('actor-avatar:'+str(row['id']),{'state':'missing','message':'尚未获取头像'})) for row in rows]
        return {'items':rows,'total':total,'page':page,'page_size':size}
    def timeline(self,actor_id):
        from datetime import date

        items={};labels={}
        with self.db.connect() as con:
            actor_id=actor_identity.primary(con,actor_id)
            actor=con.execute('SELECT deleted_at FROM actors WHERE id=?',(actor_id,)).fetchone()
            if not actor or actor['deleted_at']:raise StudioError('演员不存在',404)
            for row in con.execute('''SELECT w.code,w.title,w.title_zh,w.title_ja,w.release_date,ws.studio,ws.series,
                       w.studio AS merged_studio,w.series AS merged_series
                FROM identity_works aw JOIN works w ON w.code=aw.code LEFT JOIN work_sources ws ON ws.code=w.code
                WHERE aw.actor_id=? ORDER BY w.code''',(actor_id,)):
                item=items.get(row['code'])
                if item is None:
                    raw=row['release_date'].replace('/','-')
                    try:release=date.fromisoformat(raw[:10]).isoformat() if len(raw)>=10 else ''
                    except ValueError:release=''
                    title=row['title_zh'] or row['title'] or row['code']
                    item=items[row['code']]={'code':row['code'],'title':title,'title_ja':row['title_ja'],'release_date':release,
                                            'studios':[],'series':[]}
                for field in ('studio','series'):
                    values=item['studios' if field=='studio' else 'series']
                    for original in (row['merged_'+field],row[field]):
                        if not original or original in values:continue
                        values.append(original)
                        if (field,original) not in labels:
                            label=self.db.metadata_label(con,field,original)
                            labels[field,original]=label['zh'] or original
        ordered=sorted(items.values(),key=lambda item:(not item['release_date'],item['release_date'],item['code'].casefold()))
        return {'items':ordered,'studios':[{'value':value,'label':label} for (kind,value),label in labels.items() if kind=='studio'],
                'series':[{'value':value,'label':label} for (kind,value),label in labels.items() if kind=='series']}

    def get(self,actor_id,*,raw=False):
        with self.db.connect() as con:
            if not raw:actor_id=actor_identity.primary(con,actor_id)
            row=con.execute('''SELECT a.*,ap.*,a.id AS id,COALESCE(NULLIF(a.custom_name,''),NULLIF(ap.stage_name,''),NULLIF(a.name_zh,''),a.name) AS display_name
                FROM actors a LEFT JOIN actor_profiles ap ON ap.actor_id=a.id WHERE a.id=?''',(actor_id,)).fetchone()
            if not row:raise StudioError('演员不存在',404)
            data=dict(row);data['aliases']=[r[0] for r in con.execute('SELECT alias FROM actor_aliases WHERE actor_id=?',(actor_id,))]
            data['sources']=[dict(r) for r in con.execute('''SELECT i.source_id,i.external_id,i.profile_url,i.last_checked_at,s.name AS source_name
                FROM actor_identities i JOIN public_actor_sources s ON s.id=i.source_id WHERE actor_id=?''',(actor_id,))]
            data['legacy_sources']=[dict(r) for r in con.execute('SELECT * FROM actor_sources WHERE actor_id=?',(actor_id,))]
            table='actor_works' if raw else 'identity_works'
            data['work_count']=con.execute(f'SELECT COUNT(*) FROM {table} WHERE actor_id=?',(actor_id,)).fetchone()[0]
            data['notifications']=[{**dict(r),'payload':json.loads(r['payload'])} for r in con.execute('SELECT * FROM actor_notifications WHERE actor_id=? ORDER BY created_at DESC LIMIT 30',(actor_id,))]
            basis=con.execute('SELECT value FROM studio_settings WHERE key=?',('actor-basis:'+str(actor_id),)).fetchone()
            data['basis_code']=json.loads(basis[0]) if basis else ''
            from .bilingual import actor_labels
            actor_labels(con,data)
            if not raw:self.identity_display(con,data)
        return self.decorate_avatar(data)
    def update(self,actor_id,values):
        before=self.get(actor_id);actor_id=before['id'];allowed={'custom_name','favorite','followed','rating','notes','stage_name','biography','occupation','activities','aliases'}
        if set(values)-allowed:raise StudioError('不支持的演员字段')
        if values.get('rating') is not None and not 0<=float(values['rating'])<=10:raise StudioError('演员评分应为 0～10')
        cleaned={k:bounded_text(v,20000 if k in {'notes','biography'} else 5000 if k=='activities' else 150) for k,v in values.items() if k not in {'custom_name','favorite','followed','rating','aliases'}}
        try:custom=actor_name(values['custom_name']) if values.get('custom_name','').strip() else ''
        except ValueError as error:raise StudioError(str(error)) from None
        for key in ('favorite','followed'):
            if key in values:
                if not isinstance(values[key],bool):raise StudioError('演员收藏和关注状态必须为布尔值')
                cleaned[key]=int(values[key])
        if 'rating' in values:cleaned['rating']=values['rating']
        if 'followed' in values or 'favorite' in values:
            following=values.get('followed') if 'followed' in values else values.get('favorite')
            cleaned.update(followed=int(bool(following)),favorite=int(bool(following)))
        with self.db.connect() as con:
            if 'custom_name' in values:con.execute('UPDATE actors SET custom_name=? WHERE id=?',(custom,actor_id))
            con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) VALUES(?)',(actor_id,))
            if cleaned:con.execute('UPDATE actor_profiles SET '+','.join(k+'=?' for k in cleaned)+' WHERE actor_id=?',[*cleaned.values(),actor_id])
            if 'aliases' in values:
                for alias in values['aliases']:
                    alias=actor_name(alias);con.execute('INSERT OR IGNORE INTO actor_aliases VALUES(?,?,?)',(actor_id,alias,match_key(alias)))
            audit(con,'actor.profile.edit',actor_id,{k:before.get(k) for k in values},values)
        return self.get(actor_id)
    def purge(self,actor_id,confirmed=False):
        require_confirmation(confirmed)
        with self.db.maintenance_lock:
            with self.db.connect() as con:
                con.execute('BEGIN IMMEDIATE')
                actor=con.execute('SELECT a.*,ap.avatar_key FROM actors a LEFT JOIN actor_profiles ap ON ap.actor_id=a.id WHERE a.id=?',(actor_id,)).fetchone()
                if not actor:raise StudioError('演员不存在或已彻底删除',404)
                if not actor['deleted_at']:raise StudioError('请先将演员移入回收站，再彻底删除',409)
                codes=[r[0] for r in con.execute('SELECT code FROM actor_works WHERE actor_id=?',(actor_id,))]
                high=self.db.next_actor_id(con)-1
                con.execute("INSERT INTO studio_settings VALUES('actor-id-high-watermark',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(high),))
                for table in ('actor_notifications','actor_online_works','actor_identities','metadata_actor_identities','actor_catalog_pages'):
                    con.execute('DELETE FROM '+table+' WHERE actor_id=?',(actor_id,))
                con.execute('DELETE FROM studio_settings WHERE key=?',('actor-avatar:'+str(actor_id),))
                con.execute('DELETE FROM studio_settings WHERE key=?',('actor-basis:'+str(actor_id),))
                con.execute("DELETE FROM review_previews WHERE kind IN ('actor','actor_catalog','avatar_choices') AND target=?",(str(actor_id),))
                con.execute('DELETE FROM name_cache')
                con.execute('DELETE FROM actors WHERE id=?',(actor_id,))
                for code in codes:
                    for table in ('search_documents','work_search','rag_documents'):con.execute('DELETE FROM '+table+' WHERE code=?',(code,))
                audit(con,'actor.purge',actor_id,{'name':actor['name'],'linked_work_count':len(codes)}, {'works_preserved':True})
                key=actor['avatar_key'] or ''
                shared=bool(con.execute('SELECT 1 FROM actor_profiles WHERE avatar_key=?',(key,)).fetchone() or con.execute('SELECT 1 FROM work_images WHERE cache_key=?',(key,)).fetchone())
            warning=''
            if re.fullmatch('[a-f0-9]{64}',key) and not shared:
                image=self.db.data_dir/'images'/(key+'.img')
                try:
                    if not image.resolve().is_relative_to(self.db.data_dir.resolve()):raise OSError('头像路径超出资料目录')
                    image.unlink(missing_ok=True)
                except OSError:
                    warning='演员已删除，头像缓存被占用，暂未清理'
                    logging.getLogger(__name__).warning('Actor avatar cleanup deferred for actor %s',actor_id)
            try:self.catalog.refresh_text(codes)
            except Exception:
                logging.getLogger(__name__).exception('Actor purge completed; search index refresh deferred')
                warning=warning or '演员已删除，搜索索引将在下次启动时重建'
        return {'deleted':True,'recoverable':False,'actor_id':actor_id,'removed_links':len(codes),'works_preserved':True,'warning':warning}

    def identity_matches(self,record,source_id):
        with self.db.connect() as con:
            exact=con.execute('SELECT actor_id FROM actor_identities WHERE source_id=? AND (external_id=? OR profile_url=?)',(source_id,record['external_id'],record['source_url'])).fetchall()
            ids={r[0] for r in exact};candidates=[]
            keys={match_key(name) for name in [record['name'],*record.get('aliases',[])] if name}
            for row in con.execute('SELECT a.id,a.name,a.name_zh,a.name_ja,a.custom_name,a.deleted_at,al.normalized FROM actors a LEFT JOIN actor_aliases al ON al.actor_id=a.id'):
                hit=row['id'] in ids or row['normalized'] in keys or any(match_key(row[key] or '') in keys for key in ('name','name_zh','name_ja','custom_name'))
                if hit and not any(c['id']==row['id'] for c in candidates):candidates.append({'id':row['id'],'name':row['custom_name'] or row['name_zh'] or row['name'],'deleted':bool(row['deleted_at']),'match':'source_identity' if row['id'] in ids else 'name_or_alias_needs_confirmation'})
        return candidates
    def store_preview(self,record,source_id,target=''):
        identity=uuid4().hex;record={**record,'source_id':source_id};record['candidates']=self.identity_matches(record,source_id)
        with self.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'actor',str(target),dumps(record),time.time(),time.time()+3600))
        return {'preview_id':identity,**record,'works_fetched':False}
    async def search_task(self,ctx,args):
        source=self.source(args['source_id']);query=bounded_text(args.get('query',''),100)
        if not query:raise StudioError('请输入公开艺名')
        if source['search_template']:url=source['search_template'].replace('{query}',quote(query,safe=''))
        elif source['adapter']=='javbus':url=source['base_url']+'/searchstar/'+quote(query,safe='')
        elif source['adapter']=='javdb':url=source['base_url']+'/search?'+urlencode({'q':query,'f':'actor'})
        else:raise StudioError('资料源没有真实搜索模板，请配置模板或使用公开资料 URL')
        await ctx.checkpoint();ctx.progress(0,1,'仅搜索演员基础资料，不抓取作品目录')
        raw,headers,final=await self.download(url);text=self.metadata.decode(raw,headers)
        records=parse_people(text,final,source['name'],source['kind'],source['profile_map'],source['items_path']);items=[]
        if not records and source['adapter'] in ADAPTERS:
            try:
                profiles=ADAPTERS[source['adapter']].parse_profiles(text,final,query)
                items=[{'name':p.name,'source_url':p.url,'external_id':p.url,'needs_fetch':True} for p in profiles]
            except CrawlError as error:raise StudioError(str(error)) from None
        elif not records and source['kind']=='html':
            soup=BeautifulSoup(text,'html.parser');seen=set()
            for a in soup.select('a[href]'):
                label=a.get_text(' ',strip=True);target=urljoin(final,a['href'])
                if query.casefold() in label.casefold() and label and urlsplit(target).netloc==urlsplit(source['base_url']).netloc and target not in seen:
                    seen.add(target);items.append({'name':label[:100],'source_url':target,'external_id':target,'needs_fetch':True})
                    if len(items)>=20:break
        for record in records:items.append(self.store_preview(record,source['id']))
        ctx.progress(1,1,'演员候选已生成，尚未创建档案或查询作品');return {'items':items,'source_id':source['id'],'works_fetched':False}
    async def profile_task(self,ctx,args):
        source=self.source(args['source_id']);url=public_url(args['url'])
        if urlsplit(url).netloc!=urlsplit(source['base_url']).netloc:raise StudioError('演员网址与所选资料源不一致')
        await ctx.checkpoint();ctx.progress(0,1,'读取公开职业资料，不查询作品列表')
        raw,headers,final=await self.download(url);records=parse_people(self.metadata.decode(raw,headers),final,source['name'],source['kind'],source['profile_map'],source['items_path'])
        if not records:raise StudioError('页面没有可识别的公开职业资料结构。可手动填写，不会把搜索输入伪装成抓取结果。')
        if len(records)>1:raise StudioError('该地址包含多位演员，请提供单人职业资料详情地址')
        ctx.progress(1,1,'已生成演员资料预览，等待确认');return self.store_preview(records[0],source['id'],args.get('actor_id',''))
    async def apply(self,preview_id,actor_id=None,create_new=False,confirmed=False,cache_avatar=True):
        require_confirmation(confirmed)
        with self.db.connect() as con:row=con.execute("SELECT * FROM review_previews WHERE id=? AND kind='actor'",(preview_id,)).fetchone()
        if not row:raise StudioError('演员资料预览不存在',404)
        if row['applied_at']:return {'already_applied':True}
        if row['expires_at']<time.time():raise StudioError('演员预览已过期')
        record=json.loads(row['payload']);source=self.source(record['source_id']);matches=self.identity_matches(record,source['id'])
        exact=[m['id'] for m in matches if m['match']=='source_identity']
        if exact:
            if actor_id and actor_id!=exact[0]:raise StudioError('此来源 ID 已属于另一演员，不允许静默转移',409)
            actor_id=exact[0]
        if not actor_id and matches and not create_new:raise StudioError('存在姓名或别名候选，请明确选择已有演员或确认新建独立档案',409)
        with self.db.connect() as con:
            owners=con.execute('SELECT actor_id FROM actor_identities WHERE source_id=? AND (external_id=? OR profile_url=?)',(source['id'],record['external_id'],record['source_url'])).fetchall()
            owner_ids={r[0] for r in owners}
            if owner_ids and (len(owner_ids)>1 or (actor_id and actor_id not in owner_ids)):raise StudioError('此来源身份已绑定其他演员，请重新预览后核对',409)
            if owner_ids:actor_id=next(iter(owner_ids))
            if actor_id:
                existing=con.execute('SELECT * FROM actors WHERE id=?',(actor_id,)).fetchone()
                if not existing:raise StudioError('选定演员不存在',404)
                if existing['deleted_at']:raise StudioError('请先从回收站恢复该演员，再更新资料',409)
            else:
                internal=record['name']
                if con.execute('SELECT 1 FROM actors WHERE name=?',(internal,)).fetchone():internal+=' · '+uuid4().hex[:8]
                actor_id=con.execute('INSERT INTO actors(id,name,name_zh,created_at) VALUES(?,?,?,?)',(self.db.next_actor_id(con),internal,record['name'],now())).lastrowid
            con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) VALUES(?)',(actor_id,))
            for name in [record['name'],*record.get('aliases',[])]:
                if name:con.execute('INSERT OR IGNORE INTO actor_aliases VALUES(?,?,?)',(actor_id,name,match_key(name)))
            con.execute('''UPDATE actor_profiles SET stage_name=?,biography=?,occupation=?,activities=?,avatar_url=?,status='complete',synced_at=?,source_name=?,source_url=? WHERE actor_id=?''',
                (record['name'],record['biography'],record['occupation'],record['activities'],record['avatar_url'],now(),source['name'],record['source_url'],actor_id))
            identity=con.execute('SELECT external_id FROM actor_identities WHERE source_id=? AND profile_url=?',(source['id'],record['source_url'])).fetchone()
            if identity:
                con.execute('UPDATE actor_identities SET payload=?,last_checked_at=? WHERE source_id=? AND profile_url=?',(dumps(record),now(),source['id'],record['source_url']))
            else:
                con.execute('''INSERT INTO actor_identities VALUES(?,?,?,?,?,?) ON CONFLICT(source_id,external_id) DO UPDATE SET payload=excluded.payload,profile_url=excluded.profile_url,last_checked_at=excluded.last_checked_at''',
                    (actor_id,source['id'],record['external_id'],record['source_url'],dumps(record),now()))
            con.execute('UPDATE review_previews SET applied_at=? WHERE id=?',(now(),preview_id));audit(con,'actor.profile.import',actor_id,None,{'source_id':source['id'],'source_url':record['source_url']})
        warning=''
        if cache_avatar and record['avatar_url']:
            try:
                raw,_,_=await self.download(record['avatar_url'])
                with Image.open(io.BytesIO(raw)) as image:
                    if image.width*image.height>20_000_000:raise StudioError('头像尺寸过大')
                    image.verify()
                key=hashlib.sha256(('actor:'+record['avatar_url']).encode()).hexdigest();folder=self.db.data_dir/'images';folder.mkdir(exist_ok=True);(folder/(key+'.img')).write_bytes(raw)
                with self.db.connect() as con:con.execute('UPDATE actor_profiles SET avatar_key=? WHERE actor_id=?',(key,actor_id))
            except Exception:warning='职业资料已保存，头像缓存失败；原作品和关联不受影响'
        return {'actor':self.get(actor_id),'warning':warning,'works_fetched':False}
    def catalog_url(self,actor_id,source):
        actor=self.get(actor_id);identity=next((i for i in actor['sources'] if i['source_id']==source['id']),None)
        if identity:return identity['profile_url'],identity['external_id']
        legacy=next((i for i in actor['legacy_sources'] if i['source']==source['adapter'] and urlsplit(i['profile_url']).netloc==urlsplit(source['base_url']).netloc),None)
        if legacy:return legacy['profile_url'],urlsplit(legacy['profile_url']).path.rstrip('/').split('/')[-1]
        raise StudioError('该演员尚未绑定此来源的稳定主页，请先确认演员身份')
    async def catalog_task(self,ctx,args):
        with self.db.connect() as con:members=actor_identity.members(con,int(args['actor_id']))
        if len(members)==1:return await self._catalog_member(ctx,args)
        results=[];errors=[]
        for actor_id in members:
            await ctx.checkpoint()
            try:results.append(await self._catalog_member(ctx,{**args,'actor_id':actor_id}))
            except StudioError as error:errors.append(str(error))
        if not results:raise StudioError('关联目录读取失败：'+'；'.join(errors),502)
        records={code_key(row['code']):row for result in results for row in result.get('items',[])}
        return {**results[0],'actor_id':members[0],'items':list(records.values()),'errors':errors,
                'count':len(records),'new_count':sum(result.get('new_count',0) for result in results),
                'has_next':any(result.get('has_next') for result in results),
                'total_pages':max(result['total_pages'] for result in results)}

    async def _catalog_member(self,ctx,args):
        actor_id=int(args['actor_id']);source=self.source(args['source_id']);page=int(args.get('page',1))
        if not 1<=page<=10000:raise StudioError('目录页码无效')
        if source['adapter']=='avgood':
            from .metasources.base import SourceError
            from .actor_work_tools import ActorWorkTools
            multi=self.multi_source;actor=self.get(actor_id,raw=True);names=ActorWorkTools.names(actor)
            adapter=multi.adapter('avgood',{**multi.configuration()['sources']['avgood'],'_actor_names':names},multi.http(multi.configuration()))
            with self.db.connect() as con:identity=con.execute("SELECT external_id FROM metadata_actor_identities WHERE actor_id=? AND source='avgood'",(actor_id,)).fetchone()
            try:
                if identity:external=identity[0]
                else:
                    candidates=await asyncio.to_thread(adapter.actor_search,names[0]);credits=candidates.get('actors',[])
                    if len(credits)!=1:raise StudioError('来源返回多位相近演员，请先通过添加演员确认身份')
                    external=credits[0].external_id
                await ctx.checkpoint();ctx.progress(0,1,'正在按需读取一页 AVGood 演员作品目录')
                result=await asyncio.to_thread(adapter.actor_catalog,external,names,page)
            except SourceError as error:raise StudioError(str(error),502) from None
            stamp=now();clean=[{'code':r['dvd_id'],'title':r['title'],'cover_url':r['cover_url'],'source_url':r['detail_url'],'source_name':source['name'],'detail_url':r['detail_url']} for r in result['items']]
            payload={'actor_id':actor_id,'source_id':source['id'],'page':page,'total_pages':page+int(result['has_more']),'has_next':result['has_more'],'count':len(clean),'works_fetched':True,'details_fetched':False,'cached':False}
            with self.db.connect() as con:
                for record in clean:con.execute('INSERT INTO actor_online_works VALUES(?,?,?,?,?,?) ON CONFLICT(actor_id,source_id,code) DO UPDATE SET payload=excluded.payload,last_seen_at=excluded.last_seen_at',(actor_id,source['id'],record['code'],dumps(record),stamp,stamp))
                con.execute('INSERT INTO actor_catalog_pages VALUES(?,?,?,?,?,?) ON CONFLICT(actor_id,source_id,page) DO UPDATE SET payload=excluded.payload,fetched_at=excluded.fetched_at,expires_at=excluded.expires_at',(actor_id,source['id'],page,dumps(payload),time.time(),time.time()+21600))
            ctx.progress(1,1,'指定页作品目录已缓存，未自动导入');return payload
        profile,external=self.catalog_url(actor_id,source)
        with self.db.connect() as con:cached=con.execute('SELECT payload,expires_at FROM actor_catalog_pages WHERE actor_id=? AND source_id=? AND page=?',(actor_id,source['id'],page)).fetchone()
        if cached and cached['expires_at']>time.time() and not args.get('force'):return {**json.loads(cached['payload']),'cached':True}
        if source['catalog_template']:url=source['catalog_template'].replace('{actor_id}',quote(external,safe='')).replace('{page}',str(page)).replace('{query}',quote(self.get(actor_id,raw=True)['display_name'],safe=''))
        elif source['adapter']=='javbus':url=re.sub(r'/\d+$','/'+str(page),ADAPTERS['javbus'].first_page(profile))
        elif source['adapter']=='javdb':
            p=urlsplit(profile);query=parse_qs(p.query);query['page']=[str(page)];url=urlunsplit((p.scheme,p.netloc,p.path,urlencode(query,doseq=True),''))
        else:raise StudioError('此资料源没有实际作品目录模板，请先配置，不能推测 URL')
        await ctx.checkpoint();ctx.progress(0,1,'按需读取一页在线目录，不抓详情、不导入本地作品')
        raw,headers,final=await self.download(url);text=self.metadata.decode(raw,headers);next_url=None;total_pages=page;records=[]
        if source['adapter'] in ADAPTERS:
            try:listing=ADAPTERS[source['adapter']].parse_listing(text,final,page)
            except CrawlError as error:raise StudioError(str(error)) from None
            records=[{**asdict(work),'source_url':work.detail_url,'source_name':source['name']} for work in listing.works];next_url=listing.next_url;total_pages=listing.total_pages
        else:
            if source['kind']=='json':
                objects=json_items(text,source['items_path'])
                for obj in objects:
                    if not isinstance(obj,dict):continue
                    parsed=parse_metadata(dumps(obj),final,source['name'],'json',source['catalog_map'],'')
                    for record in parsed:
                        detail=get_path(obj,source['catalog_map'].get('source_url','url')) or final
                        record['source_url']=urljoin(final,str(detail));record['detail_url']=record['source_url'];records.append(record)
                obj=json.loads(text);has_next=bool(obj.get('has_next') or obj.get('next')) if isinstance(obj,dict) else len(records)>=50
                next_url='configured-next-page' if has_next else None
            else:
                records=parse_metadata(text,final,source['name'],'html',source['catalog_map'],source['items_path'])
                next_link=BeautifulSoup(text,'html.parser').select_one('a[rel="next"][href]');next_url=urljoin(final,next_link['href']) if next_link else None
        clean=[]
        for record in records[:100]:
            try:code=normalize_code(record.get('code',''));detail=public_url(record.get('detail_url') or record.get('source_url') or final)
            except (ValueError,MetadataError):continue
            if urlsplit(detail).netloc!=urlsplit(source['base_url']).netloc:continue
            clean.append({**record,'code':code,'detail_url':detail,'source_url':detail,'source_name':source['name']})
        if records and not clean:raise StudioError('目录中没有通过编号与来源校验的作品')
        with self.db.connect() as con:
            known={code_key(r[0]):r[0] for r in con.execute('SELECT code FROM works')}
            previous={r[0] for r in con.execute('SELECT code FROM actor_online_works WHERE actor_id=? AND source_id=?',(actor_id,source['id']))}
            for record in clean:
                record['local_code']=known.get(code_key(record['code']));record['new_to_catalog']=record['code'] not in previous
                con.execute('INSERT INTO actor_online_works VALUES(?,?,?,?,?,?) ON CONFLICT(actor_id,source_id,code) DO UPDATE SET payload=excluded.payload,last_seen_at=excluded.last_seen_at',
                            (actor_id,source['id'],record['code'],dumps(record),now(),now()))
            result={'actor_id':actor_id,'source_id':source['id'],'items':clean,'page':page,'has_next':bool(next_url),'total_pages':total_pages,'cached':False,
                    'imported':0,'new_count':sum(r['new_to_catalog'] and not r['local_code'] for r in clean),'fetched_at':now()}
            con.execute('INSERT INTO actor_catalog_pages VALUES(?,?,?,?,?,?) ON CONFLICT(actor_id,source_id,page) DO UPDATE SET payload=excluded.payload,fetched_at=excluded.fetched_at,expires_at=excluded.expires_at',
                        (actor_id,source['id'],page,dumps(result),time.time(),time.time()+21600))
        ctx.progress(1,1,'在线目录已缓存，仅提示，不自动导入');return result
    def online(self,actor_id,source_id=None,page=1,size=24):
        actor_id=self.get(actor_id)['id'];where='actor_id IN(SELECT member_id FROM actor_identity_map WHERE actor_id=?)';args=[actor_id]
        if source_id:where+=' AND source_id=?';args.append(source_id)
        with self.db.connect() as con:
            total=con.execute('SELECT COUNT(*) FROM (SELECT DISTINCT code,source_id FROM actor_online_works WHERE '+where+')',args).fetchone()[0]
            rows=con.execute('''SELECT payload,source_id FROM (SELECT *,ROW_NUMBER() OVER(
                PARTITION BY code,source_id ORDER BY last_seen_at DESC,actor_id) AS pick FROM actor_online_works WHERE '''
                +where+') WHERE pick=1 ORDER BY last_seen_at DESC,code LIMIT ? OFFSET ?',[*args,size,(page-1)*size]).fetchall()
            known={code_key(r[0]):r[0] for r in con.execute('SELECT code FROM works')}
        return {'items':[{**json.loads(r[0]),'source_id':r[1],'local_code':known.get(code_key(json.loads(r[0])['code']))} for r in rows],'total':total,'page':page,'page_size':size}
    def import_online(self,actor_id,source_id,codes,confirmed=False):
        require_confirmation(confirmed);actor_id=self.get(actor_id)['id'];source=self.source(source_id);codes=list(dict.fromkeys(codes))
        if not codes or len(codes)>50:raise StudioError('请选择 1～50 部已预览的目录记录')
        with self.db.connect() as con:
            records=[]
            for code in codes:
                rows=con.execute('''SELECT payload,actor_id FROM actor_online_works WHERE
                    actor_id IN(SELECT member_id FROM actor_identity_map WHERE actor_id=?) AND source_id=? AND code=? ORDER BY actor_id''',
                    (actor_id,source_id,code)).fetchall()
                if not rows:raise StudioError('目录记录不存在，请先获取并预览')
                records.append((json.loads(rows[0][0]),[row[1] for row in rows]))
            known={code_key(r[0]):r[0] for r in con.execute('SELECT code FROM works')}
        added=0;linked=0
        for record, owners in records:
            existing=known.get(code_key(record['code']))
            if existing:
                with self.db.connect() as con:con.executemany('INSERT OR IGNORE INTO actor_works VALUES(?,?)',[(owner,existing) for owner in owners])
                linked+=1;continue
            self.db.upsert(owners[0],Work(record['code'],record['title'],record.get('cover_url',''),record['source_url'],source['adapter'] if source['adapter'] in ADAPTERS else 'public',record.get('release_date','')),None)
            with self.db.connect() as con:
                con.executemany('INSERT OR IGNORE INTO actor_works VALUES(?,?)',[(owner,record['code']) for owner in owners[1:]])
                con.execute("UPDATE works SET metadata_source_name=?,metadata_source_url=?,metadata_updated_at=?,metadata_status='catalog' WHERE code=?",(source['name'],record['source_url'],now(),record['code']))
            added+=1;known[code_key(record['code'])]=record['code']
        with self.db.connect() as con:audit(con,'actor.catalog.import',actor_id,None,{'source_id':source_id,'codes':codes,'added':added,'linked':linked})
        self.catalog.refresh_text();return {'added':added,'linked':linked,'actor_id':actor_id}
    async def followed_task(self,ctx,args):
        first=self.list(followed=True,size=100);actors=first['items'];notices=[]
        for page in range(2,(first['total']+99)//100+1):actors.extend(self.list(followed=True,size=100,page=page)['items'])
        for index,actor in enumerate(actors):
            await ctx.checkpoint();detail=self.get(actor['id'])
            identities=list(detail['sources'])
            for legacy in detail['legacy_sources']:
                source=next((s for s in self.sources() if s['adapter']==legacy['source'] and urlsplit(s['base_url']).netloc==urlsplit(legacy['profile_url']).netloc),None)
                if source and not any(i['source_id']==source['id'] for i in identities):identities.append({'source_id':source['id'],'profile_url':legacy['profile_url'],'legacy':True})
            if not identities:ctx.data['errors'].append(actor['display_name']+'：尚未绑定可用公开资料来源，未发起网络查询')
            for identity in identities:
                try:
                    result=await self.catalog_task(ctx,{'actor_id':actor['id'],'source_id':identity['source_id'],'page':1,'force':True})
                    if result['new_count']:
                        notice={'kind':'new_catalog_entries','count':result['new_count'],'codes':[r['code'] for r in result['items'] if r['new_to_catalog'] and not r['local_code']]}
                        notices.append({'actor_id':actor['id'],**notice})
                        with self.db.connect() as con:con.execute('INSERT INTO actor_notifications VALUES(?,?,?,?,?,NULL)',(uuid4().hex,actor['id'],notice['kind'],dumps(notice),now()))
                    if args.get('profiles',True) and not identity.get('legacy'):
                        preview=await self.profile_task(ctx,{'actor_id':actor['id'],'source_id':identity['source_id'],'url':identity['profile_url']})
                        with self.db.connect() as con:stored=con.execute('SELECT payload FROM actor_identities WHERE actor_id=? AND source_id=?',(actor['id'],identity['source_id'])).fetchone()
                        old=json.loads(stored[0]) if stored else {};fields=('name','aliases','biography','occupation','activities','avatar_url')
                        if any(old.get(k)!=preview.get(k) for k in fields):
                            notice={'kind':'profile_changed','preview_id':preview['preview_id']};notices.append({'actor_id':actor['id'],**notice})
                            with self.db.connect() as con:con.execute('INSERT INTO actor_notifications VALUES(?,?,?,?,?,NULL)',(uuid4().hex,actor['id'],notice['kind'],dumps(notice),now()))
                except StudioError as error:ctx.data['errors'].append(actor['display_name']+'：'+str(error))
            ctx.progress(index+1,len(actors),'已检查关注演员，仅生成通知，不导入或改写资料')
        return {'notifications':notices,'checked':len(actors),'imported':0}
