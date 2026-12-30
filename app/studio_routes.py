from __future__ import annotations
import asyncio,json,time,zipfile,sqlite3,re
import base64
from urllib.parse import urlsplit
from PIL import Image
from pathlib import Path
from uuid import uuid4
from threading import RLock
from typing import Literal
from fastapi import Request,Query,HTTPException
from fastapi.responses import FileResponse,JSONResponse,RedirectResponse,StreamingResponse,Response
from pydantic import BaseModel,ConfigDict,Field
from .config import ROOT
from . import actor_identity
from .translation_glossary import GlossaryEntry
from .database import now
from .studio_common import StudioError,audit,dumps,require_confirmation
from .studio_catalog import SearchFilters
from .metadata import MetadataError

class StrictModel(BaseModel):model_config=ConfigDict(extra='forbid')
_recent_actor_lock=RLock()
class RecentActorVisit(StrictModel):actor_id:int=Field(ge=1)
class Confirmation(StrictModel):confirmed:bool=False
class ActorFusion(Confirmation):
    add:list[int]=Field(default_factory=list,max_length=100)
    remove:list[int]=Field(default_factory=list,max_length=100)
    name:str=Field(default='',max_length=150)
    portrait_id:int|None=None
class R18UpdateRequest(StrictModel):
    source_path:str|None=Field(default=None,min_length=1,max_length=4096)
    automatic:bool=False
class SearchRequest(StrictModel):filters:SearchFilters=Field(default_factory=SearchFilters);page:int=Field(default=1,ge=1);page_size:int=Field(default=24,ge=1,le=100)
class SavedRequest(StrictModel):name:str=Field(min_length=1,max_length=100);filters:SearchFilters
class PreferenceRequest(StrictModel):
    favorite:bool|None=None
    watch_state:Literal['','unwatched','watching','want','watched']|None=None
    interested:int|None=Field(default=None,ge=-1,le=1)
    rating:float|None=Field(default=None,ge=0,le=10)
    notes:str=Field(default='',max_length=20000)
    watched_at:str|None=None
class ActorEdit(StrictModel):
    custom_name:str=Field(default='',max_length=100)
    favorite:bool|None=None;followed:bool|None=None;rating:float|None=Field(default=None,ge=0,le=10)
    notes:str=Field(default='',max_length=20000);stage_name:str=Field(default='',max_length=100)
    biography:str=Field(default='',max_length=12000);occupation:str=Field(default='',max_length=150)
    activities:str=Field(default='',max_length=5000);aliases:list[str]=Field(default_factory=list,max_length=100)
class ManualActor(Confirmation):name:str=Field(min_length=1,max_length=100);aliases:list[str]=Field(default_factory=list,max_length=100);create_new:bool=False
class PublicActorSource(StrictModel):
    name:str=Field(min_length=1,max_length=100);base_url:str=Field(max_length=4096)
    adapter:Literal['generic','avgood','javbus','javdb']='generic';kind:Literal['html','json']='html'
    search_template:str=Field(default='',max_length=4096);catalog_template:str=Field(default='',max_length=4096)
    profile_map:dict[str,str]=Field(default_factory=dict);catalog_map:dict[str,str]=Field(default_factory=dict)
    items_path:str=Field(default='',max_length=200);permitted:bool=False;enabled:bool=True
class ActorSearch(StrictModel):source_id:int;query:str=Field(min_length=1,max_length=100)
class ActorPreview(StrictModel):source_id:int;url:str=Field(max_length=4096);actor_id:int|None=None
class ActorApply(Confirmation):actor_id:int|None=None;create_new:bool=False;cache_avatar:bool=True
class OnlineRequest(StrictModel):source_id:int;page:int=Field(default=1,ge=1,le=10000);force:bool=False
class OnlineImport(Confirmation):source_id:int;codes:list[str]=Field(min_length=1,max_length=50)
class FollowRequest(Confirmation):profiles:bool=True
class LinkRequest(Confirmation):actor_id:int;remove:bool=False
class FeedbackRequest(StrictModel):action:Literal['interested','not_interested','watched','want','favorite','unfavorite','neutral']
class TagCreate(Confirmation):name:str=Field(min_length=1,max_length=150);category:str=Field(default='自定义',max_length=80)
class TagPreview(StrictModel):operation:Literal['merge','category','assign','remove_custom','alias'];names:list[str]=Field(min_length=1,max_length=100);target:str=Field(default='',max_length=150);category:str=Field(default='',max_length=80);codes:list[str]=Field(default_factory=list,max_length=1000)
class TaskControl(StrictModel):action:Literal['pause','resume','cancel','retry'];site_token:str=''
class LinkCheck(Confirmation):codes:list[str]=Field(min_length=1,max_length=30)
class BackupRequest(StrictModel):include_images:bool=True
class RestoreRequest(Confirmation):preview_id:str;phrase:str=''
class EnrichRequest(StrictModel):codes:list[str]=Field(min_length=1,max_length=1000);source_id:int|None=None;missing_only:bool=True
class EnrichApply(Confirmation):fields:list[str]=Field(min_length=1,max_length=20);edits:dict=Field(default_factory=dict);allow_mismatch:bool=False
class AvatarRequest(StrictModel):actor_ids:list[int]|None=Field(default=None,max_length=500);force:bool=False
class AvatarSourceSwitch(StrictModel):enabled:bool
class AvatarUpload(StrictModel):content:str=Field(max_length=12_000_000)
class AutoActor(StrictModel):
    name:str=Field(min_length=1,max_length=100)
    name_zh:str='';name_ja:str='';aliases:list[str]=Field(default_factory=list,max_length=100)
    actor_id:int|None=None;create_new:bool=False
class ActorChoice(StrictModel):task_id:str;candidate:int=Field(ge=0)
class WorkLookup(StrictModel):
    code:str=Field(default='',max_length=500);q:str=Field(default='',max_length=500)
    mode:Literal['code','title','actor']='code';page:int=Field(default=1,ge=1,le=1000)
    force:bool=False;allow_local:bool=False
    query_mode:Literal['quick','smart']|None=None
    group:Literal['commercial','amateur','uncensored']|None=None
class OnlineCredentials(StrictModel):
    javinfo_key:str|None=Field(default=None,max_length=1000)
    dmm_api_id:str|None=Field(default=None,max_length=1000)
    dmm_affiliate_id:str|None=Field(default=None,max_length=1000)
class ActorWorksRequest(StrictModel):page:int=Field(default=1,ge=1,le=1000)
class WorkAdd(Confirmation):
    preview_id:str=Field(min_length=1,max_length=100)
    actor_id:int|None=Field(default=None,ge=1)
    actor_name:str=Field(default='',max_length=100)
    create_new:bool=False
class WorkDeletePreview(StrictModel):
    kind:Literal['tags','prefix','codes']='tags';mode:Literal['include','exclude']='include'
    tags:list[str]=Field(default_factory=list,max_length=100);prefix:str=Field(default='',max_length=40)
    prefixes:list[str]=Field(default_factory=list,max_length=100)
    codes:list[str]=Field(default_factory=list,max_length=500)
    actor_id:int|None=Field(default=None,ge=1)
