"""Safe summaries of live tasks; persisted history is never mistaken for a worker."""
from fastapi import HTTPException
from .task_errors import safe

ACTIVE={'queued','running','paused','cancelling'}
NAMES={'local_storage_fill':'保存缺失封面到本地','actor_collect':'采集演员资料','actor_selected_import':'添加所选作品','actor_catalog_scan':'扫描作品目录','actor_catalog_lookup':'补查目录缺失番号','actor_work_sync':'补齐演员作品','actor_catalog_tags':'补齐目录标签','portrait_choices':'查找演员头像','actor_avatars':'更新演员头像','actor_covers':'补齐或升级封面','work_cover':'更新作品封面','work_lookup':'查询作品或演员','work_refresh':'更新作品资料','quality_enrich':'智能补全作品资料','bilingual_sync':'补全中日文翻译','r18_update':'替换 R18 数据库','backup':'备份资料库','work_purge':'清理已删除作品资料','source_test':'测试资料源','source_check':'检查资料源','source_candidate_check':'验证新资料源','actor_profile':'更新演员档案','actor_search':'查找演员','actor_catalog':'读取在线作品','health_scan':'检查数据库','link_check':'检查来源链接'}

class TaskConflicts:
    def __init__(self,state):self.state=state

    def list(self,actor_ids=None):
        rows=[];hub=self.state.task_hub
        for identity,ctx in list(hub.contexts.items()):
            worker=hub.tasks.get(identity)
            if worker is not None and not worker.done() and ctx.data.get('state') in ACTIVE:rows.append(('managed',dict(ctx.data)))
        metadata=self.state.metadata
        for identity,data in list(metadata.live.items()):
            worker=metadata.tasks.get(identity)
            if worker is not None and not worker.done() and data.get('state') in ACTIVE:rows.append(('metadata',dict(data)))
        legacy=self.state.jobs.status()
        if legacy and legacy.get('state') in ACTIVE:rows.append(('legacy',legacy))
        if not rows:return []
        result=[];wanted=set(actor_ids or [])
        with self.state.db.connect() as con:
            all_actors=None
            for engine,row in rows:
                args=row.get('args',{});ids=set(args.get('actor_ids') or row.get('actor_ids') or [])
                if args.get('actor_id'):ids.add(args['actor_id'])
                if row.get('actor_id'):ids.add(row['actor_id'])
                if row.get('kind')=='actor_avatars' and not ids:
                    if all_actors is None:all_actors={r[0] for r in con.execute('SELECT id FROM actors')}
                    ids.update(all_actors)
                codes=args.get('codes') or ([args['code']] if args.get('code') else row.get('codes') or [])
                for start in range(0,len(codes),300):
                    chunk=codes[start:start+300]
                    ids.update(r[0] for r in con.execute('SELECT DISTINCT actor_id FROM actor_works WHERE code IN ('+','.join('?' for _ in chunk)+')',chunk))
                if wanted and not (wanted&ids):continue
                names={}
                ordered=sorted(ids)
                for start in range(0,len(ordered),300):
                    chunk=ordered[start:start+300]
                    names.update((r[0],r[1]) for r in con.execute(
                        "SELECT id,COALESCE(NULLIF(custom_name,''),NULLIF(name_zh,''),name) FROM actors WHERE id IN ("+
                        ','.join('?' for _ in chunk)+')',chunk))
                kind=row.get('kind') or ('metadata_batch' if engine=='metadata' else 'legacy_collect')
                result.append({'id':row['id'],'engine':engine,'kind':kind,'name':NAMES.get(kind,{'metadata_batch':'批量补全作品资料','legacy_collect':'演员作品同步'}.get(kind,'后台资料任务')),
                               'actor_ids':ordered,'actors':[{'id':i,'name':names.get(i,'演员 #'+str(i))} for i in ordered],'state':row['state'],
                               'done':row.get('done',row.get('processed',0)),'total':row.get('total',row.get('detail_total',0)),'message':safe(row.get('message','')),
                               'created_at':row.get('created_at','')})
                if engine=='legacy':
                    result[-1].update(detail_done=row.get('detail_done'),detail_total=row.get('detail_total'))
        return result

    def require_idle(self,actor_ids=None):
        tasks=self.list(actor_ids)
        if tasks:raise HTTPException(409,detail={'code':'task_conflict','message':'仍有任务正在执行，请选择是否取消。','tasks':tasks})
