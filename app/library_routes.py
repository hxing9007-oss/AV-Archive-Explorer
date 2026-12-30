from __future__ import annotations

import base64
from pathlib import Path

from fastapi import HTTPException,Query,Request,Header
from fastapi.responses import FileResponse,JSONResponse,Response
from pydantic import BaseModel,Field,ConfigDict

from .config import ROOT
from .metadata import MetadataError


class LocalInput(BaseModel):
    path:str=Field(max_length=4096)
    code:str=Field(default='',max_length=100)


class WorkEdit(BaseModel):
    title:str=Field(min_length=1,max_length=4000)
    title_zh:str=Field(default='',max_length=4000)
    title_ja:str=Field(default='',max_length=4000)
    description:str=Field(default='',max_length=30000)
    release_date:str=Field(default='',max_length=100)
    duration:str=Field(default='',max_length=100)
    studio:str=Field(default='',max_length=500)
    publisher:str=Field(default='',max_length=500)
    director:str=Field(default='',max_length=500)
    series:str=Field(default='',max_length=1000)
    catalog_code:str=Field(default='',max_length=100)
    performers:list[str]=Field(default_factory=list,max_length=100)
    genres:list[str]=Field(default_factory=list,max_length=100)


class ProgressInput(BaseModel):
    position:float=Field(ge=0,le=10_000_000)
    duration:float|None=Field(default=None,gt=0,le=10_000_000)
    completed:bool=False
    sequence:int=Field(default=0,ge=0,le=9_000_000_000_000_000)
    width:int|None=Field(default=None,ge=1,le=20000)
    height:int|None=Field(default=None,ge=1,le=20000)


