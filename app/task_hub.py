"""仅由用户提交的后台任务；进程重启不会自动继续访问网站。"""
from __future__ import annotations
import asyncio,json,logging,time
from uuid import uuid4
from .database import now
from .studio_common import StudioError,dumps

class TaskCancelled(Exception):pass

class TaskContext:
    def __init__(self,hub,data):
        self.hub=hub;self.data=data;self.gate=asyncio.Event();self.gate.set();self.cancelled=False
        self.last_progress_save=float('-inf')
    async def checkpoint(self):
        await self.gate.wait()
        if self.cancelled:raise TaskCancelled()
    def progress(self,done=None,total=None,message=None,**values):
        phase_changed='phase' in values and values['phase']!=self.data.get('phase')
        first_total=total is not None and total!=self.data.get('total')
        if done is not None:self.data['done']=done
        if total is not None:self.data['total']=total
        if message is not None:self.data['message']=message
        self.data.update(values)
        # Buffer counters and item results in memory between durable checkpoints.
        # Final, cancelled and failed states are committed by the task runner.
        current=time.monotonic()
        finished=self.data['total']>0 and done==self.data['total']
        if not (first_total or phase_changed or finished or 'selection' in values) and current-self.last_progress_save<.6:return
        self.hub.save(self.data)
        self.last_progress_save=current

