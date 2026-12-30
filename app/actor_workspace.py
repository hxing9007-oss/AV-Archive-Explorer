"""演员工作区：只读目录扫描、明确选择后导入及关注迁移。"""
import asyncio,json,time,re,unicodedata
from collections import Counter
from dataclasses import asdict
from . import actor_identity
from uuid import uuid4
from urllib.parse import quote
from .database import now
from .language import match_key,local_genre
from .studio_common import StudioError,audit,dumps,require_confirmation
from .work_route import WorkRoute
from .metasources.base import ActorCredit,SourceRecord,SourceError
from .metasources.identity import query_code
from .metasources.budget import UsefulSites
from .code_aliases import canonical
from .catalog_tags import CatalogTags,labels,row_labels


def restore_record(data):
    values={**data,'actors':[ActorCredit(**a) for a in data.get('actors',[])]}
    return SourceRecord(**{k:v for k,v in values.items() if k in SourceRecord.__dataclass_fields__})

def normalized_entries(entries):
    result={}
    for item in entries:
        code=query_code(item['code']);entry=result.get(code)
        if entry is None:entry={**item,'code':code,'sources':[],'origins':[],'genres':[]};result[code]=entry
        elif canonical(item['code'])==unicodedata.normalize('NFKC',item['code']).strip().upper():
            for field in ('title','release_date','cover_url'):
                if item.get(field):entry[field]=item[field]
        for field in ('title','release_date','cover_url'):
            if not entry.get(field) and item.get(field):entry[field]=item[field]
        entry['already_in_library']=bool(entry.get('already_in_library') or item.get('already_in_library'))
        if entry.get('title')==item['code']:entry['title']=code
        for field in ('sources','genres','origins','details','origin_members'):
            for value in row_labels(item) if field=='genres' else item.get(field,[]):
                target=entry.setdefault(field,[])
                if value not in target:target.append(value)
    return list(result.values())


