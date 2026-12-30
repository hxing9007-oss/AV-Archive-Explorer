"""测试实际作品/演员资料，不把首页 200 当作采集成功。"""
import asyncio,io
from urllib.parse import urlsplit
from PIL import Image
from .metasources.base import SourceError
from .metasources.identity import query_code
from .metasources.quality import clean_record
from .studio_common import StudioError
from .task_hub import TaskCancelled


class SourceTesting:
    def __init__(self,multi):self.multi=multi
    async def task(self,ctx,args):
        from .metasources.groups import scoped
        from .quality_routing import MAKERS,OFFICIAL_CHECKS
        from .metasources.http import SourceHTTP
        from .metasources.moodyz import ReviewedManufacturer
        from .network import STANDARD_HTTP
        from .task_errors import safe
        key=args['source'];config=self.multi.configuration()
        if args.get('group'):config=scoped(config,args['group'])
        options=config['sources'].get(key)
        official=MAKERS.get(key)
        sample=OFFICIAL_CHECKS.get(key)
        if official:
            url=sample[1] if sample else official[1]
            if not url:return {'source':key,'mode':'code','status':'unchecked','success':False,'message':'厂商官网入口仍待核实'}
            options={'name':official[0],'base_url':url,'_official':True}
        if not options:raise StudioError('来源已删除或不存在',404)
        await ctx.checkpoint();ctx.progress(0,1,'正在测试真实资料查询：'+options.get('name',key))
        client=(SourceHTTP(self.multi.fetcher,proxy=self.multi.settings.get().proxy,hosts=(urlsplit(options['base_url']).hostname,),
                           timeout=config['timeout'],interval=config['interval']) if official else self.multi.http(config))
        mode=args.get('mode','code');accessed=False
        def outcome(result):
            self.multi.save_query_test(key,options,mode,result)
            return result
        try:
            token=STANDARD_HTTP.set(True)
            mode=args.get('mode','code');query=args.get('query','').strip()
            if official and not sample:
                await asyncio.to_thread(client.get,options['base_url']+'/',1_000_000)
                result={'source':key,'mode':'code','status':'unsupported','success':False,'accessed':True,
                        'message':'站点入口可读取，公开作品目录与番号解析能力仍待确认'}
                ctx.progress(1,1,result['message'])
                return outcome(result)
            adapter=ReviewedManufacturer(key,options,client) if official else self.multi.adapter(key,options,client)
            if mode=='code':
                if 'code' not in getattr(adapter,'capabilities',set()):raise SourceError('unsupported','此来源不支持番号查询，可选择演员搜索测试')
                try:code=query_code(query)
                except ValueError as error:raise StudioError(str(error)) from None
                record=await asyncio.to_thread(adapter.lookup,code);accessed=True;record=clean_record(record.validated(code))
                if not (record.title or record.actors):
                    raise SourceError('parse_error','未解析到有效作品标题或参演者')
                result={'source':key,'code':record.code,'title':record.title,'actors':[a.name for a in record.actors],'genre_count':len(record.genres),'cover_url_present':bool(record.cover_url),'image_verified':False,'works_saved':False,
                    'missing_fields':[label for field,label in [('title','标题'),('cover_url','封面'),('release_date','发行日期'),('publisher','发行商'),('studio','制作商'),('duration','时长'),('actors','演员'),('genres','类别')] if not getattr(record,field)]}
                result['fields']=[label for label,value in {
                    'title':record.title,'cover_url':record.cover_url,'sample_images':record.sample_images,
                    'description':record.description,'actors':record.actors,'release_date':record.release_date,
                    'studio':record.studio,'publisher':record.publisher,'genres':record.genres}.items() if value]
                result['accessed']=result['parsed']=True
                image=record.cover_url or next(iter(record.sample_images),'')
                if image:
                    try:
                        raw,_,_=await asyncio.to_thread(client.get,image,8_000_000)
                        with Image.open(io.BytesIO(raw)) as im:
                            if im.width*im.height>30_000_000:raise ValueError('图片像素超过限制')
                            width,height=im.size;im.verify()
                            result.update(image_verified=True,image_width=width,image_height=height)
                    except Exception as error:result['image_error']=safe(error)[:500]
                state='available' if record.complete() and result.get('image_verified') else 'partial'
                message='已取得有效作品资料'+('及可解码封面' if result['image_verified'] else '；封面下载未通过')
            elif mode=='actor':
                if not query:raise StudioError('请输入需要测试的公开演员艺名')
                if 'actor' not in getattr(adapter,'capabilities',set()):raise SourceError('unsupported','此来源不支持演员姓名搜索')
                data=await asyncio.to_thread(adapter.actor_search,query);actors=[a for a in data.get('actors',[]) if isinstance(getattr(a,'name',None),str) and a.name.strip()]
                if not actors:raise SourceError('actor_not_found','查询已完成，但没有返回演员候选')
                result={'source':key,'actors':[a.name for a in actors[:20]],'actors_saved':False};state='available';message='已返回真实演员候选；未添加到演员库'
            else:raise StudioError('请选择番号或演员测试')
            self.multi.health(key,state,message,group=args.get('group'));ctx.progress(1,1,message)
            return outcome({**result,'mode':mode,'status':state,'message':message,'success':True})
        except SourceError as error:
            self.multi.health(key,error.kind,str(error),error.status,group=args.get('group'));ctx.progress(1,1,str(error))
            return outcome({'source':key,'mode':mode,'status':error.kind,'message':safe(error),'http_status':error.status,'success':False,
                            'accessed':accessed or error.kind in {'not_found','mismatch','parse_error'},'parsed':False,'works_saved':False})
        except (StudioError,TaskCancelled):raise
        except Exception as error:
            import logging
            logging.getLogger(__name__).exception('资料源测试解析异常：%s',key)
            message='来源请求或解析失败：'+str(error)[:400]
            self.multi.health(key,'parse_error',message,group=args.get('group'));ctx.progress(1,1,message)
            return outcome({'source':key,'mode':mode,'status':'parse_error','message':message,'success':False,'works_saved':False})
        finally:STANDARD_HTTP.reset(token)
