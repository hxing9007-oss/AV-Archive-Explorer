"""Warm the local data for an opened work without tying jobs to the page lifetime."""
import asyncio
import logging
import time

from .images import ImageError
from .studio_common import StudioError
from .task_hub import TaskCancelled


FIELDS = ('title_ja','title_zh','release_date','duration','studio','publisher','series','director','actors','genres')
LOGGER = logging.getLogger('av.online')


class DetailCacheContext:
    drain_worker = True

    def __init__(self):
        self.stopping = False

    async def checkpoint(self):
        if self.stopping:
            raise TaskCancelled()

    def progress(self, **_):
        pass


class DetailCache:
    def __init__(self, state):
        self.state = state
        self.tasks = {}
        self.closed = False
        self.details_slots = asyncio.Semaphore(2)

    def start(self, code):
        if self.closed or code in self.state.samples.deleting:
            raise StudioError('作品正在删除或应用正在关闭', 409)
        entry = self.tasks.get(code)
        if entry and (not entry[0].done() or
                      not entry[2]['failed'] and entry[3] > time.monotonic()-60):
            return entry[2].copy()
        self.tasks = {key:value for key,value in self.tasks.items()
                      if not value[0].done() or value[3] > time.monotonic()-300}
        if sum(not entry[0].done() for entry in self.tasks.values()) >= 48:
            raise StudioError('后台缓存队列已满，请稍后重新打开作品', 429)
        context = DetailCacheContext()
        result = {'code':code,'running':True,'assets_queued':False,'metadata_changed':False,'failed':[]}
        runner = asyncio.create_task(self.run(code,context,result))
        self.tasks[code] = (runner,context,result,time.monotonic())
        return result.copy()

    def status(self, code):
        entry = self.tasks.get(code)
        return entry[2].copy() if entry else {'code':code,'running':False,'assets_queued':False,
                                             'metadata_changed':False,'failed':[]}

    def active(self):
        return any(not entry[0].done() for entry in self.tasks.values())

    async def run(self, code, context, result):
        async def stage(name, operation):
            try:
                await context.checkpoint()
                await operation()
            except TaskCancelled:
                pass
            except Exception as error:
                LOGGER.info('Detail cache code=%s stage=%s error=%s',code,name,type(error).__name__)
                result['failed'].append(name)

        async def summary():
            await asyncio.to_thread(self.state.multi_source.summaries.ensure,code,generate_ja=True)

        async def samples():
            if self.state.settings.get().download_images:
                await self.state.samples.start(code,include_diagnostics=False,prefetch=True)

        async def video():
            video = self.state.openlist_video
            record = await asyncio.to_thread(video.binding,code)
            await context.checkpoint()
            if record:
                video.startup_files.enqueue(code,record)

        async def metadata():
            async with self.details_slots:
                await context.checkpoint()
                quality = self.state.quality_enrichment
                settings = self.state.settings.get()
                cache_cover = settings.download_images and settings.auto_confirm_rules
                fields = FIELDS + (('cover',) if cache_cover else ())
                async with quality.work_locks.setdefault(code,asyncio.Lock()):
                    await context.checkpoint()
                    if cache_cover and not await asyncio.to_thread(quality.images.local_file,code,'cover'):
                        try:
                            await quality.multi.invoke(context,lambda:self.state.actor_work_tools.cover(code),
                                                       time.monotonic()+45)
                            result['metadata_changed'] = True
                        except ImageError:
                            pass
                    await context.checkpoint()
                    report = await asyncio.to_thread(quality.quality.assess,code)
                    needed = quality.needs(report,fields)
                    if cache_cover and await asyncio.to_thread(quality.images.local_file,code,'cover'):
                        needed.discard('cover')
                    if needed:
                        filled = await quality.enrich_one(context,code,tuple(needed),time.monotonic()+60,routed=True,
                                                          automatic=True,allow_public=settings.auto_confirm_rules)
                        result['metadata_changed'] |= bool(filled['changed'])

        async def queue_assets():
            await asyncio.gather(stage('summary',summary),stage('samples',samples),stage('video',video))
            result['assets_queued'] = True

        try:
            await asyncio.gather(queue_assets(),stage('metadata',metadata))
        finally:
            result['running'] = False

    async def stop(self, codes):
        running = [self.tasks[code] for code in codes if code in self.tasks and not self.tasks[code][0].done()]
        for _,context,_,_ in running:
            context.stopping = True
        if running:
            await asyncio.gather(*(entry[0] for entry in running),return_exceptions=True)
        for code in codes:
            self.tasks.pop(code,None)

    async def close(self):
        self.closed = True
        await self.stop(list(self.tasks))