class FavoriteInput(BaseModel):favorite:bool
class CoverInput(BaseModel):content:str=Field(max_length=21_000_000)
class SampleRequest(BaseModel):force:bool=False;cache_all:bool=True
class SampleViewerCancel(BaseModel):viewer:str=Field(pattern=r'^[a-f0-9-]{32,36}$')
class SourceInput(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    base_url:str=Field(max_length=4096)
    kind:str=Field(default='html',pattern='^(html|json)$')
    search_template:str=Field(default='',max_length=4096)
    items_path:str=Field(default='',max_length=200)
    field_map:dict=Field(default_factory=dict)
    enabled:bool=True
    permitted:bool=False
class PreviewInput(BaseModel):
    code:str
    url:str=Field(max_length=4096)
    source_id:int|None=None
    confirmed:bool=False
    force:bool=False
class SearchInput(BaseModel):
    code:str
    query:str=Field(min_length=1,max_length=500)
    source_id:int|None=None
    mode:str=Field(default='code',pattern='^(code|title)$')
class CandidateInput(BaseModel):code:str;record:dict
class ApplyInput(BaseModel):
    fields:list[str]|None=None
    edits:dict=Field(default_factory=dict)
    confirmed:bool=False
    allow_mismatch:bool=False
    include_cover:bool=True
    include_description:bool=True
class BatchInput(BaseModel):codes:list[str]=Field(min_length=1,max_length=1000);source_id:int|None=None
class ControlInput(BaseModel):action:str=Field(pattern='^(pause|resume|cancel)$')
class MetadataConfig(BaseModel):
    default_source_id:int|None=None
    auto_code:bool=True
    auto_cover:bool=True
    auto_description:bool=True
    workers:int=Field(default=1,ge=1,le=3)
    interval:float=Field(default=1,ge=.8,le=10)


def install_library_routes(app):
    def library():return app.state.library
    def meta():return app.state.metadata
    def call(fn,*args,**kwargs):
        try:return fn(*args,**kwargs)
        except LookupError as error:raise HTTPException(404,str(error)) from None
        except ValueError as error:raise HTTPException(422,str(error)) from None
        except OSError:raise HTTPException(409,'本地文件或数据目录不可访问，请核对路径和读写权限') from None

    @app.exception_handler(MetadataError)
    async def metadata_error(request,error):return JSONResponse({'detail':str(error)},status_code=error.status)

    @app.get('/api/library/works/{code}')
    def work(code:str):return call(library().work,code)
    @app.post('/api/library/works/{code}/detail-cache',status_code=202)
    async def start_detail_cache(code:str):
        identity=call(app.state.catalog.require_code,code)
        return app.state.detail_cache.start(identity)
    @app.get('/api/library/works/{code}/detail-cache')
    def detail_cache(code:str):
        identity=call(app.state.catalog.require_code,code)
        return app.state.detail_cache.status(identity)
    @app.get('/api/library/works/{code}/samples')
    async def samples(code:str,diagnostics:bool=True):return await __import__('asyncio').to_thread(app.state.samples.status,code,diagnostics)
    @app.post('/api/library/works/{code}/samples/fetch',status_code=202)
    async def fetch_samples(code:str,data:SampleRequest):return await app.state.samples.start(code,data.force,False,data.cache_all)
    @app.post('/api/library/works/{code}/samples/cancel')
    def cancel_sample_viewer(code:str,data:SampleViewerCancel):return app.state.samples.cancel_viewer(code,data.viewer)
    @app.get('/api/library/works/{code}/samples/{position}')
    async def sample_image(code:str,position:int,request:Request,upgrade:bool=False,viewer:str|None=Header(default=None,alias='X-Sample-Viewer',pattern=r'^[a-f0-9-]{32,36}$'),local_only:bool=False):
        import asyncio
        from threading import Event
        if local_only:
            path,mime=await asyncio.to_thread(app.state.samples.cached_image,code,position)
            return FileResponse(path,media_type=mime,headers={'Cache-Control':'private, max-age=300','X-Content-Type-Options':'nosniff'})
        cancelled=app.state.samples.viewer_event(code,viewer) if viewer else Event()
        operation=asyncio.create_task(asyncio.to_thread(app.state.samples.get,code,position,False,cancelled,upgrade))
        try:
            while not operation.done():
                await asyncio.wait({operation},timeout=.08)
                if await request.is_disconnected():
                    cancelled.set();operation.cancel();return Response(status_code=499)
            path,mime=await operation
            return FileResponse(path,media_type=mime,headers={'Cache-Control':'private, max-age=86400','X-Content-Type-Options':'nosniff'})
        except asyncio.CancelledError:
            cancelled.set();operation.cancel();raise
    @app.put('/api/library/works/{code}')
    def edit_work(code:str,data:WorkEdit):return call(library().update,code,data.model_dump())
    @app.put('/api/library/works/{code}/favorite')
    def favorite(code:str,data:FavoriteInput):
        call(library().favorite,code,data.favorite);return {'favorite':data.favorite}
    @app.get('/api/library/works/{code}/cover')
    def cover(code:str,request:Request):
        work=app.state.db.image_work(code)
        if not work:raise HTTPException(404,'作品不存在')
        code=work['code']
        cached=app.state.jobs.images.local_file(code,'cover')
        if cached:
            path,mime=cached
            try:stat=path.stat()
            except OSError:pass
            else:
                response=FileResponse(path,media_type=mime,stat_result=stat,headers={'Cache-Control':'private, no-cache'})
                validators={part.strip().removeprefix('W/') for part in request.headers.get('if-none-match','').split(',')}
                if response.headers['etag'] in validators or '*' in validators:
                    return Response(status_code=304,headers={key:response.headers[key] for key in ('etag','cache-control','last-modified')})
                return response
        previous=app.state.jobs.images.previous_thumbnail(code)
        if previous:return FileResponse(previous[0],media_type=previous[1],headers={'X-Cover-Quality':'previous-cache'})
        if app.state.settings.get().auto_confirm_rules:
            try:
                cached=app.state.actor_work_tools.cover(code)
                return FileResponse(cached[0],media_type=cached[1],headers={'Cache-Control':'private, max-age=86400'})
            except Exception:
                app.state.multi_source.logger.warning('Cover unavailable code=%s; existing metadata kept',code)
        return FileResponse(ROOT/'static/placeholder.svg',media_type='image/svg+xml',headers={'X-Cover-Status':'missing','Cache-Control':'no-store'})
    @app.put('/api/library/works/{code}/cover')
    def replace_cover(code:str,data:CoverInput):
        call(library().work,code)
        try:raw=base64.b64decode(data.content,validate=True)
        except ValueError:raise HTTPException(422,'图片编码无效') from None
        return call(library().cache_cover,code,raw)
    @app.get('/api/library/videos')
    def videos(q:str=Query('',max_length=200),page:int=Query(1,ge=1),page_size:int=Query(30,ge=1,le=100)):
        return call(library().videos,q,page,page_size)
    @app.post('/api/library/videos/local',status_code=201)
    def add_local(data:LocalInput):return call(library().register_local,data.path,data.code)
    @app.api_route('/api/library/videos/{video_id}/stream',methods=['GET','HEAD'])
    def stream(video_id:int):
        record=call(library().video,video_id)
        if not record.get('local_path'):raise HTTPException(409,'此记录不是本地视频，请绑定本地文件')
        path=Path(record['local_path'])
        if not path.is_file():raise HTTPException(404,'本地视频已移动或不可访问，请重新选择路径')
        return FileResponse(path,headers={'Cache-Control':'no-store','Content-Disposition':'inline'})
    @app.post('/api/library/videos/{video_id}/progress')
    def progress(video_id:int,data:ProgressInput):
        call(library().progress,video_id,**data.model_dump());return {'state':'saved'}
    @app.delete('/api/library/videos/{video_id}/history')
    def clear_history(video_id:int):
        call(library().clear_history,video_id);return {'state':'cleared'}
    @app.get('/api/library/cache')
    def cache_info():return library().cache_plan()[0]
    @app.post('/api/library/cache/clear')
    def clear_cache():return library().clear_cache()
    @app.get('/api/library/environment')
    def environment():return {'desktop':bool(__import__('os').environ.get('AV_DESKTOP_TOKEN')),'data_dir':str(library().db.data_dir),'version':'8.1.0'}
    @app.get('/api/metadata/config')
    def config():return meta().config()
    @app.put('/api/metadata/config')
    def save_config(data:MetadataConfig):return meta().config(data.model_dump())
    @app.get('/api/metadata/sources')
    def sources():return meta().sources()
    @app.post('/api/metadata/sources',status_code=201)
    def add_source(data:SourceInput):return meta().save_source(data.model_dump())
    @app.put('/api/metadata/sources/{source_id}')
    def save_source(source_id:int,data:SourceInput):return meta().save_source(data.model_dump(),source_id)
    @app.post('/api/metadata/sources/{source_id}/test')
    async def test_source(source_id:int):
        source=meta().source(source_id);await meta().download(source['base_url']);return {'message':'公开页面与访问规则读取通过；搜索模板需用实际查询验证'}
    @app.post('/api/metadata/preview')
    async def preview(data:PreviewInput):return await meta().preview(data.code,data.url,data.confirmed,data.source_id,data.force)
    @app.post('/api/metadata/search')
    async def search(data:SearchInput):return await meta().search(data.code,data.query,data.source_id,data.mode)
    @app.post('/api/metadata/candidate')
    def candidate(data:CandidateInput):return meta().candidate(data.code,data.record)
    @app.get('/api/metadata/previews/{preview_id}')
    def get_preview(preview_id:str):return __import__('json').loads(meta().result(preview_id)['payload'])
    @app.get('/api/metadata/previews/{preview_id}/cover')
    async def preview_cover(preview_id:str):
        try:return FileResponse(await meta().cover(preview_id))
        except Exception:return FileResponse(ROOT/'static/placeholder.svg')
    @app.post('/api/metadata/previews/{preview_id}/apply')
    async def apply(preview_id:str,data:ApplyInput):return await meta().apply(preview_id,**data.model_dump())
    @app.post('/api/metadata/tasks',status_code=202)
    async def batch(data:BatchInput):return await meta().start(data.codes,data.source_id)
    @app.get('/api/metadata/tasks/{task_id}')
    def task(task_id:str):return meta().task(task_id)
    @app.post('/api/metadata/tasks/{task_id}/control')
    def control(task_id:str,data:ControlInput):return meta().control(task_id,data.action)
