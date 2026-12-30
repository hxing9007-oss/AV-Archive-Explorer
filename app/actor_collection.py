"""从简单艺名输入启动现有全量采集器；不要求用户配置站点参数。"""
from __future__ import annotations
import asyncio
import json
from dataclasses import asdict, replace
from threading import Event
from urllib.parse import urlsplit
from .crawler import Crawler
from .database import actor_name, now
from .language import ActorResolver, match_key
from .models import Profile
from .sources import CrawlError, Cancelled
from .studio_common import StudioError, audit
from .task_hub import TaskCancelled
from .actor_center import parse_people


class ActorCollection:
    def __init__(self, db, settings, actors, jobs, avatars, crawler_factory=None):
        self.db=db;self.settings=settings;self.actors=actors;self.jobs=jobs
        self.avatars=avatars;self.crawler_factory=crawler_factory or Crawler

    def prepare(self, values):
        name=actor_name(values['name'])
        if self.jobs.status() and self.jobs.status()['state'] in {'queued','running','paused'}:
            raise StudioError('已有作品同步正在进行，请等待完成后添加',409)
        identity=values.get('actor_id')
        if identity:
            self.actors.get(identity)
            actor=self.db.get_actor(identity)
            if actor.get('deleted_at'):raise StudioError('请先从回收站恢复该演员',409)
        else:
            matches=self.actors.identity_matches({'name':name,'aliases':values.get('aliases',[]),'external_id':'','source_url':''},-1)
            if matches and not values.get('create_new'):
                return {'requires_choice':True,'candidates':matches,'name':name}
            actor=self.actors.create_manual(name,values.get('aliases',[]),confirmed=True,create_new=bool(values.get('create_new')))
            identity=actor['id']
        self.db.set_actor_names(identity,values.get('name_zh',''),values.get('name_ja',''),values.get('aliases',[]))
        return {'actor_id':identity,'name':name}

    async def fill_profile(self,crawler,profile,actor_id):
        if not hasattr(crawler,'fetch'):return
        raw,final=await asyncio.to_thread(crawler.fetch,profile.url)
        records=parse_people(raw,final,profile.source)
        record=next((r for r in records if match_key(r['name'])==match_key(profile.name)),None)
        with self.db.connect() as con:
            con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) VALUES(?)',(actor_id,))
            con.execute("UPDATE actor_profiles SET stage_name=CASE WHEN stage_name='' THEN ? ELSE stage_name END,source_url=CASE WHEN source_url='' THEN ? ELSE source_url END,source_name=CASE WHEN source_name='' THEN ? ELSE source_name END,synced_at=? WHERE actor_id=?",(profile.name,final,profile.source,now(),actor_id))
            if record:
                for key in ('biography','occupation','activities','avatar_url'):
                    if record.get(key):con.execute('UPDATE actor_profiles SET '+key+'=? WHERE actor_id=? AND '+key+"=''",(record[key],actor_id))
                for alias in record.get('aliases',[]):
                    con.execute('INSERT OR IGNORE INTO actor_aliases VALUES(?,?,?)',(actor_id,alias,match_key(alias)))

    async def task(self,ctx,args):
        actor=self.db.get_actor(args['actor_id'])
        if not actor or actor.get('deleted_at'):raise StudioError('演员不存在或已在回收站',404)
        config=self.settings.get()
        sources=list(dict.fromkeys(source for source in config.sources if source!='javbus'))
        config=replace(config,sources=tuple(sources))
        cancelled=Event();crawler=self.crawler_factory(config,cancelled)
        current_job=None;warnings=[];results=[]
        async def control(action):
            if action=='cancel':cancelled.set()
            if current_job:
                if action=='cancel':self.jobs.cancel(current_job)
                else:self.jobs.pause(current_job,resume=action=='resume')
            elif hasattr(crawler,'pause_gate'):
                crawler.pause_gate.set() if action in {'resume','cancel'} else crawler.pause_gate.clear()
        ctx.control_hook=control
        try:
            await ctx.checkpoint();ctx.progress(0,0,'正在自动识别中日文艺名和可用资料源')
            ctx.progress(message='正在获取演员职业头像，作品来源失败不影响头像')
            avatar=await self.avatars.fetch(ctx,actor['id'])
            if avatar.get('state')=='failed':warnings.append(avatar.get('message','演员头像暂时无法获取'))
            # 本地别名优先；联网查名失败不会阻止已有稳定主页的全量刷新。
            online=bool(config.online_name_lookup and not actor.get('name_ja') and not self.db.profiles(actor['id']))
            resolved=await asyncio.to_thread(ActorResolver(self.db,config).suggest,args.get('name') or actor['name'],online=online)
            exact=[r for r in resolved['items'] if r.get('score',0)>=.99 and r.get('name_ja')]
            if len(exact)==1 and not actor.get('name_ja'):
                self.db.set_actor_names(actor['id'],exact[0].get('name_zh',''),exact[0]['name_ja'],exact[0].get('aliases',[]))
                actor=self.db.get_actor(actor['id'])
            aliases={match_key(n) for n in [actor['name'],actor.get('name_zh'),actor.get('name_ja'),args.get('name')] if n}
            with self.db.connect() as con:
                aliases.update(r[0] for r in con.execute('SELECT normalized FROM actor_aliases WHERE actor_id=?',(actor['id'],)))
            selection=args.get('selection')
            for source in sources:
                await ctx.checkpoint()
                ctx.progress(message='正在自动定位 '+source+' 演员主页',source=source,actor_id=actor['id'])
                try:
                    if selection:
                        if selection['source']!=source:continue
                        profiles=[Profile(**selection)]
                    else:
                        saved=self.db.profiles(actor['id'],source)
                        profiles=[Profile(r['source_name'],r['profile_url'],source) for r in saved]
                        if not profiles:
                            profiles=await asyncio.to_thread(crawler.resolve,actor.get('name_ja') or args.get('name') or actor['name'],source)
                            exact_profiles=[p for p in profiles if match_key(p.name) in aliases]
                            if len(exact_profiles)!=1:
                                if profiles:
                                    return {'actor_id':actor['id'],'requires_choice':True,'candidates':[asdict(p) for p in profiles],
                                            'message':'找到相近艺名，请选择目标演员后继续；尚未采集候选作品。'}
                                raise CrawlError('没有找到匹配演员')
                            profiles=exact_profiles
                    for profile in profiles:
                        if profile.source!=source or urlsplit(profile.url).netloc!=urlsplit(config.base_url(source)).netloc:
                            raise CrawlError('演员主页与自动定位的资料源不一致')
                        self.db.bind_profile(actor['id'],source,profile.url,profile.name)
                    try:
                        await self.fill_profile(crawler,profiles[0],actor['id'])
                    except Cancelled:raise
                    except (CrawlError,StudioError) as error:
                        warnings.append(source+' 演员职业资料：'+str(error))
                        continue
                    job=self.jobs.start('deep',actor_id=actor['id'],sources_override=[source],
                                        profiles_override={str(actor['id']):[asdict(p) for p in profiles]})
                    current_job=job['id']
                    while True:
                        await ctx.checkpoint()
                        job=self.db.get_job(current_job)
                        ctx.progress(job.get('detail_done',0),job.get('detail_total',0),job.get('message','正在采集'),
                                     job_id=current_job,actor_id=actor['id'],pages=job.get('pages',0),new_count=job.get('new_count',0))
                        if job['state'] not in {'queued','running','paused'}:break
                        await asyncio.sleep(.25)
                    current_job=None;results.append(job)
                    warnings.extend(job.get('errors',[]))
                    catalog_result=next((r for r in job.get('results',[]) if r.get('source')==source),{})
                    if catalog_result.get('state')=='completed':break
                except Cancelled:raise
                except CrawlError as error:
                    warnings.append(source+'：'+str(error))
                    ctx.progress(message='该来源不可用，正在尝试下一资料源',errors=list(warnings))
            await ctx.checkpoint()
            if not any(r.get('pages',0) for r in results):
                if avatar.get('state') in {'complete','cached'}:
                    return {'actor_id':actor['id'],'state':'partial','new_count':0,'errors':warnings,'message':'演员头像已保存；作品来源未能返回目录，原有作品保留。'}
                raise StudioError('未能采集作品；演员档案及原作品均保留。'+'；'.join(warnings or ['未找到可访问的演员主页']),502)
            self.actors.catalog.refresh_text()
            with self.db.connect() as con:
                con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) VALUES(?)',(actor['id'],))
                con.execute('UPDATE actor_profiles SET synced_at=? WHERE actor_id=?',(now(),actor['id']))
                audit(con,'actor.auto_collect',actor['id'],after={'jobs':[r['id'] for r in results]})
            complete=any(next((r for r in j.get('results',[]) if r.get('source') in sources),{}).get('state')=='completed' for j in results)
            return {'actor_id':actor['id'],'state':'completed' if complete and not warnings else 'partial',
                    'new_count':sum(j.get('new_count',0) for j in results),'errors':warnings,
                    'message':'已保存实际获取的作品和详情。'+('部分内容未完成，可在演员页重新同步。' if warnings or not complete else '')}
        except (TaskCancelled,asyncio.CancelledError,Cancelled):
            cancelled.set()
            if current_job:self.jobs.cancel(current_job)
            raise
        finally:
            if current_job:
                self.jobs.cancel(current_job)
                while self.jobs.status() and self.jobs.status()['id']==current_job and self.jobs.status()['state'] in {'queued','running','paused'}:
                    await asyncio.sleep(.1)
            crawler.close()
            ctx.control_hook=None