class SourceOrder(StrictModel):priority:list[str]=Field(min_length=1,max_length=100)
class ManagedSource(StrictModel):
    group:Literal['commercial','amateur','uncensored']|None=None
    name:str=Field(min_length=1,max_length=100);base_url:str=Field(max_length=4096)
    enabled:bool=True;permitted:bool=False;kind:Literal['html','json']='html'
    lookup_template:str=Field(default='',max_length=4096);search_template:str=Field(default='',max_length=4096)
    actor_search_template:str=Field(default='',max_length=4096);catalog_template:str=Field(default='',max_length=4096)
    items_path:str=Field(default='',max_length=200);actor_items_path:str=Field(default='',max_length=200)
    field_map:dict[str,str]=Field(default_factory=dict);profile_map:dict[str,str]=Field(default_factory=dict);catalog_map:dict[str,str]=Field(default_factory=dict)
    has_more_path:str=Field(default='',max_length=200);total_path:str=Field(default='',max_length=200)
class ActorWorkSync(StrictModel):
    mode:Literal['quick','deep']='quick'
    max_items:int|None=Field(default=None,ge=1,le=5000)
class WorkActorSelection(StrictModel):key:str;actor_id:int|None=None;create_new:bool=False
class WorkActorImport(Confirmation):
    selections:list[WorkActorSelection]=Field(min_length=1,max_length=100)
    import_work:bool=False
class SourceTestRequest(StrictModel):mode:Literal['code','actor']='code';query:str=Field(min_length=1,max_length=500);group:Literal['commercial','amateur','uncensored']|None=None
class SourceCandidate(StrictModel):adapter_id:str='';source:ManagedSource;mode:Literal['code','actor']='code';query:str=Field(min_length=1,max_length=500)
class SourceCommit(Confirmation):preview_id:str;enabled:bool=True
class SourceToggle(StrictModel):enabled:bool
class EnrichmentSettings(StrictModel):
    enabled:bool=True;default_mode:Literal['quick','smart']='smart';threshold:float=Field(default=85,ge=0,le=100)
    max_sources:int=Field(default=4,ge=1,le=16);total_timeout:float=Field(default=30,ge=3,le=180);optional_fields:bool=False
    core_fields:list[str]=Field(default_factory=lambda:['title','cover_url','release_date','actors','genres'],max_length=15)
    weights:dict[str,float]=Field(default_factory=lambda:{'title':25,'cover_url':20,'release_date':15,'actors':20,'genres':15,'studio':2,'duration':2,'series':1})
class CatalogScan(StrictModel):force:bool=False
class CatalogTagsInput(StrictModel):preview_id:str=Field(min_length=1,max_length=100)
class CatalogLookup(CatalogTagsInput):codes:list[str]=Field(min_length=1,max_length=20)
class CatalogImport(Confirmation):
    preview_id:str=Field(min_length=1,max_length=100);codes:list[str]=Field(min_length=1,max_length=500)
class PortraitChoice(Confirmation):preview_id:str;candidate_id:str
class PortraitSearch(StrictModel):all_sources:bool=False
class ApplicationSettings(StrictModel):proxy:str=Field(default='',max_length=500)
class DetailCoverPreference(StrictModel):hidden:bool=Field(strict=True)
class TimelineViewPreference(StrictModel):mode:Literal['depth','compact']
class PrivateSourceSettings(StrictModel):name:str=Field(default='R18 私人资料库',max_length=100);database_path:str=Field(default='',max_length=4096);enabled:bool=True
class GroupSettings(StrictModel):enabled:bool|None=None;priority:list[str]|None=None;source:str|None=None;source_enabled:bool|None=None;remove:bool=False
class SummarySettings(StrictModel):
    enabled:bool=True;endpoint:str='http://127.0.0.1:11434';model:str='hy-mt2:1.8b';timeout:int=Field(default=90,ge=3,le=90)
    titles_enabled:bool|None=None
    max_sources:int=Field(default=8,ge=1,le=16);source_timeout:int=Field(default=45,ge=5,le=120);generate_japanese:bool=True

