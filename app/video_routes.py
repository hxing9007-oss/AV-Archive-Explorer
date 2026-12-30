from __future__ import annotations

import sqlite3
from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse,RedirectResponse
from pydantic import BaseModel, Field

from .config import ROOT


class FileInput(BaseModel):
    name: str=Field(max_length=1000)
    file_id: str=Field(default='',max_length=200)
    code: str=Field(default='',max_length=80)
    official_url: str=Field(default='',max_length=8192)
    media_url: str=Field(default='',max_length=8192)
    media_type: str=Field(default='auto',pattern='^(auto|mp4|hls|webm)$')
    user_id: str=Field(default='',max_length=200)
    size: int=Field(default=0,ge=0,le=2**63-1)


class ImportInput(BaseModel):
    text: str=Field(max_length=5_000_000)
    format: str=Field(pattern='^(json|csv)$')


class BindInput(BaseModel):
    video_id: int
    replace: bool=False
    confirmed: bool=False
    method: str=Field(default='manual',pattern='^(manual|matched)$')


class PlaybackReport(BaseModel):
    state: str=Field(pattern='^(playable|playback_failed)$')


def install_video_routes(app):
    def service(): return app.state.videos

    def call(fn,*args,**kwargs):
        try: return fn(*args,**kwargs)
        except LookupError as error: raise HTTPException(404,str(error)) from error
        except (ValueError,sqlite3.IntegrityError) as error:
            raise HTTPException(422,str(error) if isinstance(error,ValueError) else '记录冲突，请选择已有文件') from error

    @app.get('/play/{code}',include_in_schema=False)
    @app.get('/works/{code}',include_in_schema=False)
    def page(code: str):
        call(service().require_work,code)
        return FileResponse(ROOT/'templates/video.html',headers={'Cache-Control':'no-store'})

    @app.get('/guide',include_in_schema=False)
    @app.get('/video-guide',include_in_schema=False)
    def guide():
        return RedirectResponse('/',status_code=307)

    @app.get('/api/videos/status')
    def status(): return service().status()

    @app.get('/api/videos/files')
    def files(q: str=Query('',max_length=200),page: int=Query(1,ge=1),page_size: int=Query(30,ge=1,le=100)):
        escaped=q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        with service().db.connect() as con:
            where="source_id IS NULL AND (name LIKE ? ESCAPE '\\' OR code LIKE ? ESCAPE '\\')"; args=['%'+escaped+'%']*2
            count=con.execute('SELECT COUNT(*) FROM video_files WHERE '+where,args).fetchone()[0]
            rows=con.execute('SELECT * FROM video_files WHERE '+where+' ORDER BY id DESC LIMIT ? OFFSET ?',[*args,page_size,(page-1)*page_size])
            return {'items':[service().public(row) for row in rows],'total':count,'page':page,'page_size':page_size}

    @app.post('/api/videos/import')
    def import_files(data: ImportInput): return call(service().import_list,data.text,data.format)

    @app.post('/api/videos/files',status_code=201)
    def save_file(data: FileInput):
        video_id=call(service().save_file,data.model_dump())
        return service().public(service().file(video_id))

    @app.put('/api/videos/files/{video_id}')
    def update_file(video_id: int,data: FileInput):
        # Empty secret fields mean preserve, explicit removal has its own POST action.
        old=call(service().file,video_id); record=data.model_dump()
        if old.get('source_id'): raise HTTPException(422,'旧来源记录仅保留数据，请另行绑定本地文件')
        for key in ('media_url','user_id'):
            if not record[key]: record[key]=old[key]
        call(service().save_file,record,video_id)
        return service().public(service().file(video_id))

    @app.post('/api/videos/files/{video_id}/clear-media')
    def clear_media(video_id: int):
        call(service().file,video_id)
        with service().db.connect() as con:
            con.execute("UPDATE video_files SET media_url='',user_id='',verification_status='unverified',verification_message='',verified_at=NULL WHERE id=?",(video_id,))
        return {'message':'媒体直链与用户 ID 已清除；官方链接及关联保留'}

    @app.post('/api/videos/files/{video_id}/verify')
    def verify(video_id: int): return call(service().verify,video_id)

    @app.get('/api/videos/works/{code}')
    def work(code: str):
        return {'work':call(service().require_work,code),'bindings':call(service().bindings,code),
                'candidates':call(service().candidates,code)}

    @app.post('/api/videos/works/{code}/bindings')
    def bind(code: str,data: BindInput):
        if not data.confirmed: raise HTTPException(428,'请先确认文件名及目标作品，未确认不会绑定')
        return call(service().bind,code,data.video_id,data.replace,data.method)

    @app.delete('/api/videos/works/{code}/bindings/{link_id}')
    def unbind(code: str,link_id: int):
        call(service().linked_file,code,link_id)
        with service().db.connect() as con: con.execute('DELETE FROM work_video_links WHERE id=?',(link_id,))
        return {'message':'已解除关联，云盘原文件及本地文件记录保留'}

    @app.post('/api/videos/works/{code}/bindings/{link_id}/source')
    async def source(code: str,link_id: int):
        record=call(service().linked_file,code,link_id)
        if record.get('source_id'): raise HTTPException(410,'此来源已停用，记录与历史保留，请绑定本地文件')
        if record.get('local_path'): return {'state':'attempt','url':'/api/library/videos/'+str(record['id'])+'/stream','media_type':'auto','video_id':record['id'],'history':app.state.library.public_video(record)['history']}
        if not record['media_url']:
            return JSONResponse({'state':'no_media','message':'未绑定可播放文件，请添加本地视频或合法媒体地址'},status_code=409)
        # Actual playback events are authoritative; the server never proxies signed media URLs.
        return {'state':'attempt','url':record['media_url'],'media_type':record['media_type']}

    @app.post('/api/videos/works/{code}/bindings/{link_id}/report')
    def report(code: str,link_id: int,data: PlaybackReport):
        record=call(service().linked_file,code,link_id)
        call(service().report,record['id'],data.state,'浏览器已开始播放' if data.state=='playable' else '浏览器无法播放：请检查授权、有效期、CORS、格式与编码，或使用官方页面')
        return {'state':data.state}

    # Explicit retirement prevents stale clients from using the former credential/private-API flow.
    @app.api_route('/api/openlist/{path:path}',methods=['GET','POST','PUT','DELETE'])
    @app.api_route('/api/cloud/{path:path}',methods=['GET','POST','PUT','DELETE'])
    @app.api_route('/api/play_local/{path:path}',methods=['GET','POST'])
    def retired(path: str):
        raise HTTPException(410,'旧存储功能已取消；原数据保留，请使用本地视频与作品详情')
