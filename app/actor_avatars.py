"""只读取已绑定演员主页的职业头像，不将作品封面当作演员照片。"""
from __future__ import annotations
import asyncio,hashlib,io,json,re,time
from urllib.parse import urljoin,urlsplit,quote
from uuid import uuid4
from pathlib import Path
from bs4 import BeautifulSoup
from PIL import Image
from .actor_center import parse_people
from .metadata import MetadataError,public_url,PublicFetcher
from .studio_common import StudioError,audit,dumps
from .database import now
from .language import match_key
from . import actor_identity

_NOT_PORTRAIT=re.compile(r'placeholder|no[-_]?image|no[-_]?avatar|nowprinting|default[-_]?avatar|/(?:digital/video|sample|jacket|covers?)/',re.I)

def portrait_size(raw,min_side=0):
    if len(raw)>8*1024*1024:raise StudioError('头像图片超过 8 MB')
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.width*image.height>20_000_000:raise StudioError('头像尺寸过大')
            if image.format not in {'JPEG','PNG','WEBP','GIF','AVIF'}:raise StudioError('头像图片格式不受支持')
            size=image.size;image.verify()
        with Image.open(io.BytesIO(raw)) as image:image.load()
    except (OSError,SyntaxError,Image.DecompressionBombError):
        raise StudioError('头像未能完整解码，未保存验证页或损坏文件') from None
    if min(size)<min_side:raise StudioError('头像分辨率过低（%d × %d）'%size)
    return size

def wikipedia_portrait(raw,url,aliases):
    soup=BeautifulSoup(raw,'html.parser');heading=soup.select_one('#firstHeading')
    title=heading.get_text(' ',strip=True) if heading else ''
    from .language import clean_actor_name
    title=clean_actor_name(title)
    if not title or match_key(title) not in {match_key(n) for n in aliases if n}:raise StudioError('百科人物艺名不一致，未自动使用此头像')
    lead=''.join(p.get_text('',strip=True) for p in soup.select('.mw-parser-output p')[:8])[:10000]
    if not re.search(r'AV\s*女[優优]|成人影片|adult[- ]film actress|pornographic actress',lead,re.I):raise StudioError('百科页面的公开职业身份未能核对，未自动使用头像')
    image=None
    for candidate in soup.select('.infobox img'):
        src=candidate.get('src','')
        if re.search(r'Flag_of|[._/]icon|No_image|Noimage|Replace_this|Question_book|Ambox|Wiki[-_]letter',src,re.I):continue
        try:width=int(candidate.get('width','0'))
        except ValueError:width=0
        if width>=120:image=candidate;break
    if image is None:raise StudioError('该百科职业页面没有可靠的人物照片')
    image_url=image.get('src','')
    for entry in image.get('srcset','').split(', '):
        if entry.rstrip().endswith(' 2x'):image_url=entry.rsplit(' ',1)[0]
    image_url=public_url(urljoin(url,image_url))
    if not urlsplit(image_url).hostname.endswith('.wikimedia.org'):raise StudioError('百科图片不是可核对的 Wikimedia 文件来源')
    anchor=image.find_parent('a',href=True);attribution=urljoin(url,anchor['href']) if anchor else url
    return {'image_url':image_url,'attribution_url':attribution,'name':title}

def wikimedia_original(raw,url):
    soup=BeautifulSoup(raw,'html.parser');original=soup.select_one('.fullMedia a.internal[href]')
    if not original:raise StudioError('文件页面没有提供可确认的原始头像链接')
    target=public_url(urljoin(url,original['href']))
    if urlsplit(target).hostname!='upload.wikimedia.org' or not urlsplit(target).path.startswith('/wikipedia/commons/') or '/archive/' in urlsplit(target).path:raise StudioError('头像原文件不是可核对的 Commons 当前文件')
    license_node=soup.select_one('.licensetpl_short');author=soup.select_one('#fileinfotpl_aut')
    credit=author.find_next_sibling('td').get_text(' ',strip=True) if author and author.find_next_sibling('td') else ''
    if not credit:
        for row in soup.select('.fileinfotpl-type-information tr,table.fileinfotpl tr'):
            cells=row.select('td')
            if len(cells)>=2 and cells[0].get_text(' ',strip=True).lower() in {'author','作者','撮影者'}:credit=cells[1].get_text(' ',strip=True);break
    if not license_node:raise StudioError('文件页面缺少可确认的公开使用许可，未自动下载')
    return {'image_url':target,'license':license_node.get_text(' ',strip=True)[:300],'credit':credit[:1000]}

