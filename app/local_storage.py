"""Project-local persistence: reuse saved metadata/images and fill only missing covers."""
import asyncio,json,os,time,hashlib
from pathlib import Path
from threading import RLock
from .images import ImageDownloader,local_image
from .task_hub import TaskCancelled
from .task_errors import failure
from .config import PROJECT_ROOT,within_project

class LocalStorage:
    @staticmethod
    def key(code):return hashlib.sha256(code.upper().encode()).hexdigest()
    def __init__(self,state):
        self.state=state;self.db=state.db;self.images=state.jobs.images
        self.path=within_project(self.db.data_dir/'local_storage.json');self.lock=RLock();self.monitor=None;self.stopped=False

    def saved(self):
        try:return json.loads(self.path.read_text('utf-8'))
        except (OSError,ValueError):return {}

    def save(self,**values):
        with self.lock:
            data={**self.saved(),**values};temporary=self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(self.path)
        return data

    def plan(self,force=False):
        with self.db.connect() as con:
            rows=con.execute('''SELECT w.code,w.cover_url,w.large_cover_url,c.cache_key,c.status,c.requested_url,c.attempted_at,
                l.cache_key AS large_key,l.status AS large_status FROM works w
                LEFT JOIN work_images c ON c.code=w.code AND c.kind='cover'
                LEFT JOIN work_images l ON l.code=w.code AND l.kind='large' ORDER BY w.first_seen_at,w.code''').fetchall()
        codes=[];ready=unavailable=deferred=0;paused=self.saved().get('deferred',{});now=time.time()
        for row in rows:
            if row['status']=='complete' and local_image(self.images.directory,row['cache_key']) or row['large_status']=='complete' and local_image(self.images.directory,row['large_key']):ready+=1;continue
            requested=row['large_cover_url'] or row['cover_url']
            if not requested.startswith(('http://','https://')):unavailable+=1;continue
            if not force and (paused.get(self.key(row['code']),0)>now or row['status']=='failed' and row['requested_url']==requested and now-(row['attempted_at'] or 0)<86400):deferred+=1;continue
            codes.append(row['code'])
        active=next((c.data['id'] for c in list(self.state.task_hub.contexts.values()) if c.data['kind']=='local_storage_fill' and c.data['state'] in {'queued','running','paused','cancelling'}),None)
        return {'works':len(rows),'local_covers':ready,'pending_count':len(codes),'unavailable_count':unavailable,'deferred_count':deferred,'codes':codes,'active_task':active,
                'metadata_path':str(self.db.path),'cover_directory':str(self.images.directory),'sample_directory':str(self.state.samples.root),
                'project_directory':str(PROJECT_ROOT),'local_first':True,'last_result':self.saved().get('last_result')}

    def idle(self):
        legacy=self.state.jobs.status()
        return not getattr(self.state,'restoring',False) and not self.state.task_hub.active() and not (legacy and legacy.get('state') in {'queued','running','paused','cancelling'}) and not any(not t.done() for t in self.state.metadata.tasks.values())

    async def task(self,ctx,args):
        codes=list(dict.fromkeys(args.get('codes') or (await asyncio.to_thread(self.plan,bool(args.get('force'))))['codes']));items=[]
        class Cancel:
            def is_set(self):return ctx.cancelled
            def wait(self,seconds):
                end=time.monotonic()+seconds
                while time.monotonic()<end:
                    if self.is_set():return True
                    time.sleep(max(0,min(.1,end-time.monotonic())))
                return self.is_set()
        downloader=ImageDownloader(self.state.settings.get(),Cancel())
        try:
            for index,code in enumerate(codes):
                await ctx.checkpoint();ctx.progress(index,len(codes),'正在将封面保存到本地：'+code)
                try:
                    cached=await asyncio.to_thread(self.images.local_file,code)
                    if cached:items.append({'code':code,'state':'cached'})
                    else:
                        await asyncio.to_thread(self.images.get,code,'cover',False,downloader,retry_missing=bool(args.get('force')))
                        items.append({'code':code,'state':'completed'})
                except Exception as error:
                    if ctx.cancelled:raise TaskCancelled()
                    items.append({'code':code,'state':'failed','message':failure(error,'本地封面保存',ctx.data['id'],code)})
                ctx.progress(index+1,len(codes),'已处理本地保存 '+str(index+1)+'/'+str(len(codes)),result={'items':list(items)})
            result={'items':items,'downloaded':sum(i['state']=='completed' for i in items),'cached':sum(i['state']=='cached' for i in items),'failed':sum(i['state']=='failed' for i in items)}
            result.update(state='partial' if result['failed'] else 'completed',message=f"本地保存完成：新增 {result['downloaded']} 张封面，复用 {result['cached']} 张，{result['failed']} 张来源暂不可用；作品资料均保留在本地数据库。")
            await asyncio.to_thread(self.save,last_result={k:v for k,v in result.items() if k!='items'});return result
        finally:
            downloader.close()
            if ctx.cancelled:
                completed={i['code'] for i in items if i['state'] in {'completed','cached'}}
                deferred={c:t for c,t in self.saved().get('deferred',{}).items() if t>time.time()}
                deferred.update({self.key(code):time.time()+86400 for code in codes if code not in completed})
                await asyncio.to_thread(self.save,deferred=deferred)

    def start(self):
        async def watch():
            while not self.stopped:
                await asyncio.sleep(20)
                if not self.state.settings.get().download_images or not self.idle():continue
                plan=await asyncio.to_thread(self.plan)
                if plan['codes'] and self.idle():await self.state.task_hub.start('local_storage_fill',{'codes':plan['codes'][:20]})
        if os.environ.get('AV_DESKTOP_TOKEN'):self.monitor=asyncio.create_task(watch())

    async def close(self):
        self.stopped=True
        if self.monitor:self.monitor.cancel();await asyncio.gather(self.monitor,return_exceptions=True)