class ActorWorkspace:
    def __init__(self,db,actors,tools,multi,backups):
        self.db=db;self.actors=actors;self.tools=tools;self.multi=multi;self.backups=backups
        self.catalog_tags=CatalogTags(db,multi)
        with db.connect() as con:
            marker=con.execute("SELECT 1 FROM studio_settings WHERE key='actor-workspace-v1'").fetchone()
        if not marker:
            backups.snapshot('before-actor-workspace-v1')
            with db.connect() as con:
                con.execute('BEGIN IMMEDIATE')
                con.execute('UPDATE actor_profiles SET followed=MAX(favorite,followed),favorite=MAX(favorite,followed)')
                con.execute("INSERT OR REPLACE INTO studio_settings VALUES('actor-workspace-v1','true')")
                audit(con,'actor.following.merge','all',after={'favorite_and_followed_unified':True})

    def preview(self,identity,actor_id,page=1,size=50,q='',prefix='',tags=None,untagged=False,prefixes=None,include_all=False):
        self.tools.actor(actor_id)
        with self.db.connect() as con:row=con.execute("SELECT * FROM review_previews WHERE id=? AND kind='actor_catalog' AND target=?",(identity,str(actor_id))).fetchone()
        if not row or row['expires_at']<time.time():raise StudioError('作品扫描结果已过期，请重新扫描',410)
        data=json.loads(row['payload'])
        if data.get('catalog_version')!=2 or data.get('source_signature')!=self.source_signature() or data.get('identity_signature')!=self.identity_signature(actor_id):
            raise StudioError('作品扫描结果已过期：演员身份或资料源已更新，请重新扫描。',410)
        data=self.merge_lookup_records(identity,self.tools.actor(actor_id),data)
        data=self.repair_tags(identity,data)
        entries=normalized_entries(data['items']);codes={query_code(r[0]) for r in self.db_actor_links(actor_id)}
        # Include linked records even if a remote catalog omits an old release.
        # They stay disabled for import and provide an explicit explanation when
        # an exact-code search finds something already collected.
        with self.db.connect() as con:
            linked=[dict(r) for r in con.execute('''SELECT w.code,w.title,w.title_zh,w.title_ja,w.release_date FROM works w
                JOIN identity_works aw ON aw.code=w.code WHERE aw.actor_id=? ORDER BY w.release_date DESC,w.code''',(actor_id,))]
            present={entry['code']:entry for entry in entries}
            for work in linked:
                code=query_code(work['code']);entry=present.get(code)
                if entry is None:
                    entry={'code':code,'title':work['title'],'release_date':work['release_date'],'sources':['本地资料库'],'genres':[r[0] for r in con.execute('SELECT DISTINCT name FROM work_terms WHERE code=?',(work['code'],))],'origins':[],'already_in_library':True};entries.append(entry);present[code]=entry
                entry['title_zh']=work['title_zh'];entry['title_ja']=work['title_ja'];entry['detail_url']='/works/'+quote(work['code'],safe='')
        selected_tags=set(tags or [])
        if len(selected_tags)>100:raise StudioError('最多选择 100 个标签')
        from .code_aliases import canonical,aliases,canonical_prefix,standard_prefixes,configuration
        chosen=prefixes or ([prefix] if prefix else [])
        if len(chosen)>100:raise StudioError('最多选择 100 个番号前缀')
        chosen=[unicodedata.normalize('NFKC',p).strip().upper().replace('_','-') for p in chosen]
        if any(not re.fullmatch(r'[A-Z0-9]+(?:-[A-Z0-9]+)*-?',p) for p in chosen):raise StudioError('番号前缀无效')
        chosen=list(dict.fromkeys(canonical_prefix(p.rstrip('-'))+('-' if p.endswith('-') else '') for p in chosen))
        def key(value):
            text=canonical(value)
            if re.fullmatch(r'[A-Z0-9 _-]*[A-Z][-_\s]*\d{1,10}',text):
                try:text=query_code(text)
                except ValueError:pass
            elif re.fullmatch(r'[A-Z0-9]+-?',text):text=canonical_prefix(text.rstrip('-'))
            return re.sub(r'[-_\s]','',text.casefold())
        queries=[key(v) for v in re.split(r'[,，、\n]+',q) if v.strip()]
        visible=[];counts=Counter();prefixes=Counter();unknown=0
        status_prefixes={status:Counter() for status in ('missing','added','all')}
        for entry in entries:
            genres=list(dict.fromkeys(v.strip() for v in entry.get('genres',[]) if isinstance(v,str) and v.strip()))
            if not genres:
                for origin in entry.get('origins',[]):
                    for field in ('genres','tags','categories'):
                        values=origin.get('row',{}).get(field,[]) or []
                        for value in values if isinstance(values,list) else []:
                            if isinstance(value,str) and value.strip() and value.strip() not in genres:genres.append(value.strip())
            counts.update(genres);unknown+=not bool(genres)
            if entry['code'] not in codes:prefixes[entry['code'].split('-')[0]+'-']+=1
            group='added' if entry['code'] in codes else 'missing';series=entry['code'].split('-')[0]+'-'
            status_prefixes[group][series]+=1;status_prefixes['all'][series]+=1
            if chosen and not any(entry['code'].upper().startswith(p) for p in chosen):continue
            if queries and not any(v in key(entry['code']) or v in key(entry.get('title','')) or v in key(entry.get('title_zh','')) for v in queries):continue
            if selected_tags and not selected_tags.issubset(genres):continue
            if untagged and genres:continue
            visible.append({k:v for k,v in entry.items() if k not in {'origins','details','genre_evidence'}}|{'genres':genres,'already_added':entry['code'] in codes})
        with self.db.connect() as con:labels={r[0]:r[1] for r in con.execute('SELECT original,zh FROM term_labels')}
        from .language import GLOSSARY
        facets=[{'name':name,'label':labels.get(name) or GLOSSARY.get(name) or local_genre(name)[0],'count':count} for name,count in sorted(counts.items(),key=lambda pair:(-pair[1],pair[0]))]
        return {'id':identity,'actor_id':actor_id,'total':len(visible),'unfiltered_total':len(entries),'page':page,'page_size':size,'items':visible[(page-1)*size:page*size],
                'codes':[r['code'] for r in visible if not r['already_added']],'tags':facets,'prefixes':[{'name':name,'count':count} for name,count in sorted(prefixes.items())],'untagged_count':unknown,
                'prefixes_by_status':{status:[{'name':name,'count':count} for name,count in sorted(values.items())] for status,values in status_prefixes.items()},
                'filters':{'q':q,'prefix':prefix,'prefixes':chosen,'tags':list(selected_tags),'untagged':untagged},'reports':data['reports'],'created_at':data['created_at'],
                **({'all_items':visible,'normalization_aliases':aliases(),'normalization_prefixes':sorted(standard_prefixes()),'normalization_common_prefixes':configuration().get('standard_prefixes',[]),'normalization_protected_prefixes':configuration().get('protected_prefixes',[]),'expires_at':row['expires_at']} if include_all else {}),
                'tag_enrichment':data.get('tag_enrichment',{}),'missing_count':sum(entry['code'] not in codes for entry in entries),'already_added_count':sum(entry['code'] in codes for entry in entries),
                **{k:data[k] for k in ('useful_site_count','source_limit','source_limit_reached') if k in data}}

    def repair_tags(self,identity,data):
        previous=data.get('tag_enrichment',{})
        if previous.get('revision')==1 and previous.get('private_stamp')==self.catalog_tags.stamp() and time.time()-previous.get('checked_at',0)<3600:return data
        entries=normalized_entries(data['items']);summary=self.catalog_tags.enrich(entries,previous)
        updated={**data,'items':entries,'tag_enrichment':summary}
        with self.db.connect() as con:
            current=con.execute('SELECT payload FROM review_previews WHERE id=?',(identity,)).fetchone()
            if current and json.loads(current[0])==data:
                con.execute('UPDATE review_previews SET payload=? WHERE id=? AND payload=?',(dumps(updated),identity,current[0]))
                return updated
            return json.loads(current[0]) if current else updated

    def assert_actor(self,actor_id):
        with self.db.connect() as con:row=con.execute('SELECT deleted_at FROM actors WHERE id=?',(actor_id,)).fetchone()
        if not row or row[0]:raise StudioError('演员不存在或已移至回收站',409)

    async def fill_catalog_tags(self,ctx,args):
        from .task_hub import TaskCancelled
        from .task_errors import failure
        actor=await asyncio.to_thread(self.tools.actor,args['actor_id']);identity=args['preview_id']
        await asyncio.to_thread(self.preview,identity,actor['id'])
        with self.db.connect() as con:data=json.loads(con.execute('SELECT payload FROM review_previews WHERE id=?',(identity,)).fetchone()[0])
        entries=normalized_entries(data['items']);pending=[e for e in entries if not row_labels(e)];items=[];blocked=set();attempted=set()
        def save():
            data['items']=entries
            data['tag_enrichment']={**data.get('tag_enrichment',{}),'revision':1,'private_stamp':self.catalog_tags.stamp(),'checked_at':time.time(),'total':len(entries),'tagged':sum(bool(e['genres']) for e in entries),'missing':sum(not e['genres'] for e in entries)}
            data['tag_enrichment']['errors']=[e['code']+'：'+e['genre_error'] for e in entries if e.get('genre_error') and not e.get('genres')][-5:]
            data['tag_enrichment']['local_only']=not any(source!='r18local' for source in attempted)
            with self.db.connect() as con:con.execute("UPDATE review_previews SET payload=? WHERE id=? AND kind='actor_catalog' AND target=?",(dumps(data),identity,str(actor['id'])))
        try:
            for index,entry in enumerate(pending):
                await ctx.checkpoint();self.assert_actor(actor['id']);code=entry['code'];errors=[]
                ctx.progress(index,len(pending),'补齐分类：'+code)
                trace=[]
                async for record in WorkRoute(self.multi,code).records_for(ctx,{'genres','tags'},report=trace):
                    if not self.matched(record,actor):continue
                    values=labels([*record.genres,*record.tags])
                    if values:
                        details=entry.setdefault('details',[])
                        details[:]=[r for r in details if r.get('source')!=record.source];details.append(record.public())
                        entry.update(genres=values,genre_source=record.source,genre_status='ready',genre_identity_pending=False)
                        break
                for source in trace:
                    if source['state']=='searching':attempted.add(source['source'])
                    if source.get('error'):errors.append(source['error'])
                    if source['state'] in {'restricted','rate_limited','cooldown'}:blocked.add(source['source'])
                limited=any(o['source'] in blocked for o in entry.get('origins',[]))
                state='completed' if entry.get('genres') else 'failed' if errors else 'cooldown' if limited else 'not_provided'
                if state in {'failed','cooldown'}:
                    entry['genre_status']=state;entry['genre_error']=errors[-1] if errors else '来源访问受限或冷却中，本批次未重复请求'
                item={'code':code,'state':state,'errors':errors}
                items.append(item)
                if (index+1)%5==0:await asyncio.to_thread(save)
                ctx.progress(index+1,len(pending),code+'：'+('分类已补齐' if entry.get('genres') else '未取得分类，保留待补齐'),result={'preview_id':identity,'items':list(items)})
        finally:await asyncio.to_thread(save)
        missing=sum(not e['genres'] for e in entries)
        return {'preview_id':identity,'actor_id':actor['id'],'items':items,'state':'partial' if missing else 'completed','filled':sum(r['state']=='completed' for r in items),'remaining':missing,
                'message':f'本次补齐 {sum(r["state"]=="completed" for r in items)} 部分类，仍有 {missing} 部待补齐；未自动导入作品。'}

    def source_signature(self):return self.multi.config_hash(self.multi.work_catalog_configuration())

    def merge_lookup_records(self,identity,actor,data):
        records=self.tools.cached_records(actor)
        if not records:return data
        with self.db.maintenance_lock,self.db.connect() as con:
            row=con.execute("SELECT payload FROM review_previews WHERE id=? AND kind='actor_catalog' AND target=?",(identity,str(actor['id']))).fetchone()
            if not row:return data
            data=json.loads(row[0]);entries={e['code']:e for e in normalized_entries(data['items'])};changed=False
            for record in records:
                code=query_code(record.code)
                entry=entries.get(code)
                if entry is None:
                    entry={'code':code,'title':record.title,'release_date':record.release_date,'cover_url':record.cover_url,'sources':[],'origins':[],'genres':[]};entries[code]=entry;changed=True
                details=entry.setdefault('details',[])
                if not any(r.get('source')==record.source and r.get('source_url')==record.source_url and r.get('fetched_at')==record.fetched_at for r in details):
                    details[:]=[r for r in details if r.get('source')!=record.source];details.append(record.public());changed=True
                for field,values in (('sources',[record.source]),('genres',labels([*record.genres,*record.tags]))):
                    for value in values:
                        if value not in entry.setdefault(field,[]):entry[field].append(value);changed=True
                if not entry.get('title') or entry['title']==code:entry['title']=record.title;changed=True
                for field in ('release_date','cover_url'):
                    if not entry.get(field) and getattr(record,field):entry[field]=getattr(record,field);changed=True
            if changed:
                data['items']=list(entries.values())
                con.execute('UPDATE review_previews SET payload=? WHERE id=?',(dumps(data),identity))
        return data

    async def lookup_missing(self,ctx,args):
        actor=await asyncio.to_thread(self.tools.actor,args['actor_id']);identity=args['preview_id']
        await asyncio.to_thread(self.preview,identity,actor['id'])
        codes=list(dict.fromkeys(query_code(c) for c in args['codes']));items=[]
        for index,code in enumerate(codes):
            await ctx.checkpoint();ctx.progress(index,len(codes),'正在补查目录缺失番号：'+code)
            try:
                with self.db.connect() as con:data=json.loads(con.execute('SELECT payload FROM review_previews WHERE id=?',(identity,)).fetchone()[0])
                if any(query_code(e['code'])==code for e in data['items']):
                    items.append({'code':code,'state':'already_present'});continue
                from .task_errors import ItemContext
                result=await self.multi.lookup_task(ItemContext(ctx),{'code':code,'mode':'code','allow_local':True})
                await asyncio.to_thread(self.merge_lookup_records,identity,actor,data)
                with self.db.connect() as con:updated=json.loads(con.execute('SELECT payload FROM review_previews WHERE id=?',(identity,)).fetchone()[0])
                matched=any(query_code(e['code'])==code for e in updated['items'])
                items.append({'code':code,'state':'completed' if matched else 'failed','message':'已核对演员，加入待选目录' if matched else '查到作品，但参演者与当前演员无法可靠对应，未加入目录' if result.get('found') else result.get('message') or '来源暂未返回可用资料'})
            except (SourceError,StudioError,ValueError) as error:items.append({'code':code,'state':'failed','message':str(error)})
            finally:ctx.progress(index+1,len(codes),'已补查 '+str(index+1)+' / '+str(len(codes)))
        failed=sum(i['state']=='failed' for i in items)
        return {'preview_id':identity,'actor_id':actor['id'],'items':items,'state':'partial' if failed else 'completed','message':f'已补查 {len(items)} 部，核对成功 {len(items)-failed} 部；尚未导入作品。'}

    def db_actor_links(self,actor_id):
        with self.db.connect() as con:
            return con.execute('SELECT code FROM identity_works WHERE actor_id=?',(actor_identity.primary(con,actor_id),)).fetchall()

    def identity_signature(self,actor_id):
        with self.db.connect() as con:
            group=actor_identity.members(con,actor_id)
            if len(group)==1:return None
            names=[list(row) for row in con.execute("""SELECT a.id,a.name,a.name_zh,a.name_ja,a.custom_name,COALESCE(p.stage_name,''),COALESCE(al.alias,'')
                FROM actor_identity_map m JOIN actors a ON a.id=m.member_id
                LEFT JOIN actor_profiles p ON p.actor_id=a.id
                LEFT JOIN actor_aliases al ON al.actor_id=a.id WHERE m.actor_id=? ORDER BY 1,7""",(group[0],))]
            sources=[list(row) for row in con.execute("""SELECT i.actor_id,i.source,i.external_id FROM metadata_actor_identities i
                JOIN actor_identity_map m ON m.member_id=i.actor_id WHERE m.actor_id=?
                UNION SELECT i.actor_id,s.adapter,i.external_id FROM actor_identities i
                JOIN public_actor_sources s ON s.id=i.source_id JOIN actor_identity_map m ON m.member_id=i.actor_id
                WHERE m.actor_id=? ORDER BY 1,2,3""",(group[0],group[0]))]
            return {'names':names,'sources':sources}

    async def scan(self,ctx,args):
        from .request_manager import CACHE_MAX_AGE
        token=CACHE_MAX_AGE.set(900)
        try:
            with self.db.connect() as con:group=actor_identity.members(con,args['actor_id'])
            if len(group)==1:return await self.scan_catalog(ctx,args)
            return await self.scan_identity(ctx,{**args,'actor_id':group[0]},group)
        finally:CACHE_MAX_AGE.reset(token)

    async def scan_identity(self,ctx,args,group):
        actor_id=group[0]
        signature=self.identity_signature(actor_id);source_signature=self.source_signature()
        entries=[];reports=[]
        if not args.get('force') and args.get('mode')!='deep':
            with self.db.connect() as con:
                recent=con.execute("""SELECT id,payload FROM review_previews WHERE kind='actor_catalog' AND target=?
                    AND created_at>? AND expires_at>? ORDER BY created_at DESC LIMIT 1""",
                    (str(actor_id),time.time()-900,time.time()+30)).fetchone()
            if recent:
                payload=json.loads(recent['payload'])
                if payload.get('identity_signature')==signature and payload.get('source_signature')==source_signature:
                    return self.identity_scan_result(actor_id,recent['id'],payload,cached=True)
        successful=0
        for member in group:
            await ctx.checkpoint()
            raw=await asyncio.to_thread(self.actors.get,member,raw=True)
            ctx.progress(message='正在扫描艺名：'+raw['display_name'])
            try:
                found=await self.scan_catalog(ctx,{**args,'_member':raw})
            except (StudioError,SourceError) as error:
                reports.append({'actor':raw['display_name'],'state':'failed','message':str(error),'count':0})
                continue
            successful+=1
            for entry in found['items']:
                entries.append({**entry,'origin_members':[member]})
            reports.extend({**row,'actor':raw['display_name']} for row in found['reports'])
        if not successful:
            raise StudioError('关联艺名的目录均未能读取：'+'；'.join(row['actor']+' '+row['message'] for row in reports),502)
        items=normalized_entries(entries)
        tag_summary=await asyncio.to_thread(self.catalog_tags.enrich,items)
        payload={'catalog_version':2,'identity_signature':self.identity_signature(actor_id),'source_signature':source_signature,
                 'actor_id':actor_id,'items':items,'reports':reports,'tag_enrichment':tag_summary,'created_at':now()}
        identity=uuid4().hex
        with self.db.connect() as con:
            con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',
                        (identity,'actor_catalog',str(actor_id),dumps(payload),time.time(),time.time()+7200))
        return self.identity_scan_result(actor_id,identity,payload)

    def identity_scan_result(self,actor_id,identity,payload,*,cached=False):
        local={query_code(row[0]) for row in self.db_actor_links(actor_id)}
        total=len(payload['items']);missing=sum(item['code'] not in local for item in payload['items'])
        return {'preview_id':identity,'actor_id':actor_id,'missing_count':missing,'total_count':total,
                'already_added_count':total-missing,'reports':payload['reports'],'works_imported':0,
                'cached':cached,'tag_enrichment':payload.get('tag_enrichment',{})}

    async def scan_catalog(self,ctx,args):
        from .metasources.r18local import R18Local
        member=args.get('_member')
        actor=member or self.tools.actor(args['actor_id']);config=self.multi.work_catalog_configuration();items={};reports=[];sites=UsefulSites()
        local={query_code(r[0]) for r in self.db_actor_links(actor['id'])};names=self.tools.names(actor);maximum=10000
        if not member and not args.get('force') and args.get('mode')!='deep':
            with self.db.connect() as con:cached=con.execute("SELECT id,payload FROM review_previews WHERE kind='actor_catalog' AND target=? AND created_at>? AND expires_at>? ORDER BY created_at DESC LIMIT 5",(str(actor['id']),time.time()-900,time.time()+30)).fetchall()
            for row in cached:
                previous=json.loads(row['payload'])
                if previous.get('catalog_version')==2 and previous.get('identity_signature') is None and previous.get('source_signature')==self.multi.config_hash(config):
                    previous=await asyncio.to_thread(self.merge_lookup_records,row['id'],actor,previous)
                    previous=await asyncio.to_thread(self.repair_tags,row['id'],previous)
                    count=len(previous['items']);missing=sum(e['code'] not in local for e in previous['items'])
                    ctx.progress(count,count,'已复用近期目录，本地分类已核对；未重复请求网站')
                    return {'preview_id':row['id'],'actor_id':actor['id'],'missing_count':missing,'total_count':count,'already_added_count':count-missing,'reports':previous['reports'],'works_imported':0,'cached':True,'tag_enrichment':previous.get('tag_enrichment',{}),**{k:previous[k] for k in sites.public() if k in previous}}
        with self.db.connect() as con:known={query_code(r[0]) for r in con.execute('SELECT code FROM works')}

        for key in config['priority']:
            if sites.reached:break
            options=config['sources'][key]
            if not options.get('enabled',True):continue
            seen=set();raw_seen=set();page=1
            try:
                adapter=self.multi.adapter(key,options,self.multi.http(config))
                if not (hasattr(adapter,'actor_catalog') or 'actor_works' in getattr(adapter,'capabilities',set())):continue
                await ctx.checkpoint();ctx.progress(message='正在核对目录来源：'+options.get('name',key),source=key)
                targets=await asyncio.to_thread(self.tools.identity_targets,actor,key,options) if member else [await asyncio.to_thread(self.tools.resolve,actor,key,options)]
                for adapter,credit in targets:
                    seen=set();raw_seen=set();page=1
                    try:
                        has_more=False
                        while page<=min(1000,self.tools.settings.get().max_pages):
                            await ctx.checkpoint();self.assert_actor(actor['id']);ctx.progress(message=f'扫描 {options.get("name",key)} 第 {page} 页；发现 {len(items)} 部尚未添加作品',page=page)
                            if isinstance(adapter,R18Local):
                                result=await asyncio.to_thread(adapter.actor_catalog,credit.external_id,names,page,page_size=300)
                            elif hasattr(adapter,'actor_catalog'):
                                result=await asyncio.to_thread(adapter.actor_catalog,credit.external_id,names,page)
                            else:
                                result=await asyncio.to_thread(adapter.search,credit.name,page,credit)
                            rows=result.get('items',result.get('records',[]));fresh=False;has_more=bool(result.get('has_more'))
                            for row in rows:
                                marker=(row.get('content_id',''),row.get('dvd_id') or row.get('code') or '',row.get('detail_url','')) if isinstance(row,dict) else (row.source_url,row.code)
                                if marker in raw_seen:continue
                                fresh=True;raw_seen.add(marker)
                                try:code=query_code(row.get('dvd_id') or row.get('code') or '') if isinstance(row,dict) else query_code(row.code)
                                except ValueError:continue
                                seen.add(code)
                                raw={k:row[k] for k in ('dvd_id','code','content_id','detail_url','title','title_ja','release_date','cover_url','genres','tags','categories') if k in row} if isinstance(row,dict) else row.public()
                                exists=code in known
                                entry=items.setdefault(code,{'code':code,'title':raw.get('title') or raw.get('title_ja') or code,'release_date':raw.get('release_date',''),
                                    'already_in_library':exists,'genres':[],'sources':[],'origins':[]})
                                raw_code=raw.get('dvd_id') or raw.get('code') or ''
                                if canonical(raw_code)==unicodedata.normalize('NFKC',str(raw_code)).strip().upper():
                                    if key=='r18local' or entry['title']==code:
                                        entry['title']=raw.get('title') or raw.get('title_ja') or entry['title']
                                    if key=='r18local' or not entry['release_date']:
                                        entry['release_date']=raw.get('release_date') or entry['release_date']
                                for field in ('genres','tags','categories'):
                                    values=raw.get(field) or []
                                    if isinstance(values,list):
                                        for value in values:
                                            label=value if isinstance(value,str) else value.get('name','') if isinstance(value,dict) else ''
                                            if isinstance(label,str) and label.strip() and label.strip() not in entry['genres']:entry['genres'].append(label.strip())
                                source_name=options.get('name',key)
                                if source_name not in entry['sources']:entry['sources'].append(source_name)
                                entry['origins'].append({'source':key,'kind':'dict' if isinstance(row,dict) else 'record',
                                    'row':raw,'credit':asdict(credit),**({'member_id':actor['id']} if member else {})})
                                if len(items)>=maximum:break
                            if not rows or not has_more or not fresh or len(items)>=maximum:break
                            page+=1
                        repeated=bool(has_more and rows and not fresh)
                        truncated=bool(has_more and (len(items)>=maximum or page>=min(1000,self.tools.settings.get().max_pages)))
                        reports.append({'source':key,'name':options.get('name',key),'state':'partial' if truncated or repeated else 'completed','count':len(seen),'pages':page,'message':'来源重复返回同一页，已停止重复请求；目录可能尚未完整。' if repeated else '达到扫描上限，请缩小范围或稍后继续' if truncated else ''})
                    except (SourceError,StudioError) as error:
                        reports.append({'source':key,'name':options.get('name',key),'state':'partial' if seen else 'failed','count':len(seen),'pages':page,'message':str(error)})
                        ctx.data['errors'].append(options.get('name',key)+'：'+str(error))
                    if seen:sites.record(options.get('base_url'),key)
            except (SourceError,StudioError) as error:
                reports.append({'source':key,'name':options.get('name',key),'state':'partial' if seen else 'failed','count':len(seen),'pages':page,'message':str(error)})
                ctx.data['errors'].append(options.get('name',key)+'：'+str(error))
        if (not reports or not any(r['state']!='failed' for r in reports)) and not await asyncio.to_thread(self.tools.cached_records,actor):raise StudioError('没有来源能完成目录扫描。'+'；'.join(r.get('message','') for r in reports),502)
        if member:
            for record in await asyncio.to_thread(self.tools.cached_records,actor):
                code=query_code(record.code)
                entry=items.setdefault(code,{'code':code,'title':record.title,'release_date':record.release_date,
                    'cover_url':record.cover_url,'origins':[],'genres':labels(record.genres),'sources':[record.source]})
                entry.setdefault('details',[]).append(record.public())
            return {'items':list(items.values()),'reports':reports}
        ctx.progress(message='正在批量读取本地作品分类，不额外访问网站')
        tag_summary=await asyncio.to_thread(self.catalog_tags.enrich,list(items.values()))
        missing=sum(code not in local for code in items);identity=uuid4().hex;payload={'catalog_version':2,'source_signature':self.multi.config_hash(config),'actor_id':actor['id'],'items':list(items.values()),'reports':reports,'tag_enrichment':tag_summary,'created_at':now(),**sites.public()}
        with self.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'actor_catalog',str(actor['id']),dumps(payload),time.time(),time.time()+7200))
        payload=await asyncio.to_thread(self.merge_lookup_records,identity,actor,payload)
        missing=sum(e['code'] not in local for e in payload['items']);items={e['code']:e for e in payload['items']}
        ctx.progress(len(items),len(items),f'目录共 {len(items)} 部，待添加 {missing} 部，已添加 {len(items)-missing} 部；尚未导入作品')
        return {'preview_id':identity,'actor_id':actor['id'],'missing_count':missing,'total_count':len(items),'already_added_count':len(items)-missing,'reports':reports,'works_imported':0,'tag_enrichment':tag_summary,**sites.public()}

    def load_selection(self,actor_id,identity,codes):
        self.preview(identity,actor_id)
        with self.db.connect() as con:data=json.loads(con.execute('SELECT payload FROM review_previews WHERE id=?',(identity,)).fetchone()[0])
        index={r['code']:r for r in normalized_entries(data['items'])}
        if not codes or len(codes)>500:raise StudioError('请选择扫描结果中 1～500 部不重复的作品')
        codes=list(dict.fromkeys(query_code(code) for code in codes))
        if not codes or len(codes)>500 or len(set(codes))!=len(codes) or set(codes)-index.keys():raise StudioError('请选择扫描结果中 1～500 部不重复的作品')
        return [index[code] for code in codes]

    def matched(self,record,actor,credit=None):
        keys={match_key(n) for n in self.tools.names(actor)}
        return any(any(match_key(n) in keys for n in [a.name,*a.aliases]) or credit and a.source==credit.source and a.external_id and a.external_id==credit.external_id for a in record.actors)

    def import_owners(self,actor_id,entry,records):
        with self.db.connect() as con:
            group=set(actor_identity.members(con,actor_id))
            if len(group)==1:return (actor_id,)
            known={(row[0],row[1]):row[2] for row in con.execute(
                'SELECT source,external_id,actor_id FROM metadata_actor_identities')}
        origin=set(entry.get('origin_members',()))
        if not origin<=group:
            raise StudioError('融合成员已更改，请重新扫描后再导入',409)
        names={identity:{match_key(name) for name in self.tools.names(self.actors.get(identity,raw=True))}
               for identity in group}
        owners=set()
        for record in records:
            for credit in record.actors:
                known_owner=known.get((credit.source,credit.external_id))
                if known_owner is not None:
                    if known_owner in group:owners.add(known_owner)
                    continue
                credit_names={match_key(name) for name in (credit.name,*credit.aliases) if name}
                matches={identity for identity,keys in names.items() if keys & credit_names}
                if len(matches)==1:owners.update(matches)
                elif len(matches & origin)==1:owners.update(matches & origin)
                for item in entry.get('origins',[]):
                    evidence=item.get('credit',{})
                    if credit.external_id and credit.external_id==evidence.get('external_id') and credit.source==evidence.get('source'):
                        owner=item.get('member_id')
                        if owner in origin:owners.add(owner)
        if not owners:raise StudioError('无法确认作品属于组内哪个艺名，暂未添加关联',409)
        return sorted(owners)

    def catalogue_core_ready(self,code,records,entry,fine=False):
        if not records:return False
        from .metasources.quality import valid
        payload=self.multi.merge(code,records)
        payload['genres']=labels([*payload.get('genres',[]),*entry.get('genres',[])])
        fields=('title','cover_url','release_date','actors','genres')+ (('studio','duration') if fine else ())
        return all(valid(field,payload.get(field)) for field in fields)

    async def import_selected(self,ctx,args):
        from .task_hub import TaskCancelled
        from .task_errors import failure,ItemContext
        require_confirmation(args.get('confirmed'))
        codes=list(dict.fromkeys(args['codes']));ctx.progress(0,len(codes),'正在初始化所选作品批量导入',phase='初始化')
        actor=await asyncio.to_thread(self.tools.actor,args['actor_id'])
        linked_codes={query_code(r[0]) for r in self.db_actor_links(actor['id'])}
        entries=args.get('_resume_entries')
        if entries is None:
            entries=await asyncio.to_thread(self.load_selection,actor['id'],args['preview_id'],codes)
        entries=[entry for entry in entries if entry['code'] in codes]
        if {entry['code'] for entry in entries}!=set(codes):raise StudioError('重试记录与原选择不一致，请重新扫描',409)
        await asyncio.to_thread(self.backups.snapshot,'before-selected-work-import')
        items=[];added=linked=0
        def report():
            failed=sum(r['state']=='failed' for r in items);skipped=sum(r['state']=='already_added' for r in items)
            return {'actor_id':actor['id'],'new_count':added,'linked':linked,'failed':failed,'skipped':skipped,'processed':len(items),'total':len(entries),'items':list(items),
                    'state':'partial' if failed else 'completed','message':f'已处理 {len(items)}/{len(entries)} 部，新增 {added} 部，关联 {linked} 条，跳过 {skipped} 部，失败 {failed} 部。'}
        ctx.progress(0,len(entries),'初始化完成，开始逐部处理',selection=entries,result=report(),phase='作品处理')
        try:
            for index,entry in enumerate(entries):
                await ctx.checkpoint();ctx.progress(index,len(entries),'正在处理：'+entry['code'])
                try:
                    result=await self._import_selected(ItemContext(ctx),{**args,'codes':[entry['code']],'_entries':[entry],'_defer_index':True,'_actor':actor,'_linked':linked_codes})
                    item=result['items'][0];added+=result['new_count'];linked+=result['linked']
                    if item['state'] in {'completed','already_added'}:linked_codes.add(entry['code'])
                except (TaskCancelled,asyncio.CancelledError):raise
                except Exception as error:
                    item={'code':entry['code'],'state':'failed','message':failure(error,task=ctx.data.get('id',''),code=entry['code'])}
                items.append(item)
                ctx.progress(index+1,len(entries),entry['code']+'：'+('失败，继续下一部' if item['state']=='failed' else '已跳过' if item['state']=='already_added' else '处理完成'),result=report())
        finally:
            completed=[r['code'] for r in items if r['state']=='completed']
            if completed:
                try:await asyncio.to_thread(self.multi.catalog.refresh_text,completed)
                except Exception as error:
                    warning=failure(error,'搜索索引更新',ctx.data.get('id',''))
                    ctx.progress(message=warning,result={**report(),'index_warning':warning})
        return report()

    def commit_import(self,payload,actor_id,origin_members=()):
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE');exists=bool(con.execute('SELECT 1 FROM works WHERE code=?',(self.multi.storage_code(con,payload['code']),)).fetchone())
            self.multi.save_work(con,payload);code=payload['code']
            group=set(actor_identity.members(con,actor_id))
            owners=set(origin_members) or {actor_id}
            if not owners<=group:raise StudioError('演员身份已更改，请重新扫描再导入',409)
            count=sum(con.execute('INSERT OR IGNORE INTO actor_works VALUES(?,?)',(owner,code)).rowcount for owner in sorted(owners))
            # Catalogue categories may have been verified from the private source
            # even when the online detail parser lacks that field.
            from .language import local_genre
            for name in labels(payload.get('_catalog_genres')):
                con.execute("INSERT OR IGNORE INTO work_terms(code,kind,name) VALUES(?,'category',?)",(code,name))
                zh,complete=local_genre(name);con.execute('INSERT OR IGNORE INTO term_labels VALUES(?,?,?)',(name,zh,'local' if complete else 'pending'))
            evidence=payload.get('_catalog_genre_evidence') or []
            if evidence and all(query_code(r.get('code',''))==query_code(code) for r in evidence):
                url='private-r18://work/'+quote(str(evidence[0]['cid']),safe='')
                con.execute('INSERT INTO source_observations VALUES(?,?,?,?,?,?,1) ON CONFLICT(code,field,source,source_url) DO UPDATE SET value_json=excluded.value_json,fetched_at=excluded.fetched_at,selected=1',(code,'genres','r18local',url,dumps(labels(payload.get('_catalog_genres'))),now()))
            audit(con,'work.import.selected',code,after={'actor_id':actor_id})
        return code,exists,count

    async def _import_selected(self,ctx,args):
        require_confirmation(args.get('confirmed'));actor=args.get('_actor') or self.tools.actor(args['actor_id'])
        entries=args['_entries']
        added=linked=failed=0;items=[];names=self.tools.names(actor)
        for i,entry in enumerate(entries):
            await ctx.checkpoint();self.assert_actor(actor['id']);code=entry['code'];records=[];errors=[]
            for raw in entry.get('details',[]):
                try:
                    record=restore_record(raw).validated(code)
                    if self.matched(record,actor):records.append(record)
                except (SourceError,ValueError,TypeError):continue
            if code in (args['_linked'] if '_linked' in args else {query_code(r[0]) for r in self.db_actor_links(actor['id'])}):
                items.append({'code':code,'state':'already_added','message':'已在该演员作品列表中，未重复导入'});continue
            ctx.progress(i,len(entries),'正在获取所选作品详情：'+code)
            local_cached=records
            records=[]
            fields={'title','actors','cover_url','release_date','genres','description','studio','series','duration'}
            trace=[]
            async for record in WorkRoute(self.multi,code).records_for(ctx,fields,report=trace):
                if record.actors and not self.matched(record,actor):continue
                records.append(record)
                if self.catalogue_core_ready(code,records,entry,fine=True):break
            errors.extend(item['error'] for item in trace if item.get('error'))
            for record in local_cached:
                if not any(row.source==record.source for row in records):records.append(record)
            if not records or not any(self.matched(r,actor) for r in records):
                from .task_errors import safe
                failed+=1;items.append({'code':code,'state':'failed','message':'没有取得可核对的详情或演员身份'+('：'+safe('；'.join(errors))[:800] if errors else ''),'errors':[safe(e) for e in errors]});continue
            await ctx.checkpoint()
            payload=self.multi.merge(code,records);payload['records']=[r.public() for r in records]
            payload['genres']=labels([*payload['genres'],*entry.get('genres',[])])
            payload['_catalog_genres']=labels(entry.get('genres'));payload['_catalog_genre_evidence']=entry.get('genre_evidence',[])
            payload=await asyncio.to_thread(self.multi.prepare_payload,payload)
            owners=await asyncio.to_thread(self.import_owners,actor['id'],entry,records)
            code,exists,count=await asyncio.to_thread(self.commit_import,payload,actor['id'],owners)
            added+=int(not exists);linked+=count;cover_error=''
            try:await self.tools.cover_resolver.resolve(ctx,code)
            except Exception as error:cover_error=str(error)
            items.append({'code':code,'state':'completed','cover_error':cover_error})
            ctx.progress(i+1,len(entries),'已处理所选作品：'+code)
        if not args.get('_defer_index'):await asyncio.to_thread(self.multi.catalog.refresh_text,[e['code'] for e in items if e.get('state')=='completed'])
        return {'actor_id':actor['id'],'new_count':added,'linked':linked,'failed':failed,'items':items,'state':'partial' if failed else 'completed',
            'message':f'新增 {added} 部，建立关联 {linked} 条，失败 {failed} 部；仅处理了你选中的作品。'}