def portrait_url(raw,url,adapter='',kind='html',mapping=None,items_path=''):
    people=parse_people(raw,url,'',kind,mapping,items_path)
    if len(people)==1 and people[0].get('avatar_url'):return people[0]['avatar_url']
    if len(people)>1:raise StudioError('该地址含有多位人物，不能确定头像归属，请绑定单人资料页')
    if kind!='html':raise StudioError('公开资料没有提供演员头像')
    soup=BeautifulSoup(raw,'html.parser')
    selectors={'javbus':'.star-box .photo-frame img, .star-box .avatar img, .star-box img',
               'javdb':'.actor-section .actor-avatar img, .actor-info .avatar img, .actor-avatar img, .actor-profile img.avatar, .actor-section img.avatar'}
    image=soup.select_one(selectors[adapter]) if adapter in selectors else None
    if not image:
        for anchor in soup.select('a.avatar-box[href]'):
            if urlsplit(urljoin(url,anchor['href'])).path.rstrip('/')==urlsplit(url).path.rstrip('/'):
                image=anchor.select_one('img');break
    if not image:
        meta=soup.select_one('meta[property="og:type"]')
        if meta and str(meta.get('content','')).lower() in {'profile','person'}:
            image=soup.select_one('meta[property="og:image"]')
    value=(image.get('data-src') or image.get('data-original') or image.get('src') or image.get('content')) if image else ''
    if not value or re.search(r'placeholder|no[-_]?image|no[-_]?avatar|nowprinting|default[-_]?avatar',value,re.I):raise StudioError('演员主页未提供可确认的职业头像，未使用作品封面替代')
    try:return public_url(urljoin(url,value))
    except MetadataError as error:raise StudioError(str(error)) from None

