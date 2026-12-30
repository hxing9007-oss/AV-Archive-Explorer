"""Targeted, transactional enrichment using existing source and image services."""
import asyncio,json,re,sqlite3,time
from dataclasses import fields as dataclass_fields
from uuid import uuid4
from .work_quality import LABELS,valid_field,decode,language,clean,invalid_reason,minutes
from .quality_capabilities import sources
from .database import now
from .studio_common import StudioError,dumps,audit
from .metasources.base import SourceRecord,ActorCredit,SourceError
from .sample_identity import display_matches,local_records,local_work_evidence,corroborate_local
from .language import match_key,local_genre
from .work_route import WorkRoute

ROUTE_FIELD={'cover':'cover_url','samples':'sample_images','title_ja':'title','title_zh':'title',
             'summary_original':'description','summary_ja':'description','summary_zh':'description'}

def public_record(value):
    allowed={f.name for f in dataclass_fields(SourceRecord)}
    value={k:v for k,v in value.items() if k in allowed};value['actors']=[ActorCredit(**a) for a in value.get('actors',[])]
    return SourceRecord(**value)

class QualityEnrichment:
    def __init__(self,db,quality,multi,images,samples,catalog,backups,hub):
        self.db=db;self.quality=quality;self.multi=multi;self.images=images;self.samples=samples;self.catalog=catalog;self.backups=backups;self.hub=hub
        self.active={};self.start_lock=asyncio.Lock();self.work_locks={}
    def record_values(self,record):
        raw=clean(record.description_ja or record.description or record.description_en or record.description_zh)
        lang=language(raw);title=record.title
        return {**{k:getattr(record,k) for k in ('release_date','duration','studio','publisher','series','director')},
            'title_ja':title if language(title)=='ja' else '', 'title_zh':title if language(title)=='zh' else '',
            'title_en':record.title_en or (title if language(title)=='en' else ''),'actors':[a.name for a in record.actors],
            'genres':list(dict.fromkeys([*record.genres,*record.tags])),'cover':record.large_cover_url or record.cover_url,
            'samples':record.sample_images,'summary_original':raw,'summary_ja':record.description_ja or (raw if lang=='ja' else ''),
            'summary_en':record.description_en or (raw if lang=='en' else ''),'summary_zh':record.description_zh or (raw if lang=='zh' else '')}
    def local_r18(self,adapter,code):
        evidence=local_records(adapter.options,code)
        known=local_work_evidence(self.db,code)
        if not evidence and known:evidence=corroborate_local(adapter.options,code,known)
        if not evidence:raise SourceError('not_found','R18 未找到具有可靠番号/CID 关联的作品')
        with adapter.read() as con:
            records=[]
            for item in evidence:
                row=con.execute('SELECT * FROM derived_video WHERE rowid=? AND content_id=?',(item['record_id'],item['record_cid'])).fetchone()
                if not row or row['dvd_id'] and not display_matches(code,row['dvd_id']):continue
                record=adapter.record(con,row,code)
                from .metasources.r18local import image_url
                record.cover_url=image_url(row['jacket_thumb_url']) or record.cover_url
                record.sample_identity=item;records.append(record)
        if len({match_key(r.title) for r in records})>1:
            proof=(known or {}).get('corroboration',{});titles=set(proof.get('title_variants',[]))|{proof.get('title_ja','')};cast=set(proof.get('actors',[]))
            title_keys={match_key(title) for title in titles if title}
            records=[r for r in records if match_key(r.title) in title_keys and cast.intersection(a.name for a in r.actors)]
            if not records:raise SourceError('uncertain_mapping','R18 同号存在不同作品，简介及其他字段归属待确认')
        if not records:raise SourceError('not_found','R18 没有可核对的作品记录')
        return records
    def cached(self,code,source):
        with self.db.connect() as con:row=con.execute("SELECT value_json FROM quality_field_records WHERE code=? AND field='__record__' AND kind='source' AND source=? AND expires_at>?",(code,source,time.time())).fetchone()
        if row:return public_record(decode(row[0],{}))
        with self.db.connect() as con:previews=con.execute('SELECT payload FROM source_work_previews WHERE code=? AND expires_at>? ORDER BY created_at DESC LIMIT 20',(code,time.time())).fetchall()
        for preview in previews:
            payload=decode(preview[0],{}) or {}
            for record in payload.get('records',[]):
                if record.get('source')==source and display_matches(code,record.get('code','')):
                    return public_record(record).validated(code)
        return None
    def checked(self,code,source,field):
        with self.db.connect() as con:return bool(con.execute("SELECT 1 FROM quality_field_records WHERE code=? AND field=? AND kind='check' AND source=? AND state IN ('not_provided','failed','pending') AND expires_at>?",(code,field,source,time.time())).fetchone())
    def store(self,code,record,requested):
        if not display_matches(code,record.code):raise SourceError('mismatch','拒绝其他作品的候选资料')
        record.validated(code);values=self.record_values(record)
        evidence={'record_code':record.code,'record_cid':record.sample_identity.get('record_cid',''),'source_url':record.source_url,
                  'basis':record.description_evidence.get('basis') or '来源明确番号与输入规范化匹配；CID 仅使用已核对映射','fetched_at':record.fetched_at}
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            self.quality.record(con,code,'__record__','source',record.source,'verified',record.public(),evidence,86400)
            for field in requested:
                value=values.get(field)
                valid=bool(value) if field in {'cover','samples'} else valid_field(field,value)
                if field.startswith('summary') and invalid_reason(value,record.title,code):valid=False
                self.quality.record(con,code,field,'check',record.source,'verified' if valid else 'not_provided',value if valid else None,evidence,604800)
        return values,evidence
    def merge(self,code,record,requested,*,automatic=False):
        values,evidence=self.store(code,record,requested);report=self.quality.assess(code);changed=[];conflicts=[]
        with self.db.maintenance_lock,self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            old=dict(con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone());overrides=decode(old.get('metadata_overrides','{}'),{}) or {}
            con.execute('''INSERT OR IGNORE INTO work_sources(code,source,title,cover_url,detail_url,release_date,large_cover_url,duration,series,studio,is_detail_fetched,last_synced_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',(code,record.source,record.title,record.cover_url,record.source_url,record.release_date,record.large_cover_url,record.duration,record.series,record.studio,int(bool(record.actors and record.genres)),now()))
            for field in {'release_date','duration','studio','publisher','series','director'}-set(requested):
                current=old.get(field);incoming=values.get(field)
                if valid_field(field,current) and valid_field(field,incoming) and not self.equivalent(field,current,incoming):
                    self.quality.record(con,code,field,'conflict',record.source,'pending',incoming,evidence);conflicts.append(field)
            for field in requested:
                if field in {'cover','samples','code','summary_ja','summary_en','summary_zh'}:continue
                value=values.get(field)
                if not valid_field(field,value):continue
                if field=='summary_original' and invalid_reason(value,record.title,code):continue
                status=report['fields'][field];mapping={'actors':'performers','genres':'genres','summary_original':'description'}
                if status.get('locked') or mapping.get(field,field) in overrides:continue
                current=status['value']
                column={'summary_original':'summary_original'}.get(field,field)
                if column in old and old[column] and old[column]!=current and valid_field(field,old[column]):continue
                if status['state'] in {'complete','pending'} and current:
                    if self.equivalent(field,current,value):continue
                    self.quality.record(con,code,field,'conflict',record.source,'pending',value,evidence);conflicts.append(field);continue
                if field in {'title_en'}:
                    self.quality.record(con,code,field,'extra',record.source,'verified',value,evidence)
                elif field in {'title_ja','title_zh'}:
                    con.execute('UPDATE works SET '+field+'=? WHERE code=?',(value,code))
                    if not valid_field('title_ja',old['title']) or old['title']==code:con.execute('UPDATE works SET title=? WHERE code=?',(value,code))
                elif field=='actors':
                    if automatic:
                        existing=decode(old['performers_json'],[]) or []
                        con.execute('UPDATE works SET performers_json=? WHERE code=?',
                                    (dumps(list(dict.fromkeys([*existing,*value]))),code))
                        changed.append(field)
                        self.quality.record(con,code,field,'selected',record.source,'verified',value,evidence)
                        continue
                    unresolved=False;names=[]
                    for credit in record.actors:
                        actor={'name':credit.name,'aliases':credit.aliases,'identities':[{'source':credit.source or record.source,'external_id':credit.external_id,'profile_url':credit.profile_url}]}
                        matches,uncertain,stable=self.multi.matches(con,actor)
                        if matches and uncertain:
                            unresolved=True;continue
                        if matches:target=matches[0]['id']
                        else:
                            target=self.db.next_actor_id(con)
                            con.execute('INSERT INTO actors(id,name,name_zh,name_ja,created_at) VALUES(?,?,?,?,?)',(target,credit.name,credit.name if language(credit.name)=='zh' else '',credit.name if language(credit.name)=='ja' else '',now()))
                            con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id,stage_name) VALUES(?,?)',(target,credit.name))
                        for alias in [credit.name,*credit.aliases]:con.execute('INSERT OR IGNORE INTO actor_aliases VALUES(?,?,?)',(target,alias,match_key(alias)))
                        con.execute('INSERT OR IGNORE INTO actor_works VALUES(?,?)',(target,code));names.append(credit.name)
                        if credit.external_id:con.execute('INSERT OR IGNORE INTO metadata_actor_identities VALUES(?,?,?,?,?)',(credit.source or record.source,credit.external_id,target,credit.profile_url,now()))
                    if unresolved:self.quality.record(con,code,field,'conflict',record.source,'pending',value,evidence);conflicts.append(field)
                    if not names:continue
                    existing=decode(old['performers_json'],[]) or [];con.execute('UPDATE works SET performers_json=? WHERE code=?',(dumps(list(dict.fromkeys([*existing,*names]))),code))
                elif field=='genres':
                    for name in value:
                        if not valid_field('studio',name):continue
                        con.execute("INSERT OR IGNORE INTO work_terms(code,kind,name) VALUES(?,'category',?)",(code,name))
                        con.execute('INSERT OR IGNORE INTO source_terms VALUES(?,?,?)',(code,record.source,name))
                        zh,complete=local_genre(name);con.execute('INSERT OR IGNORE INTO term_labels VALUES(?,?,?)',(name,zh,'local' if complete else 'pending'))
                elif field=='summary_original':
                    payload=self.multi.summaries.prepare({**{k:v for k,v in old.items() if k.startswith('summary_')},'description':value,'description_ja':values['summary_ja'],'description_zh':values['summary_zh'],'summary_source':record.source,'summary_source_url':record.source_url},translate=False)
                    from .summaries import FIELDS
                    fields=set(FIELDS)
                    for text_field in ('summary_ja','summary_zh'):
                        if (text_field not in requested or report['fields'][text_field].get('locked')
                                or text_field in overrides or valid_field(text_field,old[text_field])):
                            fields.discard(text_field)
                            if text_field=='summary_ja':fields.discard('summary_ja_machine')
                    fields=sorted(fields)
                    con.execute('UPDATE works SET '+','.join(k+'=?' for k in fields)+' WHERE code=?',[payload.get(k,0 if k=='summary_ja_machine' else '') for k in fields]+[code])
                else:con.execute('UPDATE works SET '+field+'=? WHERE code=?',(value,code))
                changed.append(field)
                self.quality.record(con,code,field,'selected',record.source,'verified',value,evidence)
            # Keep independently published English text without replacing selected Japanese original.
            for field in {'summary_en','summary_ja','summary_zh'}&set(requested):
                value=values.get(field,'');state=report['fields'][field]
                if field in overrides or 'description' in overrides:continue
                if field in old and valid_field(field,old[field]):continue
                if value and not invalid_reason(value,record.title,code) and state['state'] not in {'complete','not_applicable','pending'} and not state.get('locked'):
                    if field=='summary_en':self.quality.record(con,code,field,'extra',record.source,'verified',value,evidence)
                    else:con.execute('UPDATE works SET '+field+'=?'+(',summary_ja_machine=0' if field=='summary_ja' else '')+' WHERE code=?',(value,code))
                    changed.append(field)
            if changed:
                con.execute('UPDATE works SET metadata_updated_at=?,last_synced_at=? WHERE code=?',(now(),now(),code))
                audit(con,'quality.enrich',code,after={'fields':changed,'source':record.source,'conflicts':conflicts})
        return changed,conflicts
    @staticmethod
    def equivalent(field,left,right):
        if field=='duration':return minutes(left)==minutes(right)
        if field in {'actors','genres'}:return {match_key(v) for v in left}=={match_key(v) for v in right}
        return match_key(str(left))==match_key(str(right))
    def needs(self,report,selected=None):
        wanted=set(selected or LABELS)
        result={f for f in report['needs'] if f in wanted}
        for f in ('cover','samples'):
            value=report['fields'][f]
            if f in wanted and value['state']=='pending' and not value.get('locked') and not value.get('conflicts'):result.add(f)
        # A translation gap is solved locally when a real original already exists.
        if report['fields']['summary_original']['state']=='complete':result.discard('summary_original')
        return result
    async def start(self,codes=None,fields=None,confirmed=False):
        if not confirmed:raise StudioError('批量补全需要确认作品数量及来源范围',428)
        if codes is None:
            with self.db.connect() as con:codes=[r[0] for r in con.execute('SELECT code FROM works ORDER BY code')]
        codes=list(dict.fromkeys(self.catalog.require_code(c) for c in codes))
        if not codes or len(codes)>5000:raise StudioError('请选择 1～5000 部作品')
        selected=list(dict.fromkeys(fields or LABELS))
        if set(selected)-set(LABELS):raise StudioError('包含未知字段')
        signature=dumps([sorted(codes),sorted(selected)])
        async with self.start_lock:
            previous=self.active.get(signature)
            if previous:
                old=self.hub.get(previous)
                if old['state'] in {'running','queued','paused','cancelling'}:return old
            task=await self.hub.start('quality_enrich',{'codes':codes,'fields':selected});self.active[signature]=task['id'];return task
    async def task(self,ctx,args):
        from .task_errors import failure,ItemContext
        ctx.progress(0,len(args['codes']),'正在初始化资料补全',phase='初始化')
        await asyncio.to_thread(self.backups.snapshot,'before-quality-enrichment')
        results=[];codes=args['codes'];deadline_per=90
        def report():
            return {'state':'partial' if any(r['state'] not in {'completed','skipped'} for r in results) else 'completed','items':list(results),
                    'processed':len(results),'total':len(codes),'failed':sum(r['state']=='failed' for r in results),
                    'message':f'已处理 {len(results)}/{len(codes)} 部作品，失败 {sum(r["state"]=="failed" for r in results)} 部，补齐 {sum(len(r.get("changed",[])) for r in results)} 项；原有有效内容保留。'}
        for index,code in enumerate(codes):
            await ctx.checkpoint();ctx.progress(index,len(codes),'正在检测并补全：'+code,phase='作品处理',source_activity={'code':code,'sources':[]})
            lock=self.work_locks.setdefault(code,asyncio.Lock())
            async with lock:
                from .network import STANDARD_HTTP
                transport=STANDARD_HTTP.set(True)
                try:result=await self.enrich_one(ItemContext(ctx),code,args['fields'],time.monotonic()+deadline_per,routed=True)
                except Exception as error:
                    from .task_hub import TaskCancelled
                    if isinstance(error,(TaskCancelled,asyncio.CancelledError)):raise
                    result={'code':code,'state':'failed','error':failure(error,task=ctx.data.get('id',''),code=code),'changed':[]}
                finally:STANDARD_HTTP.reset(transport)
            results.append(result);ctx.progress(index+1,len(codes),code+'：'+('处理失败，继续下一部' if result['state']=='failed' else '已补齐 '+str(len(result.get('changed',[])))+' 项'),result=report())
        return report()
    async def enrich_one(self,ctx,code,selected,deadline,*,automatic=False,allow_public=True,routed=False):
        before=await self.multi.invoke(ctx,lambda:self.quality.assess(code),deadline);needs=self.needs(before,selected)
        changed=[];attempts=[];conflicts=[]
        config,providers=sources(self.multi,code);client=self.multi.http(config)
        from .task_errors import safe
        from .quality_routing import MAKERS, official_host
        route=WorkRoute(self.multi,code) if routed else None
        live={}
        def update(provider,state,**details):
            key=provider['id']
            entry={'source':key,'name':provider['name'],'state':state,**details}
            if provider.get('verified_at'):entry['verified_at']=provider['verified_at']
            live[key]=entry
            if routed:ctx.progress(message=f'{code} · {provider["name"]}',source_activity={'code':code,'sources':list(live.values())})
            return entry
        local_matches=[];local_evidence=[]
        if routed and needs and (local:=next((p for p in providers if p['id']=='r18local'),None)):
            update(local,'searching',fields=sorted(needs))
            try:
                local_evidence=await self.multi.invoke(ctx,route.r18,deadline)
                local_matches=route.select_local(local_evidence)
                if local_matches:update(local,'found',code=local_matches[0].code)
                else:attempts.append(update(local,'not_found',error='R18 本地库未找到可核对的番号或 CID'))
            except (SourceError,StudioError,OSError,sqlite3.Error) as error:
                attempts.append(update(local,getattr(error,'kind','network_error'),error=safe(error)))
        # Existing asset records are checked before looking up their metadata again.
        with self.db.connect() as con:
            old=dict(con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone())
            rows=[dict(r) for r in con.execute('SELECT * FROM work_samples WHERE code=? ORDER BY position',(code,))]
        if not routed and 'cover' in needs and (old['large_cover_url'] or old['cover_url']):
            record=SourceRecord(code=code,title=old['title'],source=old['metadata_source_name'] or 'local',source_url=old['metadata_source_url'] or old['detail_url'],cover_url=old['cover_url'],large_cover_url=old['large_cover_url'])
            try:await self.cover(ctx,code,record,deadline,changed)
            except Exception as error:
                from .task_hub import TaskCancelled
                if isinstance(error,TaskCancelled):raise
                attempts.append({'source':'local','field':'cover','state':'failed','error':str(error)})
        if not routed and 'samples' in needs:
            for row in rows:
                await ctx.checkpoint()
                if self.samples.file(row) or row['state']=='duplicate':continue
                try:await self.multi.invoke(ctx,lambda:self.samples.get(code,row['position'],retry=True,upgrade_quality=False),deadline)
                except Exception as error:
                    from .task_hub import TaskCancelled
                    if isinstance(error,TaskCancelled):raise
                    if time.monotonic()>=deadline:break
        for provider in providers:
            provider['cached']=self.cached(code,provider['id']) if provider['id']!='r18local' else None
        chosen=None
        network={}
        if routed and needs:
            chosen,basis=route.manufacturer(local_evidence,old['release_date'])
            network={p['id']:p for p in route.network(local_evidence,{ROUTE_FIELD.get(f,f) for f in needs},old['release_date'])}
            if chosen in network:
                reviewed=network[chosen]
                declared=[field for field in LABELS if ROUTE_FIELD.get(field,field) in reviewed['fields']]
                providers=[p for p in providers if p['id']!=chosen]+[{**reviewed,'fields':declared,
                    'cached':self.cached(code,chosen),'private':False,'paused':False,'order':0}]
            for key in MAKERS:
                provider=next((p for p in providers if p['id']==key),None)
                if key==chosen:
                    if not provider:attempts.append(update({'id':key,'name':MAKERS[key][0]},'skipped',error=basis+'；暂无启用且验证通过的官网适配器'))
                elif provider:
                    attempts.append(update(provider,'skipped',error=basis+'；此官网不适用于该作品'))
            if not chosen:attempts.append(update({'id':'manufacturer','name':'厂商识别'},'skipped',error=basis))
        def rank(p):
            coverage=len(needs&set(p['fields']))
            if routed:return (0 if p['id']=='r18local' else 1 if p['id']==chosen else 2,network_order.get(p['id'],len(network)))
            return (0 if p['private'] else 1 if p['cached'] else 2, -coverage, -(p['success_rate'] or 0),p['average_seconds'] or 10,p['order'])
        network_order={key:i for i,key in enumerate(network)}
        providers.sort(key=rank)
        queries=0
        cover_cache_checked=False
        for provider in providers:
            await ctx.checkpoint()
            key=provider['id']
            if routed and not cover_cache_checked and key!='r18local':
                cover_cache_checked=True
                if 'cover' in needs and (old['large_cover_url'] or old['cover_url']):
                    known_cover=SourceRecord(code=code,title=old['title'],source='local',source_url=old['detail_url'],
                                             cover_url=old['cover_url'],large_cover_url=old['large_cover_url'])
                    try:await self.cover(ctx,code,known_cover,deadline,changed)
                    except Exception as error:
                        from .task_hub import TaskCancelled
                        if isinstance(error,TaskCancelled):raise
                        attempts.append(update({'id':'local','name':'既有封面地址'},'image_failed',error=safe(error)))
            if routed and (key in MAKERS and key!=chosen or key=='r18local' and not local_matches):continue
            if routed and key not in MAKERS and official_host(provider['options'].get('base_url','')):
                attempts.append(update(provider,'skipped',error='厂商官网仅由已核对的第二级适配器查询'));continue
            if not allow_public and not (provider['private'] or provider['cached']):continue
            current=await self.multi.invoke(ctx,lambda:self.quality.assess(code),deadline);needs=self.needs(current,selected)
            target=needs&set(provider['fields'])
            target={f for f in target if key=='r18local' or not self.checked(code,key,f)}
            # No source request is needed solely to translate an existing original.
            if current['fields']['summary_original']['state']=='complete':target-={'summary_original','summary_zh'}
            if current['fields']['title_ja']['state']=='complete' or language(old['title'])=='en':target.discard('title_zh')
            if not target:
                if routed and key!='r18local':
                    attempts.append(update(provider,'skipped',error='本轮没有该来源可提供且尚需补全的字段'))
                continue
            if provider['paused'] and not provider['cached']:
                health=provider.get('health',{})
                attempts.append(update(provider,health.get('state','cooldown'),fields=sorted(target),http_status=health.get('status'),
                    error=health.get('last_error') or '来源处于冷却或暂停状态'))
                with self.db.connect() as con:
                    for field in target:self.quality.record(con,code,field,'check',provider['id'],'failed',None,{'kind':'cooldown','error':'来源处于冷却或禁止自动访问状态，仅使用已有缓存'},300)
                continue
            if routed and key!='r18local' and not provider['cached'] and key not in network:
                attempts.append(update(provider,'skipped',fields=sorted(target),error='当前配置尚无成功的番号查询验证'))
                continue
            if not provider['private'] and not provider['cached'] and queries>=4:
                attempts.append(update(provider,'skipped',error='已达到单部作品的在线来源预算'));continue
            if time.monotonic()>=deadline:
                attempts.append(update(provider,'skipped',error='已达到单部作品的检索时间预算'));continue
            ctx.progress(message=code+' · '+provider['name']+' · '+ '、'.join(LABELS[f] for f in sorted(target)))
            update(provider,'searching',fields=sorted(target))
            started=time.monotonic()
            try:
                record=provider['cached'];adapter=None
                if routed and key=='r18local':records=local_matches
                elif record:records=[record]
                else:
                    options=dict(provider['options'])
                    if provider['id']=='r18dev':options['_sample_identity_records']=self.samples.identity_records(code)
                    if not provider['private']:queries+=1
                    if routed:
                        records=[await self.multi.invoke(ctx,lambda:route.lookup(network[key],local_evidence),deadline)]
                    else:
                        adapter=self.multi.adapter(provider['id'],options,client)
                        if 'code' not in getattr(adapter,'capabilities',set()):
                            attempts.append(update(provider,'skipped',error='该来源不支持完整番号检索'));continue
                        records=await self.multi.invoke(ctx,lambda:self.local_r18(adapter,code) if provider['id']=='r18local' else [adapter.lookup_samples(code) if provider['id']=='r18dev' else adapter.lookup(code)],deadline)
                obtained=set();matched=[];source_conflicts=set();image_errors=[]
                for record in records:
                    record.validated(code)
                    matched.append(record.sample_identity.get('record_code') or record.original_code or record.code)
                    values=self.record_values(record)
                    obtained.update(field for field in target if
                                    (bool(values.get(field)) if field in {'cover','samples'} else valid_field(field,values.get(field)))
                                    and not (field.startswith('summary') and invalid_reason(values[field],record.title,code)))
                    update(provider,'comparing',code=matched[-1],fields=sorted(obtained),missing=sorted(target-obtained))
                    def merge_record():
                        return self.merge(code,record,target,automatic=True) if automatic else self.merge(code,record,target)
                    actual=await self.multi.invoke(ctx,merge_record,deadline);changed+=actual[0];conflicts+=actual[1]
                    source_conflicts.update(actual[1])
                    for field,handler in (('cover',self.cover),('samples',self.stills)):
                        if field not in obtained:continue
                        try:
                            await handler(ctx,code,record,deadline,changed)
                            if self.quality.assess(code)['fields'][field]['state']!='complete':
                                image_errors.append(LABELS[field]+'未通过下载或本地验证')
                        except Exception as error:
                            from .task_hub import TaskCancelled
                            if isinstance(error,TaskCancelled):raise
                            image_errors.append(LABELS[field]+'：'+safe(error))
                entry=update(provider,'image_failed' if image_errors else 'completed' if obtained else 'not_provided',
                    code=matched[0] if matched else '',fields=sorted(obtained),
                    missing=sorted(target-obtained | {field for field in ('cover','samples') if field in obtained and self.quality.assess(code)['fields'][field]['state']!='complete'}),
                    conflicts=sorted(source_conflicts),cached=bool(provider['cached']),error='；'.join(image_errors))
                attempts.append(entry)
                self.multi.metrics.add(key,'matched',time.monotonic()-started,obtained)
            except Exception as error:
                from .task_hub import TaskCancelled
                if isinstance(error,(TaskCancelled,asyncio.CancelledError)):raise
                kind=getattr(error,'kind','failed');attempts.append(update(provider,kind,error=safe(error),missing=sorted(target),http_status=getattr(error,'status',None)))
                with self.db.connect() as con:
                    for field in target:self.quality.record(con,code,field,'check',provider['id'],'pending' if kind in {'mismatch','uncertain_mapping','ambiguous'} else 'not_provided' if kind in {'not_found','not_applicable'} else 'failed',None,{'error':safe(error),'kind':kind},604800 if kind in {'not_found','not_applicable'} else 300)
                self.multi.metrics.add(provider['id'],kind,time.monotonic()-started)
        report=self.quality.assess(code)
        for field in ('title_zh','title_ja') if routed else ('title_zh',):
            if field not in self.needs(report,selected):continue
            await ctx.checkpoint();ctx.progress(message=code+' · 本地翻译缺失的'+LABELS[field])
            if await self.multi.invoke(ctx,lambda:self.translate_title(code,automatic=automatic,target=field[-2:]),time.monotonic()+190):changed.append(field)
        if report['fields']['summary_original']['state']=='complete' and any(f in selected and not report['fields'][f].get('locked') and report['fields'][f]['state'] in {'missing','invalid','failed','not_provided'} for f in ('summary_zh','summary_ja')):
            await ctx.checkpoint();ctx.progress(message=code+' · 正在本机补齐简介译文，不重新查询原文')
            targets={f for f in ('summary_ja','summary_zh') if f in selected and f in self.needs(report,selected)}
            options={'targets':targets} if routed else {}
            result=await self.multi.invoke(ctx,lambda:self.multi.summaries.refresh(code,force=False,fetch=False,generate_ja='summary_ja' in selected,**options),time.monotonic()+190)
            for field in ('summary_zh','summary_ja'):
                if result.get(field) and not report['fields'][field]['value']:changed.append(field)
        if changed:await asyncio.to_thread(self.catalog.refresh_text,[code])
        after=self.quality.assess(code)
        return {'code':code,'state':'partial' if self.needs(after,selected) or after['pending'] else 'completed','before_score':before['score'],'score':after['score'],
                'changed':list(dict.fromkeys(changed)),'conflicts':list(dict.fromkeys(conflicts)),'sources':attempts,'remaining':after['needs'],'pending':after['pending']}
    def translate_title(self,code,*,automatic=False,target='zh'):
        from .language import simplified
        from .local_translation import translate_local
        from .summaries import Summaries
        from .translation_glossary import cache_key,instruction,matching
        field='title_'+target
        localizer=getattr(self.multi,'bilingual',None)
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
            if not row:return False
            old=dict(row)
            recent_failure=automatic and con.execute("""SELECT 1 FROM quality_field_records
                WHERE code=? AND field=? AND kind='check' AND source='local_translation'
                AND state='failed' AND expires_at>?""",(code,field,time.time())).fetchone()
            locked=con.execute("""SELECT 1 FROM quality_field_records WHERE code=? AND field=?
                AND kind='override' AND state IN ('locked','not_applicable')""",(code,field)).fetchone()
        overrides=decode(old['metadata_overrides'],{}) or {}
        if recent_failure or locked or field in overrides or old['title_translation_status']=='manual' and old[field].strip() or valid_field(field,old[field]):return False
        alternate=old['title_ja' if target=='zh' else 'title_zh']
        raw=next((text for text in (old['title'],alternate) if language(text)==target and valid_field(field,text)), '')
        sources=(old['title'],alternate) if target=='ja' else (alternate,old['title'])
        if not raw:raw=next((text for text in sources if language(text) in {'zh','ja','en'} and valid_field('title_source',text)), '')
        if not raw:return False
        source_language=language(raw)
        cfg=self.images.settings_store.get()
        terms=matching(self.db,raw,target,code)
        key=cache_key('ollama:'+cfg.translation_url+':'+cfg.translation_model,terms)
        evidence={'original':raw,'model':cfg.translation_model,'basis':'已有真实标题的本地翻译'}
        try:
            if source_language==target:
                translated=simplified(raw) if target=='zh' else raw
            else:
                if not localizer or not localizer.configured():
                    if automatic:return False
                    raise StudioError('本地双语翻译未启用，原文已保留')
                if target=='zh':
                    unit={'kind':'title','original':raw,'code':code,'ja':raw if source_language=='ja' else old['title_ja'],'source':old['title']}
                    translated=next((value for _,value,error in localizer.translate_batch([unit]) if not error),'')
                else:
                    cached=self.db.translation_cache(raw,target,key)
                    translated=cached['translated'] if cached else translate_local(raw,target,cfg.translation_url,cfg.translation_model,cfg.translation_timeout,context=instruction(terms))
                Summaries.validate_translation(raw,translated,target)
            if not valid_field(field,translated):raise StudioError('本地模型未返回有效译名，原文已保留')
            with self.db.maintenance_lock,self.db.connect() as con:
                con.execute('BEGIN IMMEDIATE');row=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
                if not row:return False
                current=dict(row)
                overrides=decode(current['metadata_overrides'],{}) or {}
                locked=con.execute("SELECT 1 FROM quality_field_records WHERE code=? AND field=? AND kind='override' AND state IN ('locked','not_applicable')",(code,field)).fetchone()
                if locked or field in overrides or any(current[k]!=old[k] for k in ('title','title_zh','title_ja','title_translation_status')):return False
                other='title_ja' if target=='zh' else 'title_zh'
                status=current['title_translation_status']
                if status!='manual':status='complete' if valid_field(other,current[other]) else 'pending'
                con.execute(f"UPDATE works SET {field}=?,title_source=?,title_translation_status=?,title_translation_error='' WHERE code=?",(translated,old['title'],status,code))
                self.quality.record(con,code,field,'selected','local_translation','verified',translated,evidence)
                audit(con,'quality.translate_title',code,after={'model':evidence['model'],'language':target})
            if source_language!=target:self.db.save_translation_cache(raw,target,key,translated,source_language)
            return True
        except Exception as error:
            with self.db.connect() as con:
                if con.execute('SELECT 1 FROM works WHERE code=?',(code,)).fetchone():
                    self.quality.record(con,code,field,'check','local_translation','failed',None,{**evidence,'error':str(error)},300)
            return False
    async def cover(self,ctx,code,record,deadline,changed):
        from .task_hub import TaskCancelled
        errors=[]
        for url in dict.fromkeys(filter(None,(record.large_cover_url,record.cover_url))):
            try:
                await self.save_cover(ctx,code,record,url,deadline,changed)
                return
            except TaskCancelled:raise
            except Exception as error:
                errors.append(error)
        if errors:raise errors[-1]

    async def save_cover(self,ctx,code,record,url,deadline,changed):
        status=self.quality.assess(code)['fields']['cover']
        if status['state']=='complete' or status.get('locked'):return
        from .cover_quality import dimensions
        raw=await self.multi.invoke(ctx,lambda:self.images.settings_store.get().download_images and self.multi.http(self.multi.configuration()).get(url,15*1024*1024,headers={'Referer':record.source_url if record.source_url.startswith('http') else 'https://www.dmm.co.jp/'})[0],deadline)
        if not raw:return
        dimensions(raw)
        # Validate first, then atomically replace only a missing/invalid cache binding.
        import hashlib
        key=hashlib.sha256(('original:cover:'+url).encode()).hexdigest();path=self.images.directory/(key+'.img');tmp=path.with_suffix('.'+uuid4().hex+'.part')
        from PIL import Image
        import io
        with Image.open(io.BytesIO(raw)) as picture:
            if picture.width*picture.height>30_000_000 or picture.format not in {'JPEG','PNG','WEBP','GIF','AVIF'}:raise StudioError('封面格式或尺寸超过安全限制')
            picture.load();mime=Image.MIME.get(picture.format,'image/jpeg')
        try:tmp.write_bytes(raw);tmp.replace(path)
        finally:tmp.unlink(missing_ok=True)
        with self.db.connect() as con:
            current=dict(con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone());overrides=decode(current['metadata_overrides'],{}) or {}
            if {'cover_url','large_cover_url'}&set(overrides):return
            if (current['large_cover_url'] or current['cover_url'])!=status['value']:return
            con.execute('UPDATE works SET cover_url=?,large_cover_url=? WHERE code=?',(url,url,code))
            con.execute('''INSERT INTO work_images(code,kind,requested_url,downloaded_url,cache_key,mime,status,error,attempted_at)
             VALUES(?,'cover',?,?,?,?, 'complete','',?) ON CONFLICT(code,kind) DO UPDATE SET requested_url=excluded.requested_url,downloaded_url=excluded.downloaded_url,cache_key=excluded.cache_key,mime=excluded.mime,status='complete',error='',attempted_at=excluded.attempted_at''',(code,url,url,key,mime,time.time()))
        changed.append('cover')
    async def stills(self,ctx,code,record,deadline,changed):
        status=self.quality.assess(code)['fields']['samples']
        if status['state']=='complete' or status.get('locked') or status['state']=='not_applicable':return
        evidence=record.sample_identity or {'record_code':record.code,'record_cid':'','source':record.source,'record_id':record.source_url,'sample_urls':record.sample_images}
        rows=self.samples.add(code,record.sample_images,record.source,record.source_url,evidence)
        for row in rows:
            await ctx.checkpoint()
            if self.samples.file(row):continue
            try:await self.multi.invoke(ctx,lambda:self.samples.get(code,row['position'],retry=True,upgrade_quality=False),deadline)
            except Exception as error:
                from .task_hub import TaskCancelled
                if isinstance(error,TaskCancelled):raise
                if time.monotonic()>=deadline:break
        if self.quality.assess(code)['fields']['samples']['state']=='complete':changed.append('samples')