class TaskHub:
    def __init__(self,db):
        self.db=db;self.handlers={};self.tasks={};self.contexts={}
        with db.connect() as con:
            rows=con.execute("SELECT payload FROM managed_tasks WHERE state IN ('queued','running','paused','cancelling')").fetchall()
            for row in rows:
                item=json.loads(row[0]);item.update(state='interrupted',message='上次进程中断，未自动恢复网络访问；可以手动重试');self.save(item,con)
    def register(self,kind,handler):self.handlers[kind]=handler
    def save(self,data,con=None):
        if con is None:
            with self.db.connect() as connection:return self.save(data,connection)
        data['updated_at']=now()
        con.execute('INSERT INTO managed_tasks VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,payload=excluded.payload,updated_at=excluded.updated_at',
                    (data['id'],data['kind'],data['state'],dumps(data['args']),dumps(data),data['created_at'],data['updated_at']))
    def get(self,task_id):
        if ctx:=self.contexts.get(task_id):
            return json.loads(dumps(ctx.data))
        with self.db.connect() as con:row=con.execute('SELECT payload FROM managed_tasks WHERE id=?',(task_id,)).fetchone()
        if not row:raise StudioError('任务不存在',404)
        return json.loads(row[0])
    def list(self,page=1,size=20):
        with self.db.connect() as con:
            total=con.execute('SELECT COUNT(*) FROM managed_tasks').fetchone()[0]
            items=[json.loads(r[0]) for r in con.execute('SELECT payload FROM managed_tasks ORDER BY created_at DESC LIMIT ? OFFSET ?',(size,(page-1)*size))]
        for index,item in enumerate(items):
            if item['id'] in self.contexts:items[index]=self.get(item['id'])
        return {'items':items,'total':total,'page':page,'page_size':size}
    def active(self):return any(not task.done() for task in self.tasks.values())
    async def start(self,kind,args):
        if kind not in self.handlers:raise StudioError('任务类型不在白名单中')
        for ctx in self.contexts.copy().values():
            task=self.tasks.get(ctx.data['id'])
            if task and not task.done() and not ctx.cancelled and ctx.data['kind']==kind and ctx.data['args']==args:
                return ctx.data
        if sum(not t.done() for t in self.tasks.values())>=3:
            if getattr(self,'conflicts',None):self.conflicts.require_idle()
            raise StudioError('已有三个后台任务，请先等待或取消',409)
        data={'id':uuid4().hex,'kind':kind,'args':args,'state':'queued','done':0,'total':0,'errors':[],'message':'等待处理','result':None,'created_at':now()}
        self.save(data);ctx=TaskContext(self,data);self.contexts[data['id']]=ctx
        task=asyncio.create_task(self.run(ctx))
        self.tasks[data['id']]=task
        task.add_done_callback(lambda completed:self.release(data['id'],completed))
        return data

    def release(self,identity,task):
        if task.cancelled():
            self.tasks.pop(identity,None)
            self.contexts.pop(identity,None)
            return
        if task.exception() is not None:
            # If the terminal write fails, retain the result until another request can read it.
            logging.getLogger(__name__).error('后台任务结束状态未能写入数据库')
            return
        self.tasks.pop(identity,None)
        self.contexts.pop(identity,None)
    async def run(self,ctx):
        data=ctx.data
        from .request_manager import REFRESH
        token=REFRESH.set(bool(data['args'].get('force')) or data['kind'] in {'work_refresh','work_cover','source_test','source_check','source_candidate_check','actor_work_sync','actor_followed'})
        try:
            await ctx.checkpoint();data['state']='running';self.save(data)
            result=await self.handlers[data['kind']](ctx,data['args']);await ctx.checkpoint()
            state='partial' if isinstance(result,dict) and result.get('state')=='partial' else 'completed'
            data.update(state=state,result=result,message=(result.get('message') or '处理完成') if data['kind'] in {'actor_collect','actor_work_sync','actor_covers','actor_selected_import','actor_catalog_tags','quality_enrich','work_purge'} else '处理完成；资料变更仍需确认' if data['kind'].startswith('actor') else '处理完成')
        except (TaskCancelled,asyncio.CancelledError):data.update(state='cancelled',message='已停止缓存清理。已删除的作品不会恢复，可重试剩余清理。' if data['kind']=='work_purge' else '已取消，已完成的缓存与索引保留')
        except Exception as error:
            from .task_errors import failure
            message=failure(error,data.get('phase','初始化' if not data.get('done') else '作品处理'),data['id'])
            data.update(state='failed',message=message);data['errors'].append(message)
        finally:REFRESH.reset(token);self.save(data)
    async def control(self,task_id,action):
        ctx=self.contexts.get(task_id);task=self.tasks.get(task_id)
        if action=='retry':
            old=self.get(task_id)
            if task and not task.done():raise StudioError('任务尚未停止',409)
            if old['kind']=='backup':raise StudioError('备份不会重试旧快照，请在备份页面主动创建新的完整备份',409)
            args=dict(old['args'])
            if old['kind'] in {'actor_selected_import','quality_enrich'}:
                completed={r['code'] for r in (old.get('result') or {}).get('items',[]) if r.get('state') in {'completed','already_added','skipped'}}
                args['codes']=[code for code in args.get('codes',[]) if code not in completed]
                if not args['codes']:raise StudioError('所有项目均已完成，没有失败或未处理的作品需要重试',409)
                if old['kind']=='actor_selected_import':
                    entries=old.get('selection')
                    if entries is None:
                        with self.db.connect() as con:
                            row=con.execute("SELECT payload FROM review_previews WHERE id=? AND kind='actor_catalog' AND target=?",(args['preview_id'],str(args['actor_id']))).fetchone()
                        if row:
                            from .actor_workspace import normalized_entries
                            entries=normalized_entries(json.loads(row[0])['items'])
                    if entries is not None:args['_resume_entries']=[entry for entry in entries if entry['code'] in args['codes']]
            return await self.start(old['kind'],args)
        if not ctx or not task or task.done():
            if action=='cancel':return self.get(task_id)
            raise StudioError('任务已结束，可手动重试',409)
        if ctx.data['kind']=='r18_update' and ctx.data.get('phase') in {'replacing','analyzing','completed'} and action in {'pause','cancel'}:
            raise StudioError('已进入数据库切换或切换后的统计刷新，请等待完成',409)
        if action=='pause':ctx.gate.clear();ctx.data['state']='paused';ctx.data['message']='已暂停，新请求会等待继续；在途请求可完成'
        elif action=='resume':ctx.gate.set();ctx.data['state']='running';ctx.data['message']='继续处理'
        elif action=='cancel':ctx.cancelled=True;ctx.gate.set();ctx.data['state']='cancelling';ctx.data['message']='正在停止，等待当前文件操作结束' if ctx.data['kind']=='work_purge' else '正在取消，等待在途请求结束'
        else:raise StudioError('不支持的任务操作')
        hook=getattr(ctx,'control_hook',None)
        if hook:await hook(action)
        self.save(ctx.data);return ctx.data
    async def shutdown(self):
        for ctx in self.contexts.values():ctx.cancelled=True;ctx.gate.set()
        for task in self.tasks.values():
            if not task.done():task.cancel()
        if self.tasks:await asyncio.gather(*self.tasks.values(),return_exceptions=True)
