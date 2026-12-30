"""Bounded original-cover lookup with pixel checks and preservation on failure."""
import time,json,logging
from urllib.parse import urlsplit
from .images import ImageError
from .cover_quality import dimensions,acceptable
from .metasources.base import SourceError
from .metasources.identity import query_code
from .task_hub import TaskCancelled
from .work_route import WorkRoute
LOGGER=logging.getLogger('av.online')

class CoverResolver:
    def __init__(self,tools):self.tools=tools;self.multi=tools.multi

    async def resolve(self,ctx,code,seconds=45,refresh=False,upgrade_only=False):
        tools=self.tools;multi=self.multi;deadline=time.monotonic()+seconds
        cached,quality=await multi.invoke(ctx,lambda:(tools.images.local_file(code),tools.images.quality(code)),deadline)
        original_quality=quality;changed=False
        if cached and quality['level']=='high':
            return {'available':True,'cached':True,'changed':False,'quality':quality,'attempted_sources':[],
                    'message':'已保留本地有效的高清封面，无需重新下载。'}
        if cached and not refresh and not upgrade_only:return {'available':True,'cached':True,'changed':False,'quality':quality,'attempted_sources':[]}
        with tools.db.connect() as con:
            row=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
            if row is None:raise ImageError('作品不存在')
            work=dict(row)
            candidates=[dict(r) for r in con.execute('SELECT source,detail_url,large_cover_url,cover_url FROM work_sources WHERE code=?',(code,))]
        overrides=json.loads(work.get('metadata_overrides') or '{}')
        if {'cover_url','large_cover_url'}.intersection(overrides):
            if cached:return {'available':True,'cached':True,'changed':False,'quality':quality,'attempted_sources':[],'message':'手动指定的封面已保留。'}
            raise ImageError('手动指定的封面不可用，已保留手动设置')
        large=await multi.invoke(ctx,lambda:tools.images.cached_file(code,'large'),deadline)
        if large:
            try:
                from .cover_quality import inspect_file
                local_quality=inspect_file(large[0])
                if acceptable((local_quality['width'],local_quality['height']),quality,True):
                    image_record=tools.db.image_record(code,'large')
                    class LocalImage:
                        def fetch(self,*args):return large[0].read_bytes()
                    await multi.invoke(ctx,lambda:tools.replace_source_cover(code,image_record['downloaded_url'],{'source':'local-cache','url':work['detail_url']},LocalImage(),replace_manual=refresh,upgrade_only=True),deadline)
                    return {'available':True,'cached':False,'changed':True,'quality':tools.images.quality(code),'previous_quality':quality,'attempted_sources':[],'message':'已使用本地缓存的更清晰原图，无需重新下载。'}
            except TaskCancelled:raise
            except (ImageError,OSError,ValueError):pass
        if not tools.settings.get().download_images:raise ImageError('图片下载已关闭，未自动请求封面')
        config=multi.configuration()
        client=multi.http(config);tried=set();sources=[];errors=[]
        old_record=tools.db.image_record(code,'cover') or {};old_url=old_record.get('downloaded_url','')

        def rejected(source,error,url='',stage='lookup'):
            kind=getattr(error,'kind','')
            if not kind:
                kind='invalid_image' if stage=='image' else 'lookup_failed'
            host=urlsplit(url).hostname or ''
            item={'source':source,'stage':stage,'kind':kind,'host':host,'http_status':getattr(error,'status',None),'message':str(error)[:200]}
            if item not in errors:errors.append(item)
            LOGGER.info('Cover rejected code=%s source=%s stage=%s kind=%s host=%s detail=%s',code,source,stage,kind,host,item['message'])

        async def attempt(url,source,referer,expires=None):
            nonlocal cached,quality,changed
            expires=deadline if expires is None else expires
            if not url or not url.startswith(('http://','https://')) or url in tried or time.monotonic()>=expires:return False
            if cached and url==old_url:return source=='r18local' and not upgrade_only
            tried.add(url);ctx.progress(message='正在比较封面原图：'+query_code(code)+' · '+source)
            try:
                class Download:
                    def fetch(self,target,reference):
                        from .request_manager import REFRESH
                        # Filling a missing local file can reuse verified downloaded
                        # bytes even if its parent metadata task is a forced scan.
                        # Explicitly replacing a cover still refreshes that image.
                        token=REFRESH.set(bool(refresh and source!='r18local'))
                        try:
                            raw=tools.images.network_cached(target) if source=='r18local' else None
                            if raw is None:
                                origin='https://www.dmm.co.jp/' if source=='r18local' and urlsplit(target).hostname in {'pics.dmm.co.jp','pics.dmm.com'} else referer
                                raw=client.get(target,15*1024*1024,headers={'Referer':origin} if origin.startswith(('http://','https://')) else None)[0]
                            if not acceptable(dimensions(raw),quality,upgrade_only):raise SourceError('quality_insufficient','候选封面分辨率不足，已保留现图并继续其他来源')
                            return raw
                        finally:REFRESH.reset(token)
                options={'replace_manual':True} if refresh else {}
                if upgrade_only:options['upgrade_only']=True
                cached=await multi.invoke(ctx,lambda:tools.replace_source_cover(code,url,{'source':source,'url':referer},Download(),**options),expires)
                changed=True;quality=await multi.invoke(ctx,lambda:tools.images.quality(code),deadline)
                LOGGER.info('Cover saved code=%s source=%s host=%s width=%s height=%s',code,source,urlsplit(url).hostname,quality['width'],quality['height'])
                # A valid thumbnail can be retained as a fallback while looking for an original.
                return source=='r18local' or refresh and not upgrade_only or quality['level']!='thumbnail'
            except TaskCancelled:raise
            except (ImageError,SourceError,OSError,ValueError) as error:rejected(source,error,url,'image');return False

        def result():
            return {'available':True,'cached':not changed,'changed':changed,'quality':quality,'previous_quality':original_quality,'attempted_sources':sources,'source_errors':errors}

        private_deadline=min(deadline,time.monotonic()+max(1,seconds/2))
        try:private_urls=await multi.invoke(ctx,lambda:tools.images.r18_covers(code,diagnose=True),private_deadline)
        except SourceError as error:
            if error.kind!='disabled':rejected('r18local',error)
            private_urls=[]
        if private_urls:sources.append('r18local')
        if private_urls:ctx.progress(message=f'R18 离线库查询成功，找到 {len(private_urls)} 个封面地址，正在验证图片')
        for url in private_urls:
            if await attempt(url,'r18local','private-r18://work/'+query_code(code),private_deadline):return result()

        for url in (work.get('large_cover_url'),work.get('cover_url')):
            if await attempt(url,'已存来源',work.get('detail_url') or ''):return result()
        for row in candidates:
            for url in (row['large_cover_url'],row['cover_url']):
                if await attempt(url,row['source'],row['detail_url']):return result()

        trace=[]
        route=WorkRoute(multi,code)
        async for record in route.records_for(ctx,{'cover_url','large_cover_url'},seconds=max(0,deadline-time.monotonic()),report=trace):
            if record.source not in sources:sources.append(record.source)
            for url in dict.fromkeys((record.large_cover_url,record.cover_url)):
                if await attempt(url,record.source,record.source_url):return result()
        for item in trace:
            if item.get('error'):
                rejected(item['source'],SourceError(item['state'],item['error'],item.get('http_status')))
        def detail_label(item):
            if item['source']!='r18local':return item['source']
            if item['stage']=='lookup':return 'R18 离线查询'
            return 'R18 已匹配，图片服务器 '+(item['host'] or '未知')
        detail=' · '.join(dict.fromkeys(detail_label(e)+'：'+e['message'] for e in errors[:8]))
        if cached:
            message='已保存可用封面；来源暂未提供更高分辨率原图。' if changed else '未找到分辨率更高的可用原图，已保留当前封面。' if upgrade_only else '未找到其他可用封面，已保留当前封面。'
            return {**result(),'message':message+(' '+detail if detail else '')}
        image_failures=[item for item in errors if item['stage']=='image']
        if image_failures:
            verification={'invalid_image','quality_insufficient','parse_error'}
            reason='已找到封面 URL，但图片验证未通过' if all(x['kind'] in verification for x in image_failures) else '已找到封面 URL，但远程图片下载失败'
        else:reason='未找到可用封面'
        message=query_code(code)+'：'+reason+('，原有资料已保留。' if refresh else '，已记录并继续下一部。')
        warnings=ctx.data.setdefault('cover_warnings',[])
        detail=detail or '可用来源未提供封面'
        message+=' '+detail
        if not any(w.get('code')==code for w in warnings):warnings.append({'code':code,'message':message,'reason':detail,'sources':errors})
        ctx.progress(message=message,cover_warnings=warnings);raise ImageError(message)