def install_studio_routes(app):
    @app.exception_handler(StudioError)
    async def studio_error(request,error):return JSONResponse({'detail':str(error)},status_code=error.status)
    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error(request,error):return JSONResponse({'detail':'记录或关联已发生变化，请重新读取并确认，原数据已保留'},status_code=409)
    def service(name):return getattr(app.state,name)
    @app.get('/api/studio/network-protection')
    def network_protection():return service('network_protection').status()
    @app.put('/api/studio/network-protection')
    def configure_network_protection(values:dict):
        try:return service('network_protection').config(values)
        except (TypeError,ValueError) as error:raise StudioError('网络保护配置无效：'+str(error),422) from None
    @app.post('/api/studio/network-protection/recheck')
    def recheck_network_protection(site:str=Query(min_length=1,max_length=253),confirmed:bool=False):
        try:return service('network_protection').recheck(site,confirmed)
        except ValueError as error:raise StudioError(str(error),422) from None
    def catalog():return service('catalog')
    def actors():return service('actor_center')
    def tasks():return service('task_hub')
    @app.get('/api/studio/public-sources')
    def public_source_list():return service('source_admin').inventory()
    @app.get('/api/studio/public-sources/access-status')
    def public_source_access_status():return service('source_admin').access_status()
    @app.get('/api/studio/public-sources/mapping')
    def public_source_mapping(q:str=Query('',max_length=100),maker:str=Query('',max_length=80),
                              confidence:Literal['','high','uncertain']='',minimum:int=Query(0,ge=0),
                              conflicts:bool=False,sort:Literal['works','confidence','prefix']='works',page:int=Query(1,ge=1)):
        from .source_mapping import mapping
        return mapping(service('source_admin'),q,maker,confidence,minimum,conflicts,sort,page)
    @app.get('/api/studio/public-sources/identify')
    def public_source_identify(q:str=Query(...,min_length=1,max_length=100)):
        from .source_mapping import inspect
        return inspect(service('source_admin'),q)
    @app.post('/api/studio/public-sources/check-add',status_code=202)
    async def public_source_check(data:SourceCandidate):return await tasks().start('source_candidate_check',data.model_dump(exclude_unset=True))
    @app.post('/api/studio/public-sources/add',status_code=201)
    def public_source_add(data:SourceCommit):return service('source_admin').add(data.preview_id,data.enabled,data.confirmed)
    @app.put('/api/studio/public-sources/{key}/enabled')
    def public_source_toggle(key:str,data:SourceToggle):return service('source_admin').toggle(key,data.enabled)
    @app.put('/api/studio/public-sources/{key}')
    def public_source_edit(key:str,data:ManagedSource):return service('source_admin').edit(key,data.model_dump())
    @app.get('/api/studio/enrichment-settings')
    def enrichment_settings():
        from .metasources.quality import policy
        return policy(service('multi_source').configuration())
    @app.put('/api/studio/enrichment-settings')
    def enrichment_save(data:EnrichmentSettings):
        from .metasources.quality import policy
        multi=service('multi_source')
        with multi.db.maintenance_lock,multi.lock:
            config=multi.configuration();config['enrichment']=data.model_dump();config['enrichment']=policy(config)
            multi.backups.create(False,'before-enrichment-settings');multi._write_configuration(config)
        return config['enrichment']
    @app.get('/api/studio/works/{code}/metadata-quality')
    def work_metadata_quality(code:str):
        from .metasources.quality import assess,policy
        multi=service('multi_source');record=multi.local_record(catalog().require_code(code));payload=multi.merge(code,[record])
        with service('db').connect() as con:rows=con.execute('SELECT * FROM source_observations WHERE code=? ORDER BY fetched_at DESC',(code,)).fetchall()
        sources={};conflicts=[]
        for row in rows:
            value=json.loads(row['value_json']);field=row['field']
            if value==payload.get(field):sources.setdefault(field,{'source':row['source'],'url':row['source_url'],'fetched_at':row['fetched_at']})
            elif field not in {'actors','genres','tags'}:conflicts.append({'field':field,'candidate':value,'source':row['source'],'url':row['source_url']})
        return {'quality':assess(payload,policy(multi.configuration())),'field_sources':sources,'conflicts':conflicts}
    @app.get('/api/studio/private-source')
    def private_source_status():return service('multi_source').private_sources.status()
    @app.get('/api/studio/private-source/update')
    def r18_update_status():return service('r18_updater').status()
    @app.get('/api/studio/private-source/update/check')
    def r18_official_check():return service('r18_updater').check_official()
    @app.post('/api/studio/private-source/update')
    async def r18_update_start(data:R18UpdateRequest):
        if data.automatic==bool(data.source_path):raise StudioError('请选择官方更新或指定一个本地文件',422)
        hub=service('task_hub')
        for context in hub.contexts.values():
            if context.data['kind']=='r18_update' and context.data['state'] in {'queued','running','paused','cancelling'}:return context.data
        return await hub.start('r18_update',data.model_dump())
    @app.put('/api/studio/private-source')
    def private_source_save(data:PrivateSourceSettings):return service('multi_source').private_sources.save(**data.model_dump())
    @app.post('/api/studio/private-source/check')
    def private_source_check():return service('multi_source').private_sources.status()
    @app.get('/api/studio/database-browser')
    def database_browser_overview(identity:Literal['library','r18']|None=None,statistics:bool=True):
        return service('database_browser').overview(identity,statistics)
    @app.get('/api/studio/database-browser/{identity}/rows')
    def database_browser_rows(identity:Literal['library','r18'],table:str=Query(min_length=1,max_length=100),cursor:int=Query(0,ge=0),q:str=Query('',max_length=100),page_size:int=Query(20,ge=1,le=50)):
        return service('database_browser').browse(identity,table,cursor,q,page_size)
    @app.get('/api/studio/database-browser/{identity}/record')
    def database_browser_record(identity:Literal['library','r18'],table:str=Query(min_length=1,max_length=100),row_id:int=Query(ge=1)):
        return service('database_browser').record(identity,table,row_id)
    @app.get('/api/studio/detail-cover-settings')
    def detail_cover_settings():return service('detail_covers').get()
    @app.put('/api/studio/detail-cover-settings')
    async def save_detail_cover_settings(data:DetailCoverPreference):return await service('detail_covers').update(data.hidden)
    @app.get('/api/studio/detail-cover-events')
    async def detail_cover_events(request:Request):
        return StreamingResponse(service('detail_covers').events(request),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
    @app.get('/api/studio/sample-visibility-settings')
    def sample_visibility_settings():return service('sample_visibility').get()
    @app.put('/api/studio/sample-visibility-settings')
    async def save_sample_visibility_settings(data:DetailCoverPreference):return await service('sample_visibility').update(data.hidden)
    @app.get('/api/studio/sample-visibility-events')
    async def sample_visibility_events(request:Request):
        return StreamingResponse(service('sample_visibility').events(request),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
    @app.get('/api/studio/actor-avatar-settings')
    def actor_avatar_settings():return service('actor_avatar_settings').get()
    @app.put('/api/studio/actor-avatar-settings')
    async def save_actor_avatar_settings(data:DetailCoverPreference):return await service('actor_avatar_settings').update(data.hidden)
    @app.get('/api/studio/actor-avatar-events')
    async def actor_avatar_events(request:Request):
        return StreamingResponse(service('actor_avatar_settings').events(request),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
    @app.get('/center',include_in_schema=False)
    @app.get('/center/{section}',include_in_schema=False)
    @app.get('/center/actors/{actor_id}',include_in_schema=False)
    def page(request:Request,section:str='home',actor_id:int|None=None):
        tab=request.query_params.get('tab')
        if tab in {'health','media-health','private'} and request.url.path in {'/center','/center/settings'}:
            path='/center/epoch/theater/database-health'
            if tab=='private' or request.query_params.get('view')=='private':
                path+='?view=private'
            return RedirectResponse(path,status_code=307)
        if section in {'releases','discovery'}:return RedirectResponse('/center/works',status_code=307)
        if section=='tasks':return RedirectResponse('/center/actors',status_code=307)
        if section=='tags':return RedirectResponse('/center/works',status_code=307)
        if section=='ai':return RedirectResponse('/center/home',status_code=307)
        return FileResponse(ROOT/'templates/studio.html',headers={'Cache-Control':'no-store'})
    @app.get('/api/studio/overview')
    def overview():
        with service('db').connect() as con:
            counts={key:con.execute(sql).fetchone()[0] for key,sql in {
                'works':'SELECT COUNT(*) FROM works','actors':'SELECT COUNT(*) FROM actors WHERE deleted_at IS NULL',
                'favorites':'SELECT COUNT(*) FROM works WHERE favorite=1','followed':'SELECT COUNT(*) FROM actor_profiles ap JOIN actors a ON a.id=ap.actor_id WHERE ap.followed=1 AND a.deleted_at IS NULL',
                'want':"SELECT COUNT(*) FROM work_preferences WHERE watch_state='want'",'rated':'SELECT COUNT(*) FROM work_preferences WHERE rating IS NOT NULL'}.items()}
        return {'counts':counts,'recent':catalog().search(SearchFilters(sort='latest'),size=6)['items'],
                'favorites':catalog().search(SearchFilters(favorite=True),size=6)['items'],
                'requires_restart':getattr(app.state,'restart_required',False)}
    def recent_actor_rows(ids):
        rows=[]
        for identity in ids:
            try:
                actor=actors().get(identity)
                if not actor.get('deleted_at'):rows.append({'id':identity,'name':actor.get('display_name_zh') or actor.get('display_name') or actor['name']})
            except StudioError:continue
        return rows
    def recent_actor_ids():
        path=service('db').path.parent/'recent_actors.json'
        try:
            ids=json.loads(path.read_text('utf-8'))
            return list(dict.fromkeys(i for i in ids if type(i) is int and i>0))[:5] if isinstance(ids,list) else []
        except (OSError,ValueError):return []
    @app.get('/api/studio/recent-actors')
    def recent_actors():
        with _recent_actor_lock:return recent_actor_rows(recent_actor_ids())
    @app.post('/api/studio/recent-actors')
    def visit_actor(data:RecentActorVisit):
        actor=actors().get(data.actor_id)
        if actor.get('deleted_at'):raise StudioError('演员已在回收站。',409)
        with _recent_actor_lock:
            rows=recent_actor_rows([data.actor_id,*[i for i in recent_actor_ids() if i!=data.actor_id]][:5]);path=service('db').path.parent/'recent_actors.json';temporary=path.with_suffix('.tmp');temporary.write_text(dumps([r['id'] for r in rows]),'utf-8');temporary.replace(path);return rows
    @app.post('/api/studio/search')
    def search(data:SearchRequest):return catalog().search(data.filters,data.page,data.page_size)
    @app.post('/api/studio/search/selection')
    def search_selection(filters:SearchFilters):return catalog().selected_codes(filters)
    @app.get('/api/studio/searches')
    def searches():return catalog().saved()
    @app.post('/api/studio/searches',status_code=201)
    def save_search(data:SavedRequest):return catalog().save_search(data.name,data.filters)
    @app.delete('/api/studio/searches/{identity}')
    def delete_search(identity:int,confirmed:bool=False):catalog().delete_search(identity,confirmed);return {'deleted':True}
    @app.get('/api/studio/works/{code}/preference')
    def preference(code:str):return catalog().preference(code)
    @app.patch('/api/studio/works/{code}/preference')
    def update_preference(code:str,data:PreferenceRequest):return catalog().update_preference(code,data.model_dump(exclude_unset=True))
    @app.post('/api/studio/works/{code}/feedback')
    def feedback(code:str,data:FeedbackRequest):return catalog().feedback(code,data.action)
    @app.delete('/api/studio/works/{code}/history')
    def clear_history(code:str,confirmed:bool=False):return catalog().clear_history(code,confirmed)
    @app.post('/api/studio/works/{code}/actors')
    def link_actor(code:str,data:LinkRequest):return catalog().link_actor(code,**data.model_dump())
    @app.get('/api/studio/actors')
    def actor_list(q:str=Query('',max_length=150),sort:str='name',favorite:bool=False,followed:bool=False,include_deleted:bool=False,page:int=Query(1,ge=1),page_size:int=Query(24,ge=1,le=100),deleted_only:bool=False,group_id:int|None=Query(None,ge=0),year_min:int|None=Query(None,ge=1900,le=2100),year_max:int|None=Query(None,ge=1900,le=2100)):
        if year_min and year_max and year_min>year_max:raise StudioError('起始年份不能晚于结束年份')
        return actors().list(q,sort,favorite,followed,include_deleted,page,page_size,deleted_only,group_id,year_min=year_min,year_max=year_max)
    @app.post('/api/studio/actor-avatars',status_code=202)
    async def fetch_avatars(data:AvatarRequest):
        if data.actor_ids is not None:
            if not data.actor_ids:raise StudioError('请选择需要获取头像的演员')
            for identity in data.actor_ids:actors().get(identity)
        await asyncio.to_thread(service('backups').snapshot,'before-actor-avatars')
        return await tasks().start('actor_avatars',data.model_dump())
    @app.get('/api/studio/avatar-sources/gfriends')
    def gfriends_status():return service('actor_avatars').gfriends.status()
    @app.put('/api/studio/avatar-sources/gfriends')
    def gfriends_switch(data:AvatarSourceSwitch):
        return service('actor_avatars').gfriends.status(enabled=data.enabled)
    @app.post('/api/studio/avatar-sources/gfriends/check',status_code=202)
    async def gfriends_check():return await tasks().start('gfriends_check',{})
    @app.post('/api/studio/actors',status_code=201)
    def actor_create(data:ManualActor):return actors().create_manual(**data.model_dump())
    @app.get('/api/studio/metadata-sources')
    def multi_source_status():return service('multi_source').status()
    @app.get('/api/studio/source-groups')
    def source_groups():return service('multi_source').groups_status()
    @app.put('/api/studio/source-groups/{group}')
    def update_source_group(group:str,data:GroupSettings):
        if data.priority is not None:raise StudioError('公开网站顺序配置已停用',410)
        return service('multi_source').update_group(group,**data.model_dump(exclude_unset=True))
    @app.get('/api/studio/summary-settings')
    def summary_settings():return service('multi_source').summaries.config()
    @app.get('/api/studio/bilingual/status')
    def bilingual_status():return service('bilingual').status()
    @app.get('/api/studio/translation-glossary')
    def translation_glossary(q:str=Query('',max_length=160),page:int=Query(1,ge=1)):
        from .translation_glossary import browse
        return browse(service('db'),q,page)
    @app.post('/api/studio/translation-glossary',status_code=201)
    def create_glossary_entry(data:GlossaryEntry):
        from .translation_glossary import change
        return change(service('db'),None,data)
    @app.put('/api/studio/translation-glossary/{identity}')
    def update_glossary_entry(identity:str,data:GlossaryEntry):
        from .translation_glossary import change
        return change(service('db'),identity,data)
    @app.delete('/api/studio/translation-glossary/{identity}')
    def delete_glossary_entry(identity:str,confirmed:bool=False):
        from .translation_glossary import change
        require_confirmation(confirmed)
        return change(service('db'),identity,None)
    @app.post('/api/studio/translation-history/{code}')
    def update_translation_history(code:str,data:Confirmation):
        from .language import LanguageError,Translator
        from .translation_glossary import refresh_history
        require_confirmation(data.confirmed)
        cfg=service('settings').get()
        if cfg.translation_provider!='ollama':raise StudioError('请先启用本地 Ollama 翻译')
        db=service('db');translator=Translator(db,cfg)
        try:
            return refresh_history(db,service('multi_source').summaries,translator,catalog(),catalog().require_code(code))
        except (LanguageError,ValueError):
            raise StudioError('本地模型未返回可验证的译文，原有内容已保留',503) from None
    @app.post('/api/studio/bilingual/sync',status_code=202)
    async def bilingual_sync():
        if service('settings').get().translation_provider!='ollama':raise StudioError('请先启用本地中日文翻译。',422)
        await asyncio.to_thread(service('backups').snapshot,'before-bilingual-policy')
        service('bilingual').policy({'enabled':True,'auto_new':True})
        return await service('bilingual').start()
    @app.put('/api/studio/summary-settings')
    def update_summary_settings(data:SummarySettings):
        values=data.model_dump(exclude={'titles_enabled'});cfg=service('multi_source').summaries.config(values)
        if data.titles_enabled is not None:
            service('settings').save({'translation_provider':'ollama' if data.titles_enabled else 'off','translation_url':cfg['endpoint'],'translation_model':cfg['model'],'translation_timeout':cfg['timeout']})
        return cfg
    @app.post('/api/studio/summary-settings/test')
    def test_summary_translation():
        from .local_translation import translate_local
        cfg=service('multi_source').summaries.config()
        try:
            translated=translate_local('風景と旅の記録。','zh',cfg['endpoint'],cfg['model'],cfg['timeout'])
            translated_ja=translate_local('记录旅途中的风景。','ja',cfg['endpoint'],cfg['model'],cfg['timeout'])
            return {'success':True,'model':cfg['model'],'translated':translated,'translated_ja':translated_ja}
        except Exception as error:
            import logging
            logging.getLogger(__name__).warning('Local translation test failed: %s',type(error).__name__)
            raise StudioError('本地翻译连接或推理失败，请检查 Ollama 服务、模型名称及超时设置。原有资料保留。',503) from None
    @app.post('/api/studio/works/{code}/translate-summary')
    def translate_work_summary(code:str):return service('multi_source').summaries.refresh(catalog().require_code(code))

    @app.get('/api/studio/works/{code}/summary')
    def work_summary(code:str):return service('multi_source').summaries.state(catalog().require_code(code))

    @app.post('/api/studio/works/{code}/summary')
    def ensure_work_summary(code:str,force:bool=False,generate_ja:bool=False,refetch:bool=False):
        return service('multi_source').summaries.ensure(catalog().require_code(code),force,generate_ja,refetch)

    @app.post('/api/studio/works/{code}/summary/cancel')
    def cancel_work_summary(code:str):return service('multi_source').summaries.cancel(catalog().require_code(code))

    title_jobs={}

    @app.post('/api/studio/works/{code}/translate-title')
    async def translate_work_title(code:str):
        code=catalog().require_code(code)
        if code not in title_jobs:
            async def translate():
                try:
                    enrich=service('quality_enrichment')
                    for target in ('zh','ja'):
                        await asyncio.to_thread(enrich.translate_title,code,automatic=True,target=target)
                finally:title_jobs.pop(code,None)
            title_jobs[code]=asyncio.create_task(translate())
        await asyncio.shield(title_jobs[code])
        with service('db').connect() as con:
            row=con.execute('SELECT title_zh,title_ja FROM works WHERE code=?',(code,)).fetchone()
        return dict(row) if row else {}

    @app.post('/api/studio/works/{code}/refresh-metadata',status_code=202)
    async def refresh_work_metadata(code:str):return await tasks().start('work_refresh',{'code':catalog().require_code(code)})
    @app.post('/api/studio/works/{code}/refresh-cover',status_code=202)
    async def refresh_work_cover(code:str,quality_only:bool=False):return await tasks().start('work_cover',{'code':service('actor_work_tools').require_cover_code(code),'quality_only':quality_only})
    @app.post('/api/studio/metadata-sources',status_code=201)
    def add_managed_source(data:ManagedSource):return service('multi_source').manage_source(data.model_dump())
    @app.put('/api/studio/metadata-sources/order')
    def order_managed_sources(data:SourceOrder):raise StudioError('公开网站由三级路由自动调度，顺序配置已停用',410)
    @app.put('/api/studio/metadata-sources/{key}')
    def edit_managed_source(key:str,data:ManagedSource):
        if key not in service('multi_source').configuration()['sources']:raise StudioError('数据源不存在',404)
        return service('multi_source').manage_source(data.model_dump(),key)
    @app.delete('/api/studio/metadata-sources/{key}')
    def delete_managed_source(key:str,data:Confirmation):
        require_confirmation(data.confirmed)
        if any(t.data['state'] in {'queued','running','paused','cancelling'} for t in tasks().contexts.values()):raise StudioError('采集或检查任务仍在执行，请先等待完成或取消',409)
        if service('jobs').active and service('jobs').active.get('state') in {'queued','running','paused','cancelling'}:raise StudioError('演员作品仍在同步，请等待完成或取消',409)
        if any(t.get('state') in {'queued','running','paused','cancelling'} for t in service('metadata').tasks.values()):raise StudioError('资料补全仍在执行，请等待完成或取消',409)
        return service('multi_source').delete_source(key,data.confirmed)
    @app.post('/api/studio/metadata-sources/{key}/restore')
    def restore_managed_source(key:str,data:Confirmation):return service('multi_source').restore_source(key,data.confirmed)
    @app.get('/api/studio/system-diagnostics')
    def system_diagnostics():
        from .system_diagnostics import snapshot
        return snapshot(app.state)

    @app.get('/api/studio/application-settings')
    def application_settings():return {'proxy':service('settings').get().proxy}
    @app.put('/api/studio/application-settings')
    def save_application_settings(data:ApplicationSettings):
        from .config import normalize_proxy
        try:proxy=normalize_proxy(data.proxy)
        except ValueError as error:raise StudioError(str(error)) from None
        service('settings').save({'proxy':proxy});service('multi_source').client=None;service('actor_avatars').fetcher=None
        return {'proxy':proxy}
    @app.post('/api/studio/metadata-sources/{key}/test',status_code=202)
    @app.post('/api/studio/public-sources/{key}/test',status_code=202)
    async def test_managed_source(key:str,data:SourceTestRequest):
        from .quality_routing import MAKERS
        if key not in MAKERS and key not in service('multi_source').configuration()['sources']:raise StudioError('来源不存在或已删除',404)
        return await tasks().start('source_test',{'source':key,**data.model_dump()})
    @app.post('/api/studio/works/add',status_code=201)
    def add_work(data:WorkAdd):return service('work_management').add(data.preview_id,data.actor_id,data.actor_name,data.create_new,data.confirmed)
    @app.post('/api/studio/works/delete-preview')
    def preview_work_delete(data:WorkDeletePreview):return service('work_management').preview_delete(data.model_dump())
    @app.get('/api/studio/works/delete-options')
    def work_delete_options(actor_id:int|None=Query(default=None,ge=1)):return service('work_management').delete_options(actor_id)
    @app.post('/api/studio/works/delete-preview/{identity}/apply')
    async def apply_work_delete(identity:str,data:Confirmation):
        require_confirmation(data.confirmed)
        if service('jobs').active and service('jobs').active.get('state') in {'queued','running','paused','cancelling'}:raise StudioError('有采集任务正在执行，请先等待完成或取消',409)
        if any(t.data['state'] in {'queued','running','paused','cancelling'} for t in tasks().contexts.values()):raise StudioError('有任务正在修改资料，请先等待完成或取消',409)
        if any(not task.done() for task in service('metadata').tasks.values()):raise StudioError('资料补全仍在进行，请稍后再删除',409)
        import asyncio
        manager=service('work_management');codes=await asyncio.to_thread(manager.delete_targets,identity)
        gallery=service('samples')
        try:
            await gallery.stop_for_delete(codes)
            await service('detail_cache').stop(codes)
            summaries=service('multi_source').summaries
            with summaries.jobs_lock:
                for code in codes:
                    if code in summaries.jobs:summaries.jobs[code].set()
            for _ in range(150):
                with summaries.jobs_lock:busy=any(code in summaries.jobs for code in codes)
                if not busy:break
                await asyncio.sleep(.2)
            else:raise StudioError('该作品的简介后台任务仍在退出，资料尚未删除，请稍后重试',409)
            def delete():
                with service('jobs').images.block_for_delete(codes):return manager.apply_delete(identity,data.confirmed)
            result=await asyncio.to_thread(delete)
        finally:gallery.finish_delete(codes)
        cleanup=await tasks().start('work_purge',{})
        return {**result,'cleanup_task':cleanup['id']}
    @app.get('/api/studio/online-settings')
    def online_settings():return service('multi_source').credentials.public()
    @app.put('/api/studio/online-settings')
    def save_online_settings(data:OnlineCredentials):
        saved=service('multi_source').credentials.save(data.model_dump(exclude_unset=True))
        service('multi_source').client=None
        return saved
    @app.post('/api/studio/metadata-sources/check',status_code=202)
    async def multi_source_check():return await tasks().start('source_check',{})
    @app.post('/api/studio/work-lookup',status_code=202)
    async def work_lookup(data:WorkLookup):
        from .metasources.identity import query_code
        query=(data.q or data.code).strip()
        if not query:raise StudioError('请输入番号、作品名称或演员姓名')
        if data.mode=='code':
            try:query=query_code(query)
            except ValueError as e:raise StudioError(str(e)) from None
        return await tasks().start('work_lookup',{'code':query,'q':query,'mode':data.mode,'page':data.page,'force':data.force,'allow_local':data.allow_local,'group':data.group,'query_mode':data.query_mode})
    @app.get('/api/studio/work-lookup/{identity}')
    def work_lookup_preview(identity:str):return service('multi_source').preview(identity)
    @app.post('/api/studio/work-lookup/{identity}/actors/{actor_key}/works',status_code=202)
    async def online_actor_works(identity:str,actor_key:str,data:ActorWorksRequest):
        return await tasks().start('work_lookup',service('multi_source').actor_works_args(identity,actor_key,data.page))
    @app.get('/api/studio/work-lookup/{identity}/image')
    async def work_lookup_image(identity:str,actor_key:str=''):
        try:path=await asyncio.to_thread(service('multi_source').image,identity,actor_key)
        except Exception:raise HTTPException(404,'图片来源不可用或不允许自动获取') from None
        with Image.open(path) as picture:media_type=Image.MIME.get(picture.format,'application/octet-stream')
        return FileResponse(path,media_type=media_type,headers={'Cache-Control':'private, max-age=300'})
    @app.post('/api/studio/work-lookup/{identity}/actors',status_code=201)
    async def work_lookup_actors(identity:str,data:WorkActorImport):
        if not data.confirmed:raise StudioError('请先选择演员并确认添加',428)
        multi=service('multi_source');preview=multi.preview(identity);selected={r.key for r in data.selections};warnings=[]
        for actor in preview['actors']:
            if actor['key'] in selected and actor.get('avatar_url') and (actor.get('avatar_license') or any(i['source']=='avgood' for i in actor['identities'])):
                try:await asyncio.to_thread(multi.image,identity,actor['key'])
                except Exception:
                    warnings.append(actor['name']+'：资料已保存，头像下载失败，可在演员页重试')
                    multi.logger.warning('Actor portrait download failed preview=%s actor=%s',identity,actor['key'])
        result=multi.import_actors(identity,[r.model_dump() for r in data.selections],True,data.import_work)
        result['errors'].extend(warnings)
        return result
    @app.post('/api/studio/actors/collect',status_code=202)
    async def actor_collect(data:AutoActor):
        service('backups').snapshot('before-auto-add-actor')
        args=service('actor_collection').prepare(data.model_dump())
        if args.get('requires_choice'):return args
        return await tasks().start('actor_collect',args)
    @app.post('/api/studio/actors/collect-choice',status_code=202)
    async def actor_collect_choice(data:ActorChoice):
        previous=tasks().get(data.task_id);result=previous.get('result') or {}
        if previous['kind']!='actor_collect' or not result.get('requires_choice'):raise StudioError('没有待选择的演员候选')
        candidates=result.get('candidates',[])
        if data.candidate>=len(candidates):raise StudioError('演员候选已失效')
        args={**previous['args'],'selection':candidates[data.candidate]}
        return await tasks().start('actor_collect',args)
    @app.get('/api/studio/actors/{actor_id}')
    def actor_detail(actor_id:int):return actors().get(actor_id)
    @app.patch('/api/studio/actors/{actor_id}')
    def actor_edit(actor_id:int,data:ActorEdit):return actors().update(actor_id,data.model_dump(exclude_unset=True))
    def actor_available(actor_id):
        service('actor_work_tools').actor(actor_id)
        actor_idle(actor_id)
    def actor_idle(actor_id):
        with service('db').connect() as con:ids=actor_identity.members(con,actor_id)
        service('task_conflicts').require_idle(ids)
    @app.get('/api/studio/actors/{actor_id}/fusion')
    def fusion_info(actor_id:int):
        with service('db').connect() as con:return actor_identity.describe(con,actor_id)
    @app.get('/api/studio/actors/{actor_id}/fusion/candidates')
    def fusion_candidates(actor_id:int):
        from .identity_radar import candidates
        return candidates(service('db'),actor_id)
    @app.put('/api/studio/actors/{actor_id}/fusion')
    def fusion_change(actor_id:int,data:ActorFusion):
        require_confirmation(data.confirmed)
        db=service('db')
        with db.maintenance_lock:
            for identity in {actor_id,*data.add,*data.remove}:actor_idle(identity)
            with db.connect() as con:
                return actor_identity.change(con,actor_id,**data.model_dump())
    @app.post('/api/studio/actors/{actor_id}/sync-works',status_code=202)
    async def sync_actor_works(actor_id:int,data:ActorWorkSync):
        actor_available(actor_id);return await tasks().start('actor_work_sync',{'actor_id':actor_id,**data.model_dump()})
    @app.post('/api/studio/actors/{actor_id}/repair-covers',status_code=202)
    async def repair_actor_covers(actor_id:int,data:ActorWorkSync):
        actor_available(actor_id);return await tasks().start('actor_covers',{'actor_id':actor_id,**data.model_dump()})
    @app.post('/api/studio/actors/{actor_id}/catalog-scan',status_code=202)
    async def scan_actor_catalog(actor_id:int,data:CatalogScan|None=None):
        actor_available(actor_id);return await tasks().start('actor_catalog_scan',{'actor_id':actor_id,'force':bool(data and data.force)})
    @app.get('/api/studio/actors/{actor_id}/catalog-previews/{identity}')
    def actor_catalog_preview(actor_id:int,identity:str,page:int=Query(1,ge=1),page_size:int=Query(50,ge=1,le=100),q:str=Query('',max_length=4000),prefix:str=Query('',max_length=40),tags:list[str]=Query(default=[]),untagged:bool=False,prefixes:list[str]=Query(default=[]),include_all:bool=False):
        return service('actor_workspace').preview(identity,actor_id,page,page_size,q,prefix,tags,untagged,prefixes,include_all)
    @app.post('/api/studio/actors/{actor_id}/catalog-lookup',status_code=202)
    async def lookup_actor_catalog(actor_id:int,data:CatalogLookup):
        actor_available(actor_id)
        await asyncio.to_thread(service('actor_workspace').preview,data.preview_id,actor_id)
        from .metasources.identity import query_code
        try:codes=list(dict.fromkeys(query_code(c) for c in data.codes))
        except ValueError:raise StudioError('请输入明确的完整番号，例如 LULU-447') from None
        return await tasks().start('actor_catalog_lookup',{'actor_id':actor_id,'preview_id':data.preview_id,'codes':codes})
    @app.post('/api/studio/actors/{actor_id}/catalog-import',status_code=202)
    async def import_actor_catalog(actor_id:int,data:CatalogImport):
        require_confirmation(data.confirmed);actor_available(actor_id)
        service('actor_workspace').load_selection(actor_id,data.preview_id,data.codes)
        return await tasks().start('actor_selected_import',{'actor_id':actor_id,**data.model_dump()})
    @app.post('/api/studio/actors/{actor_id}/catalog-tags',status_code=202)
    async def fill_catalog_tags(actor_id:int,data:CatalogTagsInput):
        actor_available(actor_id)
        await asyncio.to_thread(service('actor_workspace').preview,data.preview_id,actor_id)
        for context in tasks().contexts.values():
            existing=context.data
            if existing['kind']=='actor_catalog_tags' and existing['args'].get('preview_id')==data.preview_id and existing['state'] in {'queued','running','paused','cancelling'}:return existing
        return await tasks().start('actor_catalog_tags',{'actor_id':actor_id,'preview_id':data.preview_id})
    @app.get('/api/studio/portrait-review/actors')
    def portrait_review_actors(scope:Literal['missing','all']='missing'):
        with service('db').connect() as con:
            rows=[dict(row) for row in con.execute("""SELECT a.id,
                COALESCE(fd.name,NULLIF(a.custom_name,''),NULLIF(a.name_zh,''),a.name) AS name,
                COALESCE(p.avatar_key,'') AS avatar_key,COALESCE(p.avatar_url,'') AS avatar_url
                FROM actors a JOIN actor_identity_map im ON im.member_id=a.id AND im.actor_id=a.id
                LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id
                LEFT JOIN actor_profiles p ON p.actor_id=COALESCE(fd.portrait_id,a.id)
                WHERE COALESCE(a.deleted_at,'')='' ORDER BY name,a.id""")]
        result=[]
        for actor in rows:
            status=service('actor_avatars').inspect(actor)
            if scope=='all' or status!='cached':result.append({'id':actor['id'],'name':actor['name'],'status':status})
        return {'items':result}

    @app.post('/api/studio/actors/{actor_id}/portrait-candidates',status_code=202)
    async def actor_portrait_candidates(actor_id:int,data:PortraitSearch|None=None):
        actor_available(actor_id)
        return await tasks().start('portrait_choices',{'actor_id':actor_id,'all_sources':bool(data and data.all_sources)})
    @app.get('/api/studio/actors/{actor_id}/portrait-previews/{identity}/{key}')
    def actor_portrait_preview(actor_id:int,identity:str,key:str):
        path=service('portrait_review').image(identity,actor_id,key)
        with Image.open(path) as im:mime=Image.MIME.get(im.format,'image/jpeg')
        return FileResponse(path,media_type=mime)
    @app.post('/api/studio/actors/{actor_id}/portrait-choice')
    async def actor_portrait_choice(actor_id:int,data:PortraitChoice):
        actor_available(actor_id);return await service('portrait_review').apply(actor_id,data.preview_id,data.candidate_id,data.confirmed)
    @app.delete('/api/studio/actors/{actor_id}')
    def delete_studio_actor(actor_id:int,confirmed:bool=False):
        require_confirmation(confirmed);actor_available(actor_id)
        with service('db').connect() as con:
            if len(actor_identity.members(con,actor_id))>1:raise StudioError('请先解除演员融合，再删除原档案',409)
        service('backups').snapshot('before-actor-delete')
        service('db').delete_actor(actor_id)
        with service('db').connect() as con:audit(con,'actor.recycle',actor_id)
        return {'deleted':True,'recoverable':True,'message':'演员已移入回收站，作品和原有关联保留'}
    @app.post('/api/studio/actors/{actor_id}/restore')
    def actor_restore(actor_id:int,data:Confirmation):
        require_confirmation(data.confirmed);actors().get(actor_id);service('db').restore_actor(actor_id)
        with service('db').connect() as con:audit(con,'actor.restore',actor_id)
        return actors().get(actor_id)
    @app.post('/api/studio/actors/{actor_id}/purge')
    def actor_purge(actor_id:int,data:Confirmation):
        require_confirmation(data.confirmed)
        with service('db').maintenance_lock:
            actor=actors().get(actor_id)
            if not actor.get('deleted_at'):raise StudioError('请先将演员移入回收站，再彻底删除',409)
            actor_idle(actor_id)
            backup=service('backups').snapshot('before-actor-purge')
            return {**actors().purge(actor_id,True),'safety_backup':backup}
    @app.get('/api/studio/actors/{actor_id}/avatar')
    def actor_avatar(actor_id:int,original:bool=False):
        actor=actors().get(actor_id,raw=original);key=actor.get('avatar_key','');path=service('db').path.parent/'images'/(key+'.img')
        if key and re.fullmatch('[a-f0-9]{64}',key) and path.is_file():
            try:
                with Image.open(path) as image:media_type=Image.MIME.get(image.format,'application/octet-stream')
                return FileResponse(path,media_type=media_type)
            except OSError:pass
        return FileResponse(ROOT/'static/placeholder.svg')
    @app.put('/api/studio/actors/{actor_id}/avatar')
    async def upload_avatar(actor_id:int,data:AvatarUpload):
        actors().get(actor_id)
        try:raw=base64.b64decode(data.content,validate=True)
        except ValueError:raise StudioError('头像图片编码无效') from None
        service('backups').snapshot('before-avatar-upload')
        await service('actor_avatars').cache(actor_id,'',source_name='手动上传',raw=raw)
        return actors().get(actor_id)
    @app.get('/api/studio/actors/{actor_id}/works')
    def actor_works(actor_id:int,page:int=Query(1,ge=1),page_size:int=Query(24,ge=1,le=100)):
        actors().get(actor_id);return catalog().search(SearchFilters(actor_ids=[actor_id]),page,page_size)
    @app.get('/api/studio/actors/{actor_id}/timeline')
    def actor_timeline(actor_id:int):
        return {**actors().timeline(actor_id),'mode':service('settings').get().timeline_mode}
    @app.put('/api/studio/timeline-view')
    def save_timeline_view(data:TimelineViewPreference):
        return {'mode':service('settings').save({'timeline_mode':data.mode}).timeline_mode}
    @app.get('/api/studio/actor-sources')
    def actor_sources():return actors().sources()
    @app.post('/api/studio/actor-sources',status_code=201)
    def save_actor_source(data:PublicActorSource):return actors().save_source(data.model_dump())
    @app.put('/api/studio/actor-sources/{source_id}')
    def update_actor_source(source_id:int,data:PublicActorSource):return actors().save_source(data.model_dump(),source_id)
    @app.post('/api/studio/actor-sources/{source_id}/test')
    async def test_actor_source(source_id:int,data:Confirmation):
        require_confirmation(data.confirmed);source=actors().source(source_id);await actors().download(source['base_url']);return {'message':'公开入口可连接；搜索和目录模板仍需用真实查询核对'}
    @app.post('/api/studio/actor-search',status_code=202)
    async def actor_search(data:ActorSearch):
        actors().source(data.source_id);return await tasks().start('actor_search',data.model_dump())
    @app.post('/api/studio/actor-preview',status_code=202)
    async def actor_preview(data:ActorPreview):
        actors().source(data.source_id);return await tasks().start('actor_profile',data.model_dump())
    @app.get('/api/studio/previews/{identity}')
    def preview(identity:str):
        with service('db').connect() as con:row=con.execute('SELECT * FROM review_previews WHERE id=?',(identity,)).fetchone()
        if not row:raise StudioError('预览不存在',404)
        return {**dict(row),'payload':json.loads(row['payload'])}
    @app.post('/api/studio/actor-previews/{identity}/apply')
    async def apply_actor(identity:str,data:ActorApply):return await actors().apply(identity,**data.model_dump())
    @app.post('/api/studio/actors/{actor_id}/online',status_code=202)
    async def online(actor_id:int,data:OnlineRequest):
        actors().source(data.source_id);actors().get(actor_id);return await tasks().start('actor_catalog',{'actor_id':actor_id,**data.model_dump()})
    @app.get('/api/studio/actors/{actor_id}/online')
    def cached_online(actor_id:int,source_id:int|None=None,page:int=Query(1,ge=1),page_size:int=Query(24,ge=1,le=100)):
        return actors().online(actor_id,source_id,page,page_size)
    @app.post('/api/studio/actors/{actor_id}/online/import')
    def import_online(actor_id:int,data:OnlineImport):return actors().import_online(actor_id,**data.model_dump())
    @app.post('/api/studio/followed/check',status_code=202)
    async def check_followed(data:FollowRequest):require_confirmation(data.confirmed);return await tasks().start('actor_followed',data.model_dump())
    @app.get('/api/studio/tags')
    def tags(q:str=Query('',max_length=150),category:str=Query('',max_length=80),page:int=Query(1,ge=1),page_size:int=Query(40,ge=1,le=100)):
        return service('taxonomy').list(q,category,page,page_size)
    @app.post('/api/studio/tags',status_code=201)
    def create_tag(data:TagCreate):return service('taxonomy').create(**data.model_dump())
    @app.post('/api/studio/tags/preview')
    def tag_preview(data:TagPreview):return service('taxonomy').preview(**data.model_dump())
    @app.post('/api/studio/tags/previews/{identity}/apply')
    def tag_apply(identity:str,data:Confirmation):return service('taxonomy').apply(identity,data.confirmed)
    @app.get('/api/studio/tags/suggestions')
    def tag_suggestions():return {'items':service('taxonomy').suggestions(),'mode':'本地名称与已有译名比较'}
    @app.get('/api/studio/task-conflicts')
    def task_conflicts():return {'items':service('task_conflicts').list()}
    @app.get('/api/studio/local-storage')
    def local_storage_status():return service('local_storage').plan()
    @app.post('/api/studio/local-storage/fill',status_code=202)
    async def fill_local_storage():
        for ctx in tasks().contexts.values():
            if ctx.data['kind']=='local_storage_fill' and ctx.data['state'] in {'queued','running','paused','cancelling'}:return ctx.data
        return await tasks().start('local_storage_fill',{'force':True})
    @app.get('/api/studio/tasks')
    def list_tasks(page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
        with service('db').connect() as con:
            total=sum(con.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in ('managed_tasks','metadata_tasks','jobs'))
            rows=con.execute('''SELECT id,'managed' AS engine,payload,created_at FROM managed_tasks UNION ALL
                SELECT id,'metadata' AS engine,payload,created_at FROM metadata_tasks UNION ALL SELECT id,'legacy' AS engine,payload,created_at FROM jobs
                ORDER BY created_at DESC LIMIT ? OFFSET ?''',(page_size,(page-1)*page_size)).fetchall()
        return {'items':[{'engine':r['engine'],**json.loads(r['payload'])} for r in rows],'total':total,'page':page,'page_size':page_size}
    @app.get('/api/studio/tasks/{identity}')
    def task(identity:str,engine:Literal['managed','metadata','legacy']='managed'):
        if engine=='managed':return tasks().get(identity)
        if engine=='metadata':return service('metadata').task(identity)
        result=service('db').get_job(identity)
        if not result:raise StudioError('任务不存在',404)
        return result
    @app.post('/api/studio/tasks/{identity}/control')
    async def control_task(identity:str,data:TaskControl,engine:Literal['managed','metadata','legacy']='managed'):
        if engine=='managed':return await tasks().control(identity,data.action)
        if engine=='metadata':
            if data.action!='retry':return service('metadata').control(identity,data.action)
            old=service('metadata').task(identity);completed={r['code'] for r in old.get('items',[]) if r['state']=='pending'}
            codes=[c for c in old.get('codes',[]) if c not in completed] or [r['code'] for r in old.get('items',[]) if r['state']=='failed']
            if not codes:raise StudioError('没有可重试的失败记录')
            return await service('metadata').start(codes,old.get('source_id'))
        manager=service('jobs')
        if data.action=='retry':return {'requires_confirmation':True,'open_url':'/browse?retry_job='+identity,'message':'旧版完整收集需重新核对网站与演员身份，已保留确认流程'}
        success=manager.cancel(identity) if data.action=='cancel' else manager.pause(identity,resume=data.action=='resume')
        if not success:raise StudioError('旧版任务已结束或不存在',409)
        return manager.status()
    @app.get('/api/studio/source-status')
    def source_status():return {'actor_sources':actors().sources(),'work_sources':service('metadata').sources(),'auto_confirm_rules':service('settings').get().auto_confirm_rules,'message':'状态为配置状态；不会在打开页面时自动批量访问网站'}
    @app.post('/api/studio/health/scan',status_code=202)
    async def scan():return await tasks().start('health_scan',{})
    @app.get('/api/studio/health')
    def health_report(report_id:str='',kind:str='',page:int=Query(1,ge=1),page_size:int=Query(50,ge=1,le=100)):
        return service('health_check').report(report_id,kind,page,page_size)
    @app.post('/api/studio/health/links',status_code=202)
    async def links(data:LinkCheck):require_confirmation(data.confirmed);return await tasks().start('link_check',data.model_dump())
    @app.get('/api/studio/backups')
    def backups():return service('application_backups').list()
    @app.get('/api/studio/media-health')
    def media_health(kind:Literal['any','cover','summary','stills']='any',page:int=Query(1,ge=1),page_size:int=Query(30,ge=1,le=100),refresh:bool=False):
        return service('health_check').media_report(kind,page,page_size,refresh=refresh)
    @app.post('/api/studio/backups',status_code=202)
    async def backup(data:BackupRequest):return await tasks().start('backup',data.model_dump())
    @app.get('/api/studio/backups/{identity}/download')
    def download_backup(identity:str):return FileResponse(service('application_backups').path(identity),filename='yingzang-app-'+identity,media_type='application/zip')
    @app.delete('/api/studio/backups/{identity}')
    def delete_backup(identity:str,confirmed:bool=False):return service('application_backups').delete(identity,confirmed)
    @app.post('/api/studio/backups/upload',status_code=201)
    async def upload_backup(request:Request):
        identity=uuid4().hex+'.zip';backups=service('application_backups');path=backups.root/(identity+'.part');size=0
        try:
            with path.open('wb') as output:
                async for chunk in request.stream():
                    size+=len(chunk)
                    if size>1024**3:raise StudioError('上传备份超过 1 GB，请使用本地备份目录')
                    output.write(chunk)
            return await asyncio.to_thread(backups.import_archive,path,identity)
        finally:path.unlink(missing_ok=True)
    @app.post('/api/studio/backups/{identity}/preview')
    async def backup_preview(identity:str):return await asyncio.to_thread(service('application_backups').preview,identity)
    @app.post('/api/studio/backups/restore')
    async def restore(data:RestoreRequest):
        require_confirmation(data.confirmed)
        active=service('jobs').status()
        if (active and active['state'] in {'queued','running','paused'}) or tasks().active() or service('detail_cache').active() or any(not t.done() for t in service('metadata').tasks.values()) or any(not t.done() for t in service('samples').tasks.values()):raise StudioError('请先停止并等待所有采集、索引或备份任务结束，再恢复',409)
        app.state.restoring=True
        try:
            result=await asyncio.to_thread(service('application_backups').restore,data.preview_id,data.confirmed,data.phrase);app.state.restart_required=True;return result
        finally:app.state.restoring=False
    @app.get('/api/studio/audit')
    def audit_log(page:int=Query(1,ge=1),page_size:int=Query(30,ge=1,le=100)):
        with service('db').connect() as con:
            rows=[dict(r) for r in con.execute('SELECT id,action,entity,created_at FROM audit_log ORDER BY id DESC LIMIT ? OFFSET ?',(page_size,(page-1)*page_size))]
            count=con.execute('SELECT COUNT(*) FROM audit_log').fetchone()[0]
        return {'items':rows,'total':count,'page':page,'page_size':page_size}
    @app.post('/api/studio/enrich',status_code=202)
    async def enrich(data:EnrichRequest):
        codes=[catalog().require_code(c) for c in data.codes]
        if data.missing_only:
            with service('db').connect() as con:codes=[c for c in codes if con.execute("SELECT 1 FROM works WHERE code=? AND (description='' OR is_detail_fetched=0)",(c,)).fetchone()]
        if not codes:raise StudioError('所选记录没有缺失简介或详情，不需要重复补全')
        return {'engine':'metadata',**await service('metadata').start(codes,data.source_id)}
    @app.get('/api/studio/enrich/{identity}')
    def enrich_preview(identity:str):
        row=service('metadata').result(identity);record=json.loads(row['payload']);work=service('library').work(row['target_code'])
        fields=('title','description','release_date','performers','studio','publisher','series','director','duration','genres')
        diff=[{'field':key,'before':work.get(key,''),'after':record.get(key,''),'missing':not bool(work.get(key))} for key in fields if record.get(key) and work.get(key)!=record.get(key)]
        return {'preview':record,'diff':diff,'state':row['state'],'source_verified':any(s['permitted'] and urlsplit(s['base_url']).netloc==urlsplit(record['source_url']).netloc for s in service('metadata').sources())}
    @app.post('/api/studio/enrich/{identity}/apply')
    async def enrich_apply(identity:str,data:EnrichApply):
        require_confirmation(data.confirmed)
        return await service('metadata').apply(identity,data.edits,True,data.allow_mismatch,True,True,data.fields)