class ActorAvatars:
    def __init__(self,db,actors):
        from .gfriends import Gfriends
        self.db=db;self.actors=actors;self.fetcher=None;self.cooldowns={}
        fetcher=actors.metadata.fetcher
        self.gfriends=Gfriends(db,actors.settings,None if isinstance(fetcher,PublicFetcher) else fetcher.fetch)

    async def check_gfriends(self,ctx,args):
        await ctx.checkpoint()
        ctx.progress(0,1,'正在检测 Gfriends 头像索引')
        await asyncio.to_thread(self.gfriends.index,True)
        state=await asyncio.to_thread(self.gfriends.status)
        ctx.progress(1,1,state['message'])
        return state

    def gfriends_matches(self, actor_id, originals, errors, limit=6):
        from .gfriends import match_portraits,portrait_key
        from .language import seed_for
        index = self.gfriends.index()
        if not index:
            status = self.gfriends.status()
            errors.append('Gfriends：' + (status['message'] if status['enabled'] else '来源已停用'))
            return []
        owners = {}
        with self.db.connect() as con:
            for identity, *names in con.execute("""SELECT n.actor_id,n.name,n.name_zh,n.name_ja,n.stage_name,n.alias
                FROM identity_names n JOIN actors a ON a.id=n.actor_id WHERE a.deleted_at IS NULL"""):
                for name in names:
                    if name:
                        owners.setdefault(portrait_key(name), set()).add(identity)
        names = [name for raw in originals for name in
                 [raw.get('name_ja'),raw.get('stage_name'),raw.get('name'),raw.get('name_zh'),*raw.get('aliases',[])]]
        for name in list(names):
            seed=seed_for(name) if name else None
            if not seed:continue
            aliases=seed['aliases']
            linked=set().union(*(owners.get(portrait_key(alias),set()) for alias in aliases))
            if linked=={actor_id}:
                for alias in aliases:owners.setdefault(portrait_key(alias),set()).add(actor_id)
                names.extend(aliases)
        keys={portrait_key(name) for name in names if name}
        result=match_portraits(index,names,owners,actor_id,limit=limit)
        hits=keys.intersection(index)
        if not result:
            errors.append('Gfriends：'+('命中名称存在身份冲突，未自动选图' if hits else '索引没有匹配的艺名或已确认别名'))
        __import__('logging').getLogger('av.online').info(
            'Gfriends actor=%s checked_names=%s matched_keys=%s candidates=%s outcome=%s',
            actor_id,len(keys),len(hits),len(result),'matched' if result else errors[-1])
        return result
    async def download(self,url):
        if not isinstance(self.actors.metadata.fetcher,PublicFetcher):return await self.actors.download(url)
        host=urlsplit(url).hostname
        if self.cooldowns.get(host,0)>time.monotonic():raise StudioError('此头像来源正在限流，已暂停访问；请稍后手动重试',429)
        proxy=self.actors.settings.get().proxy
        if not self.fetcher or self.fetcher.proxy!=proxy:self.fetcher=PublicFetcher(interval=2,proxy=proxy,proxy_hosts=('avgood.com','dmm.co.jp','dmm.com','wikipedia.org','wikimedia.org'))
        try:
            await asyncio.to_thread(self.fetcher.allowed,url)
            return await asyncio.to_thread(self.fetcher.fetch,url,8*1024*1024)
        except MetadataError as error:
            if error.status==429:self.cooldowns[host]=time.monotonic()+60
            raise StudioError(str(error),error.status) from None
    def status(self,actor_id):
        with self.db.connect() as con:row=con.execute('SELECT value FROM studio_settings WHERE key=?',('actor-avatar:'+str(actor_id),)).fetchone()
        return json.loads(row[0]) if row else {'state':'missing','message':'尚未获取头像'}
    def save_status(self,actor_id,**values):
        values={**self.status(actor_id),**values,'checked_at':now()}
        with self.db.connect() as con:con.execute('INSERT INTO studio_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('actor-avatar:'+str(actor_id),dumps(values)))
        return values
    def cached(self,actor):
        key=actor.get('avatar_key') or ''
        return bool(re.fullmatch('[a-f0-9]{64}',key) and (self.db.data_dir/'images'/(key+'.img')).is_file())
    def inspect(self,actor):
        if not self.cached(actor):return 'missing_file' if actor.get('avatar_key') else 'uncached_link' if actor.get('avatar_url') else 'missing'
        path=self.db.data_dir/'images'/(actor['avatar_key']+'.img')
        try:
            if path.stat().st_size>8*1024*1024:return 'invalid_image'
            portrait_size(path.read_bytes())
        except (OSError,StudioError):return 'invalid_image'
        return 'cached'
    async def cache(self,actor_id,image_url,source_url='',source_name='',raw=None,attribution_url='',credit='',license='',expected_key=None):
        if raw is None:raw,_,_=await self.download(image_url)
        portrait_size(raw)
        key=hashlib.sha256(b'actor:'+raw).hexdigest();folder=self.db.data_dir/'images';folder.mkdir(exist_ok=True)
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            if expected_key is not None:
                current=con.execute('SELECT avatar_key FROM actor_profiles WHERE actor_id=?',(actor_id,)).fetchone()
                if (current[0] if current else '')!=expected_key:return {'state':'cached','message':'头像已由其他操作更新'}
            temporary=folder/(key+'.'+uuid4().hex+'.part')
            try:temporary.write_bytes(raw);temporary.replace(folder/(key+'.img'))
            finally:temporary.unlink(missing_ok=True)
            con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) VALUES(?)',(actor_id,))
            con.execute('UPDATE actor_profiles SET avatar_key=?,avatar_url=? WHERE actor_id=?',(key,image_url,actor_id))
            audit(con,'actor.avatar',actor_id,None,{'source_url':source_url,'source_name':source_name,'key':key})
        return self.save_status(actor_id,state='complete',message='头像已缓存',source_url=source_url,source_name=source_name,image_url=image_url,attribution_url=attribution_url,credit=credit,license=license)
    def candidates(self,actor):
        candidates=[]
        if actor.get('avatar_url'):candidates.append({'image_url':actor['avatar_url'],'url':actor.get('source_url',''),'name':actor.get('source_name','已确认头像')})
        for identity in actor['sources']:
            source=next((s for s in self.actors.sources() if s['id']==identity['source_id'] and s['enabled'] and s['permitted']),None)
            if source and source['adapter']!='javbus':candidates.append({'url':identity['profile_url'],'name':source['name'],**{k:source[k] for k in ('adapter','kind','profile_map','items_path')}})
        cfg=self.actors.settings.get()
        for legacy in actor['legacy_sources']:
            adapter=legacy['source'];url=legacy['profile_url']
            if adapter!='javdb' or urlsplit(url).netloc!=urlsplit(cfg.base_url(adapter)).netloc:continue
            if isinstance(self.actors.metadata.fetcher,PublicFetcher):continue
            # 已经由旧流程确认并绑定的稳定演员主页，可按公开规则读取头像，不扩散到作品目录。
            pattern=r'/(?:uncensored/)?star/[^/]+/?$' if adapter=='javbus' else r'/actors/[^/]+/?$'
            if re.fullmatch(pattern,urlsplit(url).path):candidates.append({'url':url,'name':adapter,'adapter':adapter,'kind':'html'})
        return candidates
    async def public_credits(self,ctx,actor,config,errors,strict=False):
        """Resolve verified aliases, then try actor search and bounded work fallbacks.

        Alias expansion requires an exact existing name/ID from the source. Never
        translate a name and assume it identifies the same person.
        """
        multi=getattr(self.actors,'multi_source',None)
        if not multi:return
        names=list(dict.fromkeys(n for n in [actor.get('name_ja'),actor.get('stage_name'),actor.get('name'),actor.get('name_zh'),*actor.get('aliases',[])] if n))
        with self.db.connect() as con:
            seeds=[r[0] for r in con.execute('SELECT code FROM actor_works WHERE actor_id=? ORDER BY code LIMIT 2',(actor['id'],))]
            basis=con.execute('SELECT value FROM studio_settings WHERE key=?',('actor-basis:'+str(actor['id']),)).fetchone()
            if basis:
                try:
                    value=json.loads(basis[0])
                    if isinstance(value,str):seeds=list(dict.fromkeys([value,*seeds]))[:2]
                except ValueError:pass
            known={};owners={};name_owners={}
            for source,external in con.execute('SELECT source,external_id FROM metadata_actor_identities WHERE actor_id=?',(actor['id'],)):known.setdefault(source,set()).add(external)
            if strict:
                root=actor_identity.primary(con,actor['id'])
                for key,external,owner in con.execute("""SELECT p.source,p.external_id,m.actor_id FROM metadata_actor_identities p
                    JOIN actor_identity_map m ON m.member_id=p.actor_id"""):
                    owners[key,external]=owner
                for owner,*values in con.execute("""SELECT n.* FROM identity_names n JOIN actors a ON a.id=n.actor_id WHERE a.deleted_at IS NULL"""):
                    for value in values:
                        if value:name_owners.setdefault(match_key(value),set()).add(owner)
        client=multi.http(config);retry=[]
        # Keep configured order; revisit a failed name search only if a later
        # verified source actually discovers an additional alias.
        queue=[(key,False) for key in config['priority']]
        while queue or retry:
            if not queue:
                queue=[(key,True) for key,old_names in retry if set(names)-old_names];retry=[]
                if not queue:break
            key,repeated=queue.pop(0);options=config['sources'][key]
            if not options.get('enabled',True):continue
            await ctx.checkpoint()
            label=options.get('name',key);keys={match_key(n) for n in names};matched=False
            try:
                adapter=multi.adapter(key,{**options,'_actor_names':names},client);credits=[]
                capabilities=getattr(adapter,'capabilities',set())
                if strict and 'actor' not in capabilities and key not in {'r18dev'}:continue
                if strict and known.get(key) and hasattr(adapter,'actor_by_id'):
                    for external in sorted(known[key]):
                        credit=await asyncio.to_thread(adapter.actor_by_id,external)
                        if credit and credit.avatar_url:yield credit,label,key
                    # A confirmed binding disambiguates this source from its name search.
                    continue
                if 'actor' in capabilities and hasattr(adapter,'actor_search'):
                    try:
                        result=await asyncio.to_thread(adapter.actor_search,names[0]);credits=result.get('actors',[])
                        errors.extend(label+'：'+str(w)[:400] for w in result.get('warnings',[])[:3])
                    except Exception as error:
                        from .metasources.base import SourceError
                        if not isinstance(error,SourceError):raise
                        if error.kind not in {'actor_not_found','not_found','unsupported','parse_error'}:raise
                        errors.append(label+'：'+str(error)[:400])
                # A source can support name search but return no usable photo.
                # In that case the same actor's already bound work is legitimate evidence.
                if 'code' in capabilities and not any(a.avatar_url and any(match_key(n) in keys for n in [a.name,*a.aliases]) for a in credits):
                    for code in seeds:
                        await ctx.checkpoint()
                        try:
                            record=await asyncio.to_thread(adapter.lookup,code)
                            from .metasources.identity import same_code
                            if not same_code(record.code,code):continue
                            credits.extend(record.actors)
                        except Exception as error:
                            from .metasources.base import SourceError
                            if not isinstance(error,SourceError):raise
                            if error.kind in {'restricted','rate_limited','cooldown','timeout','network_error'}:raise
                            continue
                        if any(a.avatar_url and any(match_key(n) in keys for n in [a.name,*a.aliases]) for a in record.actors):break
                def allowed(a):
                    if not strict:
                        return any(match_key(n) in keys for n in [a.name,*a.aliases]) and not (known.get(key) and a.external_id and a.external_id not in known[key])
                    if known.get(key):return a.external_id in known[key]
                    owner=owners.get((key,a.external_id))
                    if owner is not None:return owner==root
                    matches=keys.intersection(match_key(n) for n in [a.name,*a.aliases] if n)
                    return any(name_owners.get(n)=={root} for n in matches)
                eligible=[a for a in credits if allowed(a)]
                identities={a.external_id or a.profile_url for a in eligible if a.external_id or a.profile_url}
                if not known.get(key) and len(identities)>1:
                    errors.append(label+'：存在多个同名人物标识，无法确认头像归属，未自动采用')
                    continue
                for credit in eligible:
                    if not strict:
                        for name in [credit.name,*credit.aliases]:
                            if name and name not in names:names.append(name)
                    matched=True
                    if credit.avatar_url:yield credit,label,key
                if not matched and not repeated:retry.append((key,set(names)))
            except (StudioError,MetadataError) as error:errors.append(label+'：'+str(error)[:400])
            except Exception as error:
                from .metasources.base import SourceError
                from .task_hub import TaskCancelled
                if isinstance(error,TaskCancelled):raise
                if isinstance(error,SourceError):errors.append(label+'：'+str(error)[:400])
                else:
                    __import__('logging').getLogger('av.online').exception('Portrait source parser failed source=%s actor_id=%s',key,actor['id'])
                    errors.append(label+'：头像解析异常（'+type(error).__name__+'），已尝试其他来源')
    async def fetch(self,ctx,actor_id,force=False):
        actor=self.actors.get(actor_id)
        if actor.get('deleted_at'):raise StudioError('演员已在回收站，请先恢复')
        if self.inspect(actor)=='cached' and not force:return {'actor_id':actor_id,'name':actor['display_name'],'state':'cached'}
        errors=[]
        from .gfriends import REPOSITORY
        with self.db.connect() as con:
            root=actor_identity.primary(con,actor_id);members=actor_identity.members(con,root)
            display=actor_identity.display(con,root)
        target=display['portrait_id'] if display else root
        originals=[self.actors.get(member,raw=True) for member in members]
        selected=next(item for item in originals if item['id']==target)
        current_size=None
        if self.inspect(selected)=='cached':
            current_size=portrait_size((self.db.data_dir/'images'/(selected['avatar_key']+'.img')).read_bytes())
        async def save(url,page,label,raw=None,**provenance):
            if raw is None:raw,_,_=await self.download(url)
            size=await asyncio.to_thread(portrait_size,raw)
            if current_size and (min(size)<min(current_size) or size[0]*size[1]<current_size[0]*current_size[1]):
                raise StudioError('候选分辨率较低，已保留当前头像')
            return await self.cache(target,url,page,label,raw=raw,**provenance)
        for photo in await asyncio.to_thread(self.gfriends_matches,root,originals,errors):
            try:
                await ctx.checkpoint()
                url,(raw,_,_)=await asyncio.to_thread(self.gfriends.photo,photo)
                width,height=await asyncio.to_thread(portrait_size,raw,120)
                if max(width,height)/min(width,height)>1.9:raise StudioError('图片比例无法确认为人物头像')
                status=await save(url,REPOSITORY,'Gfriends',raw=raw)
                return {'actor_id':actor_id,'name':actor['display_name'],**status}
            except (MetadataError,StudioError,OSError) as error:
                errors.append('Gfriends / '+photo.folder+'：'+str(error))
        multi=getattr(self.actors,'multi_source',None)
        for candidate in self.candidates(actor):
            await ctx.checkpoint()
            try:
                image_url=candidate.get('image_url')
                if not image_url:
                    raw,headers,final=await self.download(candidate['url'])
                    image_url=portrait_url(self.actors.metadata.decode(raw,headers),final,candidate.get('adapter',''),candidate.get('kind','html'),candidate.get('profile_map'),candidate.get('items_path',''))
                await ctx.checkpoint();status=await save(image_url,candidate.get('url',''),candidate['name'])
                return {'actor_id':actor_id,'name':actor['display_name'],**status}
            except (StudioError,MetadataError) as error:errors.append(candidate['name']+'：'+str(error))
        if multi and isinstance(self.actors.metadata.fetcher,PublicFetcher):
            async for credit,label,key in self.public_credits(ctx,actor,multi.catalog_configuration(),errors):
                try:
                    await ctx.checkpoint();status=await save(credit.avatar_url,credit.profile_url,label,attribution_url=credit.avatar_attribution_url,credit=credit.avatar_credit,license=credit.avatar_license)
                    return {'actor_id':actor_id,'name':actor['display_name'],**status}
                except (StudioError,MetadataError) as error:errors.append(label+'：'+str(error))
        # 公开百科作为头像来源回退：核对完整艺名与公开职业身份，不进行同名人物合并。
        names=list(dict.fromkeys(n for n in [actor.get('name_ja'),actor.get('name_zh'),actor.get('stage_name'),actor.get('name')] if n))[:2]
        aliases=[*names,*actor.get('aliases',[])]
        for name in names:
            await ctx.checkpoint();url='https://ja.wikipedia.org/wiki/'+quote(name,safe='')
            try:
                raw,headers,final=await self.download(url)
                portrait=wikipedia_portrait(self.actors.metadata.decode(raw,headers),final,aliases)
                # 从实际文件页读取原始链接及许可；不改写缩略图 URL，也不绕过 CDN 的规则。
                await ctx.checkpoint();file_raw,file_headers,file_url=await self.download(portrait['attribution_url'])
                original=wikimedia_original(self.actors.metadata.decode(file_raw,file_headers),file_url)
                await ctx.checkpoint();status=await save(original['image_url'],final,'Wikipedia 公开职业资料',attribution_url=file_url,credit=original['credit'],license=original['license'])
                return {'actor_id':actor_id,'name':actor['display_name'],**status}
            except (StudioError,MetadataError) as error:
                errors.append('公开百科：'+str(error))
                if error.status==429:break
        message='；'.join(errors) if errors else '没有可用的已绑定公开演员主页，请先绑定职业资料来源或上传头像'
        self.save_status(target,state='failed',message=message)
        return {'actor_id':actor_id,'name':actor['display_name'],'state':'failed','message':message,'previous_avatar_kept':self.cached(actor)}

    async def fill_group(self,ctx,actor_id):
        with self.db.connect() as con:
            group=actor_identity.members(con,actor_id)
            display=actor_identity.display(con,actor_id)
        preferred=display['portrait_id'] if display else actor_id
        actor=self.actors.get(actor_id)
        if actor.get('deleted_at'):raise StudioError('演员已在回收站，请先恢复')
        originals=[self.actors.get(i,raw=True) for i in dict.fromkeys([preferred,*group])]
        before=await asyncio.to_thread(self.inspect,originals[0])
        result={'actor_id':actor_id,'name':actor['display_name'],'prior_state':before}
        if before=='cached':return {**result,'state':'cached'}
        target=preferred
        async def save(image_url,source_url,label,**info):
            # Recheck immediately before saving so manual uploads made while lookup ran are preserved.
            with self.db.maintenance_lock:
                with self.db.connect() as con:
                    active=actor_identity.display(con,actor_id)
                    latest=active['portrait_id'] if active else actor_id
                    if latest!=target or actor_identity.members(con,actor_id)!=group:
                        raise StudioError('演员身份或指定头像已变化，请重新扫描',409)
                if self.inspect(self.actors.get(target,raw=True))=='cached':
                    return {**result,'state':'cached'}
                status=await self.cache(target,image_url,source_url,label,expected_key=originals[0].get('avatar_key') or '',**info)
            return {**result,**status}
        for raw in originals[1:]:
            if await asyncio.to_thread(self.inspect,raw)=='cached':
                # Reuse a confirmed member's local photo and keep their original profile intact.
                data=(self.db.data_dir/'images'/(raw['avatar_key']+'.img')).read_bytes()
                provenance=self.status(raw['id'])
                return await save(raw.get('avatar_url',''),provenance.get('source_url',''),'融合艺名的已验证本地头像',
                    raw=data,attribution_url=provenance.get('attribution_url',''),credit=provenance.get('credit',''),license=provenance.get('license',''))

        multi=getattr(self.actors,'multi_source',None)
        config=multi.catalog_configuration() if multi else None
        errors=[];seen=set();best=None
        async def consider(url,page,label,photo=None,**metadata):
            nonlocal best
            if not url or url in seen:return False
            seen.add(url)
            if _NOT_PORTRAIT.search(urlsplit(url).path):
                errors.append(label+'：地址指向作品图片或占位图');return False
            try:
                await ctx.checkpoint()
                if photo:
                    url,(data,_,final)=await asyncio.to_thread(self.gfriends.photo,photo)
                else:
                    data,_,final=await self.download(url)
                if _NOT_PORTRAIT.search(urlsplit(final).path):raise StudioError('图片重定向到作品或占位地址')
                width,height=await asyncio.to_thread(portrait_size,data,120)
                aspect=max(width,height)/min(width,height)
                if aspect>1.9:raise StudioError('图片比例无法确认为人物头像')
                quality=(min(width,height),width*height)
                if best is None or quality>best[0]:best=(quality,url,page,label,data,metadata)
                return quality[0]>=420
            except (StudioError,MetadataError) as error:
                errors.append(label+'：'+str(error));return False

        from .gfriends import CDN, REPOSITORY
        for photo in await asyncio.to_thread(self.gfriends_matches,actor_id,originals,errors):
            await consider(photo.url(CDN),REPOSITORY,'Gfriends',photo=photo)

        for raw in (() if best and best[0][0]>=420 else originals):
            for candidate in self.candidates(raw):
                if candidate.get('image_url'):continue
                try:
                    await ctx.checkpoint()
                    page,headers,final=await self.download(candidate['url'])
                    url=portrait_url(self.actors.metadata.decode(page,headers),final,candidate.get('adapter',''),
                        candidate.get('kind','html'),candidate.get('profile_map'),candidate.get('items_path',''))
                    if await consider(url,final,candidate['name']):break
                except (StudioError,MetadataError) as error:errors.append(candidate['name']+'：'+str(error))
        if config and (not best or best[0][0]<420):
            for raw in originals:
                accepted=0
                async for credit,label,_ in self.public_credits(ctx,raw,config,errors,strict=True):
                    old=best
                    ready=await consider(credit.avatar_url,credit.profile_url,label,
                        attribution_url=credit.avatar_attribution_url,credit=credit.avatar_credit,license=credit.avatar_license)
                    if old is not best:accepted+=1
                    if ready or accepted>=3:break
                if best and best[0][0]>=420:break
        if best:
            quality,url,page,label,data,metadata=best
            outcome=await save(url,page,label,raw=data,**metadata)
            return {**outcome,'short_side':quality[0]}
        message='；'.join(dict.fromkeys(errors))[:1400] or '未找到身份可核对的公开头像'
        self.save_status(target,state='failed',message=message)
        return {**result,'state':'failed','message':message}

    async def task(self,ctx,args):
        ids=args.get('actor_ids')
        with self.db.connect() as con:
            if ids is None:
                ids=[r[0] for r in con.execute("""SELECT a.id FROM actors a WHERE a.deleted_at IS NULL
                    AND NOT EXISTS(SELECT 1 FROM actor_fusions f WHERE f.member_id=a.id) ORDER BY a.id""")]
            else:ids=[actor_identity.primary(con,i) for i in ids]
        ids=list(dict.fromkeys(ids));items=[]
        for i,identity in enumerate(ids):
            await ctx.checkpoint();ctx.progress(i,len(ids),'正在获取演员头像，不查询作品目录')
            try:
                result=await self.fetch(ctx,identity,True) if args.get('force') else await self.fill_group(ctx,identity)
            except StudioError as error:result={'actor_id':identity,'state':'failed','message':str(error)}
            items.append(result)
            if result['state']=='failed':ctx.data['errors'].append(result.get('name',str(identity))+'：'+result['message'])
            ctx.progress(i+1,len(ids),'已处理 '+str(i+1)+'/'+str(len(ids))+' 位演员头像')
        return {'items':items,'downloaded':sum(i['state']=='complete' for i in items),'cached':sum(i['state']=='cached' for i in items),'failed':sum(i['state']=='failed' for i in items),'works_fetched':False}
