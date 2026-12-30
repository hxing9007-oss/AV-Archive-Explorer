"""头像候选只写入临时预览；由用户选中后才替换演员头像。"""
import asyncio,hashlib,json,re,time
from uuid import uuid4
from .studio_common import StudioError,dumps,require_confirmation
from .database import now
from . import actor_identity
from .actor_avatars import portrait_size,portrait_url
from .gfriends import CDN, RAW, REPOSITORY
from .task_hub import TaskCancelled
from .metasources.budget import UsefulSites


class PortraitReview:
    def __init__(self,db,actors,avatars,multi,backups):
        self.db=db;self.actors=actors;self.avatars=avatars;self.multi=multi;self.backups=backups
        self.folder=db.data_dir/'previews/portraits';self.folder.mkdir(parents=True,exist_ok=True)
        for path in self.folder.glob('*.img'):
            if re.fullmatch('[a-f0-9]{32}',path.stem) and not path.is_symlink() and path.stat().st_mtime<time.time()-86400:path.unlink(missing_ok=True)

    def stored(self,identity,actor_id):
        self.actors.get(actor_id)
        with self.db.connect() as con:r=con.execute("SELECT * FROM review_previews WHERE id=? AND kind='avatar_choices' AND target=?",(identity,str(actor_id))).fetchone()
        if not r or r['expires_at']<time.time():raise StudioError('头像候选已过期，请重新搜索',410)
        return json.loads(r['payload'])

    async def task(self,ctx,args):
        actor=self.actors.get(args['actor_id'])
        if actor.get('deleted_at'):raise StudioError('演员已在回收站，请先恢复',409)
        with self.db.connect() as con:
            members=actor_identity.members(con,actor['id'])
            display=actor_identity.display(con,actor['id'])
        portrait_id=display['portrait_id'] if display else actor['id']
        originals=[self.actors.get(member,raw=True) for member in members]
        candidates=[];errors=[];seen={};identity=uuid4().hex;sites=UsefulSites()
        async def candidate(image_url,source,source_url='',credit='',license='',attribution_url='',photo=None):
            if not image_url or len(candidates)>=30:return False
            try:
                await ctx.checkpoint()
                if photo:
                    image_url,(raw,_,_)=await asyncio.to_thread(self.avatars.gfriends.photo,photo)
                else:
                    raw,_,_=await self.avatars.download(image_url)
                width,height=await asyncio.to_thread(portrait_size,raw,120 if photo else 0)
                if photo and max(width,height)/min(width,height)>1.9:raise StudioError('图片比例无法确认为人物头像')
                sha=hashlib.sha256(raw).hexdigest()
                if sha in seen:
                    item=seen[sha]
                    if source not in item['sources']:item['sources'].append(source)
                    return True
                key=uuid4().hex;(self.folder/(key+'.img')).write_bytes(raw)
                item={'id':key,'source':source,'sources':[source],'source_url':source_url,'image_url':image_url,'width':width,'height':height,'credit':credit,'license':license,'attribution_url':attribution_url}
                if photo:item['collection']=re.sub(r'^[a-z0-9]-','',photo.folder)
                candidates.append(item);seen[sha]=item
                return True
            except TaskCancelled:raise
            except Exception as error:errors.append(source+'：'+str(error)[:400]);return False
        ctx.progress(message='正在查找 Gfriends 头像')
        photos=await asyncio.to_thread(self.avatars.gfriends_matches,actor['id'],originals,errors,30)
        for i,photo in enumerate(photos):
            ctx.progress(i,len(photos),'正在验证 Gfriends 候选头像')
            if await candidate(photo.url(RAW),'Gfriends',REPOSITORY,photo=photo):
                sites.record(REPOSITORY)
        if photos:ctx.progress(len(photos),len(photos),'Gfriends 候选已核对')
        candidates.sort(key=lambda c:(min(c['width'],c['height']),c['width']*c['height']),reverse=True)
        preferred_only=bool(candidates) and not args.get('all_sources')
        if not preferred_only and len(candidates)<30:
            config=self.multi.catalog_configuration()
            current=actor.get('avatar_url') or ''
            if current and not current.startswith((RAW,CDN)) and await candidate(current,actor.get('source_name') or '当前头像来源',actor.get('source_url','')):
                sites.record(actor.get('source_url') or current,'current')
            async for a,label,key in self.avatars.public_credits(ctx,actor,config,errors):
                ctx.progress(len(sites.sites),3,'正在核对头像来源：'+label)
                if await candidate(a.avatar_url,label,a.profile_url,a.avatar_credit,a.avatar_license,a.avatar_attribution_url):
                    sites.record(config['sources'][key].get('base_url') or a.profile_url,key)
                    if sites.reached or len(candidates)>=30:break
            for entry in self.avatars.candidates(actor):
                if sites.reached or len(candidates)>=30:break
                if entry.get('image_url'):continue
                try:
                    await ctx.checkpoint();raw,headers,final=await self.avatars.download(entry['url'])
                    image=portrait_url(self.actors.metadata.decode(raw,headers),final,entry.get('adapter',''),entry.get('kind','html'),entry.get('profile_map'),entry.get('items_path',''))
                    if await candidate(image,entry['name'],final):sites.record(entry['url'],entry['name'])
                except TaskCancelled:raise
                except Exception as error:errors.append(entry['name']+'：'+str(error)[:400])
        await ctx.checkpoint()
        payload={'actor_id':actor['id'],'portrait_id':portrait_id,'members':members,'candidates':candidates,
                 'preferred_only':preferred_only,'errors':errors[:30],'created_at':now(),**sites.public()}
        with self.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'avatar_choices',str(actor['id']),dumps(payload),time.time(),time.time()+3600))
        message=(f'Gfriends 找到 {len(candidates)} 张候选头像。' if preferred_only else
                 f'已从 {len(sites.sites)} 个网站取得 {len(candidates)} 张候选头像。')
        ctx.progress(message=message)
        return {'preview_id':identity,**payload,'avatar_changed':False,'message':message}

    def image(self,identity,actor_id,key):
        data=self.stored(identity,actor_id)
        if not re.fullmatch('[a-f0-9]{32}',key) or not any(c['id']==key for c in data['candidates']):raise StudioError('头像候选不存在',404)
        p=self.folder/(key+'.img')
        if not p.is_file():raise StudioError('头像预览已清理，请重新搜索',410)
        return p

    async def apply(self,actor_id,identity,key,confirmed=False):
        require_confirmation(confirmed);actor=self.actors.get(actor_id)
        if actor.get('deleted_at'):raise StudioError('演员已在回收站，请先恢复',409)
        data=self.stored(identity,actor_id);entry=next((c for c in data['candidates'] if c['id']==key),None)
        if not entry:raise StudioError('请选择此演员的有效头像候选')
        raw=self.image(identity,actor_id,key).read_bytes()
        with self.db.maintenance_lock:
            with self.db.connect() as con:
                root=actor_identity.primary(con,actor_id)
                members=actor_identity.members(con,root)
                display=actor_identity.display(con,root)
            target=display['portrait_id'] if display else root
            if (data.get('portrait_id',target)!=target or data.get('members',members)!=members):
                raise StudioError('融合身份或头像归属已变化，请重新查找候选',409)
            self.backups.snapshot('before-portrait-choice')
            result=await self.avatars.cache(target,entry['image_url'],entry['source_url'],entry['source'],raw=raw,attribution_url=entry['attribution_url'],credit=entry['credit'],license=entry['license'])
        return {'actor_id':actor_id,'avatar_changed':True,'status':result}
