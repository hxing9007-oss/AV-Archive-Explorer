"""演员主页的实际作品采集及封面补齐，共用现有元数据解析和持久化。"""
import asyncio,hashlib,json,re,time,io
from pathlib import Path
from PIL import Image
from .database import now
from .language import match_key
from .metasources.base import ActorCredit,SourceError
from .metasources.identity import query_code
from .work_route import WorkRoute
from .studio_common import StudioError,audit,dumps
from .images import ImageError


class PublicImages:
    def __init__(self,multi):self.multi=multi
    def fetch(self,url,referer):
        try:return self.multi.http(self.multi.configuration()).get(url,15*1024*1024,headers={'Referer':referer} if str(referer).startswith(('https://','http://')) else None)[0]
        except SourceError as error:raise ImageError(str(error)) from None


class ActorWorkTools:
    def __init__(self,db,actors,multi,images,backups,settings):
        self.db=db;self.actors=actors;self.multi=multi;self.images=images;self.backups=backups;self.settings=settings
        self.downloader=PublicImages(multi)
        from .cover_resolver import CoverResolver
        self.cover_resolver=CoverResolver(self)
    def actor(self,identity):
        actor=self.actors.get(identity)
        if actor.get('deleted_at'):raise StudioError('演员已在回收站，请先恢复',409)
        return actor
    @staticmethod
    def names(actor):return list(dict.fromkeys(n for n in [actor.get('name_ja'),actor.get('stage_name'),actor.get('name'),actor.get('name_zh'),*actor.get('aliases',[])] if n))

    def cached_records(self,actor):
        """Share verified single-work discoveries with actor catalogs, without importing."""
        from .actor_workspace import restore_record
        with self.db.connect() as con:
            identities={(r['source'],r['external_id']):r['actor_id'] for r in con.execute('SELECT source,external_id,actor_id FROM metadata_actor_identities')}
            owners={}
            for row in con.execute('SELECT a.id,a.name,a.name_ja,a.name_zh,al.normalized FROM actors a LEFT JOIN actor_aliases al ON al.actor_id=a.id'):
                for value in (row['name'],row['name_ja'],row['name_zh'],row['normalized']):
                    if value:owners.setdefault(match_key(value),set()).add(row['id'])
            rows=con.execute("SELECT code,payload FROM source_work_previews WHERE code<>'' ORDER BY created_at DESC").fetchall()
        keys={match_key(n) for n in self.names(actor)};records=[];seen=set()
        for row in rows:
            try:
                payload=json.loads(row['payload']);code=query_code(row['code'])
                if not payload.get('found') or query_code(payload.get('code',''))!=code:continue
                for raw in payload.get('records',[]):
                    if not isinstance(raw,dict) or not raw.get('actors') or (code,raw.get('source','')) in seen:continue
                    try:record=restore_record(raw).validated(code)
                    except (ValueError,TypeError,KeyError,SourceError):continue
                    for credit in record.actors:
                        owner=identities.get((credit.source,credit.external_id)) if credit.external_id else None
                        if owner is None:
                            names={match_key(n) for n in [credit.name,*credit.aliases] if n}
                            if keys.isdisjoint(names):continue
                            if set().union(*(owners.get(n,set()) for n in names))!={actor['id']}:continue
                        elif owner!=actor['id']:continue
                        records.append(record);seen.add((code,record.source));break
            except (ValueError,TypeError,KeyError,SourceError):continue
        return records

    def identity_targets(self,actor,key,options):
        """Use every saved source ID, with exact unambiguous private-name lookups for new aliases."""
        names=self.names(actor)
        config=self.multi.configuration()
        adapter=self.multi.adapter(key,{**options,'_actor_names':names},self.multi.http(config))
        with self.db.connect() as con:
            owners={row[0]:row[1] for row in con.execute(
                'SELECT external_id,actor_id FROM metadata_actor_identities WHERE source=?',(key,))}
            saved={external for external,owner in owners.items() if owner==actor['id']}
            saved.update(row[0] for row in con.execute("""SELECT i.external_id FROM actor_identities i
                JOIN public_actor_sources s ON s.id=i.source_id WHERE i.actor_id=? AND s.adapter=? AND i.external_id<>''""",
                (actor['id'],key)))
        if 'actor' in getattr(adapter,'capabilities',set()):
            for name in dict.fromkeys(names):
                try:candidates=adapter.actor_search(name).get('actors',[])
                except SourceError as error:
                    if error.kind in {'restricted','rate_limited','cooldown','blocked'}:break
                    continue
                matches={credit.external_id for credit in candidates if credit.external_id
                    and owners.get(credit.external_id,actor['id'])==actor['id']
                    and any(match_key(value)==match_key(name) for value in (credit.name,*credit.aliases))}
                if len(matches)==1:saved.update(matches)
        if saved:
            return [(adapter,ActorCredit(names[0],aliases=names,source=key,external_id=value)) for value in sorted(saved)]
        return [self.resolve(actor,key,options)]
    def resolve(self,actor,source_key=None,source_options=None):
        config=self.multi.configuration();client=self.multi.http(config);names=self.names(actor);keys={match_key(n) for n in names};errors=[]
        if source_key:
            options=source_options or (self.multi.private_sources.options() if source_key=='r18local' else config['sources'].get(source_key))
            if not options:raise SourceError('not_found','来源未配置或已停用')
            config={**config,'priority':[source_key],'sources':{source_key:options}}
        private_options=(config['sources'].get('r18local') if source_key=='r18local' else self.multi.private_sources.options() if not source_key else None)
        if private_options and private_options.get('enabled'):
            try:
                adapter=self.multi.adapter('r18local',{**private_options,'_actor_names':names},client)
                with self.db.connect() as con:saved=con.execute("SELECT external_id FROM metadata_actor_identities WHERE actor_id=? AND source='r18local'",(actor['id'],)).fetchone()
                if saved:return adapter,ActorCredit(names[0],aliases=names,source='r18local',external_id=saved[0])
                result=adapter.actor_search(names[0]);matches=[a for a in result.get('actors',[]) if any(match_key(n) in keys for n in [a.name,*a.aliases])]
                actresses=[credit for credit in matches if credit.external_id.startswith('actress:')]
                if len(actresses)==1:matches=actresses
                if len(matches)==1:return adapter,matches[0]
                raise SourceError('ambiguous','私库没有唯一匹配的演员，请通过姓名或番号确认身份')
            except SourceError as error:
                if source_key=='r18local':raise
                errors.append('私人资料库：'+str(error))
        if config['sources'].get('avgood',{}).get('enabled',False) and 'avgood' in self.multi.adapters:
            adapter=self.multi.adapter('avgood',{**config['sources']['avgood'],'_actor_names':names},client)
            with self.db.connect() as con:saved=con.execute("SELECT external_id,profile_url FROM metadata_actor_identities WHERE actor_id=? AND source='avgood'",(actor['id'],)).fetchone()
            try:
                if saved:
                    adapter.actor_catalog(saved[0],names,1)
                    return adapter,ActorCredit(names[0],aliases=names,source='avgood',external_id=saved[0],profile_url=saved[1])
                credits=adapter.actor_search(names[0]).get('actors',[])
                matches=[a for a in credits if a.external_id and any(match_key(n) in keys for n in [a.name,*a.aliases])]
                if len(matches)==1:
                    credit=matches[0]
                    adapter.actor_catalog(credit.external_id,names,1)
                    with self.db.connect() as con:
                        owner=con.execute("SELECT actor_id FROM metadata_actor_identities WHERE source='avgood' AND external_id=?",(credit.external_id,)).fetchone()
                        if owner and owner[0]!=actor['id']:raise StudioError('AVGood 演员身份已属于其他档案，请先核对',409)
                        con.execute('INSERT INTO metadata_actor_identities VALUES(?,?,?,?,?) ON CONFLICT(source,external_id) DO UPDATE SET updated_at=excluded.updated_at',('avgood',credit.external_id,actor['id'],credit.profile_url,now()))
                    return adapter,credit
            except SourceError as error:errors.append('AVGood：'+str(error))
        if 'r18dev' in self.multi.adapters and config['sources'].get('r18dev',{}).get('enabled',False):
            adapter=self.multi.adapter('r18dev',config['sources']['r18dev'],client)
            with self.db.connect() as con:
                saved=con.execute("SELECT external_id FROM metadata_actor_identities WHERE actor_id=? AND source='r18dev'",(actor['id'],)).fetchone()
                seeds=[r[0] for r in con.execute('''SELECT w.code FROM works w JOIN actor_works aw ON w.code=aw.code WHERE aw.actor_id=?
                    ORDER BY CASE WHEN w.cast_count=1 THEN 0 ELSE 1 END,CASE WHEN w.release_date='' THEN 1 ELSE 0 END,w.release_date ASC LIMIT 5''',(actor['id'],))]
            if saved:return adapter,ActorCredit(names[0],source='r18dev',external_id=saved[0])
            credits={a.external_id:a for record in self.cached_records(actor) for a in record.actors if a.source=='r18dev' and a.external_id and any(match_key(n) in keys for n in [a.name,*a.aliases])}
            if len(credits)==1:
                credit=next(iter(credits.values()))
                return adapter,credit
            for code in seeds:
                try:
                    route=WorkRoute(self.multi,code)
                    evidence=route.r18()
                    provider=next((item for item in route.network(evidence,{'actors'}) if item['id']=='r18dev'),None)
                    if not provider:break
                    record=route.lookup(provider,evidence)
                    matches=[a for a in record.actors if any(match_key(n) in keys for n in [a.name,*a.aliases]) and a.external_id]
                    if len(matches)==1:
                        credit=matches[0]
                        with self.db.connect() as con:
                            owner=con.execute('SELECT actor_id FROM metadata_actor_identities WHERE source=? AND external_id=?',('r18dev',credit.external_id)).fetchone()
                            if owner and owner[0]!=actor['id']:raise StudioError('来源演员身份已绑定其他档案，请先核对，未合并',409)
                            con.execute('INSERT INTO metadata_actor_identities VALUES(?,?,?,?,?) ON CONFLICT(source,external_id) DO UPDATE SET updated_at=excluded.updated_at',('r18dev',credit.external_id,actor['id'],credit.profile_url,now()))
                        return adapter,credit
                except (SourceError,StudioError,OSError) as error:
                    errors.append('R18.dev '+code+'：'+str(error))
                    if getattr(error,'kind','') in {'restricted','rate_limited','network_error','timeout'}:break
        for key in config['priority']:
            if key not in {'javinfo','dmm'} or key not in self.multi.adapters or not config['sources'][key].get('enabled',True):continue
            adapter=self.multi.adapter(key,config['sources'][key],client)
            try:
                result=adapter.actor_search(names[0]);matches=[a for a in result.get('actors',[]) if any(match_key(n) in keys for n in [a.name,*a.aliases])]
                if len(matches)==1:return adapter,matches[0]
            except SourceError as error:errors.append(key+'：'+str(error))
        for key in config['priority']:
            if not key.startswith('custom:') or not config['sources'][key].get('enabled',True):continue
            try:
                adapter=self.multi.adapter(key,config['sources'][key],client)
                if 'actor_catalog' not in adapter.capabilities:continue
                with self.db.connect() as con:saved=con.execute('SELECT external_id,profile_url FROM metadata_actor_identities WHERE source=? AND actor_id=?',(key,actor['id'])).fetchone()
                if not saved and re.fullmatch(r'custom:actor-\d+',key):
                    with self.db.connect() as con:saved=con.execute('SELECT external_id,profile_url FROM actor_identities WHERE source_id=? AND actor_id=?',(int(key.rsplit('-',1)[1]),actor['id'])).fetchone()
                if saved:return adapter,ActorCredit(names[0],source=key,external_id=saved[0],profile_url=saved[1])
                matches=[a for a in adapter.actor_search(names[0]).get('actors',[]) if a.external_id and any(match_key(n) in keys for n in [a.name,*a.aliases])]
                if len(matches)!=1:raise SourceError('ambiguous','来源未返回唯一、同名或明确别名的演员身份')
                credit=matches[0]
                with self.db.connect() as con:
                    owner=con.execute('SELECT actor_id FROM metadata_actor_identities WHERE source=? AND external_id=?',(key,credit.external_id)).fetchone()
                    if owner and owner[0]!=actor['id']:raise StudioError('此来源演员身份已属于其他档案，未自动合并',409)
                    con.execute('INSERT INTO metadata_actor_identities VALUES(?,?,?,?,?) ON CONFLICT(source,external_id) DO UPDATE SET updated_at=excluded.updated_at',(key,credit.external_id,actor['id'],credit.profile_url,now()))
                return adapter,credit
            except SourceError as error:errors.append(key+'：'+str(error))
        raise StudioError('未能定位此来源的可靠演员作品目录。'+ '；'.join(errors[-4:]),502)
    def persist(self,actor_id,record,records=None):
        self.actor(actor_id)
        records=records or [record]
        p=self.multi.merge(record.code,records);p['records']=[item.public() for item in records]
        with self.db.maintenance_lock,self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            exists=con.execute('SELECT 1 FROM works WHERE code=?',(self.multi.storage_code(con,record.code),)).fetchone()
            self.multi.save_work(con,p)
            linked=con.execute('INSERT OR IGNORE INTO actor_works VALUES(?,?)',(actor_id,p['code'])).rowcount
            audit(con,'actor.works.sync',actor_id,after={'code':record.code,'source':record.source,'linked':linked})
        return int(not exists)
    def cover(self,code,force=False):return self.images.get(code,'cover',force,self.downloader)
    def replace_source_cover(self,code,url,source,downloader=None,replace_manual=False,upgrade_only=False):
        # 先取得并验证新图，网络失败时旧 URL、旧图片都不变。
        raw=(downloader or self.downloader).fetch(url,source.get('url',''))
        if len(raw)>15*1024*1024:raise ImageError('图片超过 15 MB')
        with Image.open(io.BytesIO(raw)) as image:
            if image.width*image.height>30_000_000:raise ImageError('图片尺寸过大')
            if image.format not in {'JPEG','PNG','WEBP','GIF','AVIF'}:raise ImageError('返回内容不是支持的封面图片')
            size=image.size;mime=Image.MIME.get(image.format,'image/jpeg');image.verify()
        with Image.open(io.BytesIO(raw)) as image:image.load()
        from .cover_quality import acceptable
        from uuid import uuid4
        with self.images._key_lock(code+':cover'):
            if not acceptable(size,self.images.quality(code),upgrade_only):raise ImageError('新图片分辨率未提高，已保留更清晰的现有封面')
            key=hashlib.sha256(('original:cover:'+url).encode()).hexdigest();path=self.images.directory/(key+'.img');temporary=path.with_suffix('.'+uuid4().hex+'.part')
            try:
                with self.db.connect() as con:
                    row=con.execute('SELECT metadata_overrides FROM works WHERE code=?',(code,)).fetchone()
                    if row is None:raise ImageError('作品已被删除，未写入封面')
                    overrides=json.loads(row[0] or '{}')
                    if {'cover_url','large_cover_url'}.intersection(overrides) and not replace_manual:raise ImageError('此作品已手动指定封面，未替换')
                    temporary.write_bytes(raw);temporary.replace(path)
                    if replace_manual:
                        overrides.pop('cover_url',None);overrides.pop('large_cover_url',None)
                        con.execute('UPDATE works SET metadata_overrides=? WHERE code=?',(json.dumps(overrides,ensure_ascii=False),code))
                    con.execute('UPDATE works SET cover_url=?,large_cover_url=? WHERE code=?',(url,url,code))
                    con.execute('INSERT INTO source_observations VALUES(?,?,?,?,?,?,?) ON CONFLICT(code,field,source,source_url) DO UPDATE SET value_json=excluded.value_json,fetched_at=excluded.fetched_at,selected=excluded.selected',(code,'cover_url',source.get('source','r18dev'),source.get('url',url),dumps(url),now(),1))
                    self.db.save_image(code,'cover',url,url,key,mime,connection=con)
            finally:temporary.unlink(missing_ok=True)
            return path,mime
    async def collect(self,ctx,args):
        actor=self.actor(args['actor_id']);self.backups.snapshot('before-actor-work-sync')
        config=self.multi.work_catalog_configuration();names=self.names(actor);keys={match_key(n) for n in names}
        new=processed=skipped=failed=unnumbered=0;changed=set();cover_pending=set();reports=[];limited=False
        maximum=args.get('max_items');deep=args.get('mode')=='deep';successful=0
        for source_key in config['priority']:
            options=config['sources'][source_key]
            if not options.get('enabled',True):continue
            if source_key not in self.multi.adapters and not source_key.startswith('custom:'):continue
            try:
                candidate=self.multi.adapter(source_key,options,self.multi.http(config))
                if not (hasattr(candidate,'actor_catalog') or 'actor_works' in getattr(candidate,'capabilities',set())):continue
                await ctx.checkpoint();ctx.progress(message='正在核对来源演员身份：'+options.get('name',source_key),source=source_key)
                adapter,credit=await asyncio.to_thread(self.resolve,actor,source_key)
            except (SourceError,StudioError) as error:
                reports.append({'source':source_key,'state':'unavailable','message':str(error)})
                if len(ctx.data['errors'])<30:ctx.data['errors'].append(source_key+'：'+str(error))
                continue
            seen=set();page=1;source_codes=set();source_new=source_synced=0;source_error='';last_more=False
            while page<=min(1000,self.settings.get().max_pages):
                await ctx.checkpoint();self.actor(actor['id']);ctx.progress(message=f'{options.get("name",source_key)} · 第 {page} 页，正在比对并补齐缺失作品',page=page,source=source_key)
                try:
                    result=await asyncio.to_thread(adapter.actor_catalog,credit.external_id,names,page) if hasattr(adapter,'actor_catalog') else await asyncio.to_thread(adapter.search,credit.name,page,credit)
                except (SourceError,StudioError) as error:
                    source_error=str(error);failed+=1
                    if len(ctx.data['errors'])<30:ctx.data['errors'].append(source_key+'：'+str(error))
                    break
                rows=result.get('items',result.get('records',[]));last_more=bool(result.get('has_more'))
                if not rows:break
                fresh_page=False
                for row in rows:
                    await ctx.checkpoint();self.actor(actor['id'])
                    try:code=query_code(row.get('dvd_id') or row.get('code') or '') if isinstance(row,dict) else query_code(row.code)
                    except ValueError:unnumbered+=1;continue
                    if code in seen:continue
                    fresh_page=True;seen.add(code);source_codes.add(code)
                    with self.db.connect() as con:
                        old=con.execute('SELECT is_detail_fetched FROM works WHERE code=?',(code,)).fetchone()
                        own=con.execute('SELECT is_detail_fetched FROM work_sources WHERE code=? AND source=?',(code,source_key)).fetchone()
                        linked=con.execute('SELECT 1 FROM actor_works WHERE actor_id=? AND code=?',(actor['id'],code)).fetchone()
                    if not deep and old and old[0] and own and own[0] and linked and self.images.cached(code):skipped+=1;continue
                    if maximum and processed>=maximum:limited=True;break
                    processed+=1;ctx.progress(processed+skipped+unnumbered,None,'正在合并详情与封面：'+code,page=page,new_count=new)
                    try:
                        records=[]
                        async for candidate in WorkRoute(self.multi,code).records_for(ctx,{'actors','title','genres','cover_url','release_date','description'}):
                            matched=any((a.source==credit.source and a.external_id and a.external_id==credit.external_id) or any(match_key(n) in keys for n in [a.name,*a.aliases]) for a in candidate.actors)
                            if matched or not candidate.actors:records.append(candidate)
                            if matched and candidate.complete():break
                        record=next((candidate for candidate in records if candidate.actors),None)
                        if not record:raise SourceError('mismatch','未取得与目标演员匹配的作品详情')
                        added=await asyncio.to_thread(self.persist,actor['id'],record,records);new+=added;source_new+=added;changed.add(code);source_synced+=1
                        if not self.images.cached(code):
                            try:
                                try:await asyncio.to_thread(self.cover,code)
                                except ImageError:
                                    work=self.db.image_work(code)
                                    if not work or not record.cover_url or record.cover_url in {work['cover_url'],work['large_cover_url']}:raise
                                    await asyncio.to_thread(self.replace_source_cover,code,record.cover_url,{'source':source_key,'url':record.source_url})
                                cover_pending.discard(code)
                            except (ImageError,SourceError,OSError,ValueError):cover_pending.add(code)
                    except (SourceError,StudioError,OSError,ValueError) as error:
                        failed+=1
                        if len(ctx.data['errors'])<30:ctx.data['errors'].append(source_key+' '+code+'：'+str(error))
                        if isinstance(error,SourceError) and error.kind in {'restricted','rate_limited'}:source_error=str(error);break
                if limited or source_error or not last_more or not fresh_page:break
                page+=1
            truncated=page>=min(1000,self.settings.get().max_pages) and last_more
            if truncated:source_error='目录达到页数上限，仍有后续页面'
            if not source_error:successful+=1
            reports.append({'source':source_key,'state':'partial' if source_error else 'completed','catalog_count':len(source_codes),'new_count':source_new,'synced':source_synced,'pages':page,'message':source_error})
            if limited:break
        if not reports:raise StudioError('没有启用支持演员作品目录的资料源，请在公开数据源设置中添加真实目录查询模板',502)
        if not successful and not changed and not skipped:raise StudioError('所有演员目录来源均未能获取可靠资料。'+'；'.join(r.get('message','') for r in reports),502)
        if changed:self.multi.catalog.refresh_text(list(changed))
        cover_pending={code for code in cover_pending if not self.images.cached(code)}
        partial=bool(failed or limited or cover_pending or any(r['state']!='completed' for r in reports))
        message=f'已按顺序检查 {len(reports)} 个目录来源，新增 {new} 部，合并同步 {len(changed)} 部，跳过已完整来源记录 {skipped} 条，详情失败 {failed} 条，封面待补齐 {len(cover_pending)} 部。'
        ctx.progress(processed+skipped+unnumbered,message=message,new_count=new)
        return {'actor_id':actor['id'],'state':'partial' if partial else 'completed','message':message,'new_count':new,'synced':len(changed),'skipped':skipped,'failed':failed,'cover_failed':len(cover_pending),'unnumbered':unnumbered,'limited':limited,'sources':reports}
    def require_cover_code(self,code):
        try:return self.multi.catalog.require_code(code)
        except StudioError as error:
            if error.status!=404:raise
            try:normalized=query_code(code)
            except ValueError:raise error from None
            with self.db.connect() as con:stored=self.multi.storage_code(con,normalized)
            return self.multi.catalog.require_code(stored)

    async def refresh_cover(self,ctx,args):
        code=self.require_cover_code(args['code'])
        self.backups.snapshot('before-work-cover-refresh')
        ctx.progress(0,1,'正在查询此作品的可用封面：'+code,phase='封面下载与验证')
        try:result=await self.cover_resolver.resolve(ctx,code,refresh=True,upgrade_only=bool(args.get('quality_only')))
        except (ImageError,SourceError,OSError,ValueError) as error:raise StudioError(str(error)) from None
        changed=not result.get('cached',False)
        message=result.get('message') or ('此作品封面已更新。' if changed else '当前封面已保留。')
        with self.db.connect() as con:audit(con,'work.cover.refresh',code,after={'changed':changed,'sources':result.get('attempted_sources',[])})
        ctx.progress(1,1,message)
        return {**result,'code':code,'changed':changed,'message':message}

    async def covers(self,ctx,args):
        actor=self.actor(args['actor_id'])
        with self.db.connect() as con:codes=[r[0] for r in con.execute('SELECT code FROM identity_works WHERE actor_id=? ORDER BY code',(actor['id'],))]
        candidates=[code for code in codes if self.images.quality(code)['needs_upgrade']]
        if args.get('max_items'):candidates=candidates[:args['max_items']]
        ok=failed=unchanged=0
        for i,code in enumerate(candidates):
            await ctx.checkpoint();self.actor(actor['id']);ctx.progress(i,len(candidates),'正在补齐封面：'+code)
            try:
                result=await self.cover_resolver.resolve(ctx,code,upgrade_only=True)
                if result.get('changed',not result.get('cached')):ok+=1
                else:unchanged+=1
            except (ImageError,SourceError,OSError,ValueError) as error:
                failed+=1
                if len(ctx.data['errors'])<20:ctx.data['errors'].append(code+'：'+str(error))
            ctx.progress(i+1,len(candidates))
        return {'actor_id':actor['id'],'state':'partial' if failed else 'completed','downloaded':ok,'unchanged':unchanged,'failed':failed,'message':f'已补齐或升级 {ok} 张封面，{unchanged} 张未找到更清晰原图，{failed} 张来源不可用；原图片和作品保留。'}
