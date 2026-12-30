from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
import re
import os
import sqlite3
import asyncio
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import ROOT, DATA_ROOT, SettingsStore, connection_info, database_path, core_location
from .database import Database
from .jobs import BusyError, JobManager
from .language import ActorResolver
from .images import ImageError
from .lookup import CatalogLookup
from .sources import CrawlError
from .workflow import CollectionWorkflow,ConfirmationRequired
from .images import ImageDownloader
from .video import VideoLibrary
from .video_routes import install_video_routes
from .openlist_video import OpenListVideo,install_openlist_routes,install_schema as install_openlist_schema
from .library import Library
from .metadata import MetadataManager
from .library_routes import install_library_routes
from .studio_catalog import CatalogService
from .actor_center import ActorCenter
from .taxonomy import Taxonomy
from .maintenance import Backups,HealthCheck
from .application_backups import ApplicationBackups
from .task_hub import TaskHub
from .studio_routes import install_studio_routes
from .database import REQUEST_DATABASE_EPOCH


class ActorInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    name_zh: str = Field(default='',max_length=100)
    name_ja: str = Field(default='',max_length=100)
    aliases: list[str] = Field(default_factory=list,max_length=30)


class RefreshInput(BaseModel):
    mode: str = 'quick'
    actor_id: int | None = None
    actor_ids: list[int] | None = Field(default=None,max_length=10000)
    site_token: str = ''


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sources: list[str] = Field(default_factory=lambda: ['javdb'])
    javbus_base_url: str = 'https://www.javbus.com'
    javdb_base_url: str = 'https://javdb.com'
    proxy: str = ''
    request_timeout: float = 25
    request_retries: int = 2
    delay_min: float = 0.08
    delay_max: float = 0.22
    detail_workers: int = 8
    max_pages: int = 10000
    online_name_lookup: bool = True
    translation_provider: str = 'bing'
    translation_url: str = 'http://127.0.0.1:5000/translate'
    translation_api_key: str = ''
    translation_model: str = 'hy-mt2:1.8b'
    translation_timeout: float = 60
    translation_workers: int = 6
    translation_interval: float = 0.12
    translation_batch_size: int = 4
    download_images: bool = True
    image_workers: int = 8
    auto_confirm_rules: bool = False
    timeline_mode: str = Field(default='depth', pattern='^(depth|compact)$')


class GroupInput(BaseModel):
    name: str = Field(min_length=1,max_length=100)

class GroupOrder(BaseModel):
    group_ids: list[int] = Field(max_length=10000)


class ActorEdit(BaseModel):
    custom_name: str | None = Field(default=None,max_length=100)
    group_ids: list[int] | None = Field(default=None,max_length=50)


class CodeInput(BaseModel):
    code: str = Field(min_length=3,max_length=100)
    source: str = Field(default='javbus',pattern='^(javbus|javdb|merge)$')
    force: bool = False
    site_token: str = ''


class SiteConfirmation(BaseModel):
    sources: list[str]
    confirmed: bool = False
    fingerprint: str = ''


class PreviewInput(ActorInput):
    actor_id: int | None = None
    site_token: str = ''
    lookup_id: str = ''
    actor_key: str = ''


class IdentityConfirmation(BaseModel):
    preview_id: str
    candidate_id: str
    confirmed: bool = False


class CollectInput(BaseModel):
    identities: list[IdentityConfirmation] = Field(min_length=1,max_length=1000)
    site_token: str = ''
    sync: bool = True
    mode: str = Field(default='quick',pattern='^(quick|deep)$')


class BatchChange(BaseModel):
    actor_id: int
    custom_name: str | None = Field(default=None,max_length=100)
    group_ids: list[int] | None = None
    profiles: list[dict[str,str]] = Field(default_factory=list)


class BatchInput(BaseModel):
    operation: str = Field(pattern='^(manage|delete|profiles)$')
    changes: list[BatchChange] = Field(min_length=1,max_length=10000)
    confirmed: bool = False


class CodeImport(BaseModel):
    lookup_id: str
    actor_keys: list[str] = Field(min_length=1,max_length=50)
    sync: bool = True


class TitlesInput(BaseModel):
    title_zh: str = Field(min_length=1,max_length=4000)
    title_ja: str = Field(min_length=1,max_length=4000)


class ProfileInput(BaseModel):
    source: str = Field(pattern='^(javbus|javdb)$')
    url: str = Field(max_length=2048)


def create_app(db_path: Path | None = None, crawler_factory=None,translator_factory=None,video_verifier=None,metadata_fetcher=None,ollama_transport=None,source_fetcher=None,source_adapters=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        primary = db_path or database_path()
        split_storage = db_path is None and primary == core_location(DATA_ROOT,'library.sqlite3')
        app.state.db = Database(primary, DATA_ROOT if split_storage else None)
        from .request_manager import configure
        app.state.network_protection=configure(app.state.db.data_dir/'network')
        from .display_settings import DetailCoverSettings,SampleVisibilitySettings,ActorAvatarSettings
        app.state.detail_covers = DetailCoverSettings(app.state.db)
        app.state.sample_visibility = SampleVisibilitySettings(app.state.db)
        app.state.actor_avatar_settings = ActorAvatarSettings(app.state.db)
        app.state.settings = SettingsStore(app.state.db.data_dir)
        arguments = {'crawler_factory': crawler_factory} if crawler_factory else {}
        if translator_factory: arguments['translator_factory']=translator_factory
        app.state.jobs = JobManager(app.state.db, app.state.settings, **arguments)
        app.state.workflow=CollectionWorkflow(app.state.db,app.state.settings,crawler_factory)
        app.state.videos=VideoLibrary(app.state.db,verifier=video_verifier)
        app.state.library=Library(app.state.db)
        app.state.metadata=MetadataManager(app.state.db,app.state.library,fetcher=metadata_fetcher)
        app.state.catalog=CatalogService(app.state.db,app.state.library)
        app.state.backups=Backups(app.state.db,routine=False)
        install_openlist_schema(app.state.db,app.state.backups.snapshot)
        app.state.openlist_video=OpenListVideo(app.state.db)
        from .cinema import install_schema as install_cinema_schema
        install_cinema_schema(app.state.db,app.state.backups.snapshot)
        app.state.application_backups=ApplicationBackups(app.state.db.data_dir)
        from .metadata_migration import install as metadata_install
        metadata_install(app.state.db,app.state.backups)
        app.state.taxonomy=Taxonomy(app.state.db,app.state.catalog)
        app.state.taxonomy.backup=app.state.backups.snapshot
        app.state.actor_center=ActorCenter(app.state.db,app.state.catalog,app.state.metadata,app.state.settings)
        app.state.actor_center.seed_sources()
        from .actor_avatars import ActorAvatars
        app.state.actor_avatars=ActorAvatars(app.state.db,app.state.actor_center)
        app.state.health_check=HealthCheck(app.state.db,app.state.metadata,app.state.catalog)
        app.state.task_hub=TaskHub(app.state.db)
        from .task_conflicts import TaskConflicts
        app.state.task_conflicts=TaskConflicts(app.state)
        app.state.task_hub.conflicts=app.state.task_conflicts
        from .actor_collection import ActorCollection
        app.state.actor_collection=ActorCollection(app.state.db,app.state.settings,app.state.actor_center,app.state.jobs,app.state.actor_avatars,crawler_factory)
        from .metasources.service import MultiSource
        app.state.multi_source=MultiSource(app.state.db,app.state.settings,app.state.metadata,app.state.catalog,app.state.backups,source_fetcher,source_adapters)
        from .chrono_city import ChronoCity
        app.state.chrono_city=ChronoCity(app.state.db,app.state.multi_source.private_sources)
        app.state.metadata.routed=app.state.multi_source
        if crawler_factory is None:
            from .work_route import compatible_work
            def routed_detail(work,checkpoint,progress=None):
                class Context:
                    async def checkpoint(self):checkpoint()
                    def progress(self,done=None,total=None,message=None,**extra):
                        if progress:progress(message=message,**{k:v for k,v in extra.items() if k=='source_activity'})
                payload=asyncio.run(app.state.multi_source.lookup_task(Context(),{'code':work.code}))
                if not payload.get('found'):raise CrawlError(payload.get('message','三级检索未找到作品'))
                return compatible_work(payload,work.source)
            app.state.jobs.routed_detail=routed_detail
            app.state.workflow.routed_detail=routed_detail
        from .r18_updater import R18Updater
        app.state.r18_updater=R18Updater(app.state.multi_source.private_sources,app.state.settings)
        app.state.task_hub.register('r18_update',app.state.r18_updater.task)
        from .samples import SampleGallery,install as install_samples
        install_samples(app.state.db,app.state.backups.snapshot)
        app.state.samples=SampleGallery(app.state.db,app.state.multi_source,app.state.settings)
        from .database_browser import DatabaseBrowser
        app.state.database_browser=DatabaseBrowser(app.state.db,app.state.multi_source.private_sources)
        from .source_admin import SourceAdmin
        app.state.source_admin=SourceAdmin(app.state.multi_source)
        app.state.library.summaries=app.state.multi_source.summaries
        app.state.multi_source.summaries.start()
        app.state.actor_center.multi_source=app.state.multi_source
        from .work_management import WorkManagement
        app.state.work_management=WorkManagement(app.state.db,app.state.actor_center,app.state.multi_source,app.state.catalog,app.state.backups)
        from .actor_work_tools import ActorWorkTools
        app.state.actor_work_tools=ActorWorkTools(app.state.db,app.state.actor_center,app.state.multi_source,app.state.jobs.images,app.state.backups,app.state.settings)
        from .work_quality import WorkQuality,install as install_quality
        from .quality_enrichment import QualityEnrichment
        install_quality(app.state.db,app.state.backups.snapshot)
        app.state.work_quality=WorkQuality(app.state.db,app.state.catalog)
        app.state.quality_enrichment=QualityEnrichment(app.state.db,app.state.work_quality,app.state.multi_source,app.state.jobs.images,app.state.samples,app.state.catalog,app.state.backups,app.state.task_hub)
        app.state.task_hub.register('quality_enrich',app.state.quality_enrichment.task)
        from .detail_cache import DetailCache
        app.state.detail_cache=DetailCache(app.state)
        from .actor_workspace import ActorWorkspace
        from .portrait_review import PortraitReview
        from .source_testing import SourceTesting
        app.state.actor_workspace=ActorWorkspace(app.state.db,app.state.actor_center,app.state.actor_work_tools,app.state.multi_source,app.state.backups)
        app.state.portrait_review=PortraitReview(app.state.db,app.state.actor_center,app.state.actor_avatars,app.state.multi_source,app.state.backups)
        app.state.source_testing=SourceTesting(app.state.multi_source)
        from .bilingual import BilingualLocalizer
        app.state.bilingual=BilingualLocalizer(app.state.db,app.state.settings,app.state.multi_source.summaries,app.state.catalog,app.state.backups,app.state.task_hub)
        app.state.multi_source.bilingual=app.state.bilingual
        app.state.task_hub.register('bilingual_sync',app.state.bilingual.run)
        app.state.bilingual.start_monitor()
        app.state.task_hub.register('actor_work_sync',app.state.actor_workspace.scan)
        app.state.task_hub.register('actor_catalog_scan',app.state.actor_workspace.scan)
        app.state.task_hub.register('actor_selected_import',app.state.actor_workspace.import_selected)
        app.state.task_hub.register('actor_catalog_tags',app.state.actor_workspace.fill_catalog_tags)
        app.state.task_hub.register('actor_catalog_lookup',app.state.actor_workspace.lookup_missing)
        app.state.task_hub.register('portrait_choices',app.state.portrait_review.task)
        app.state.task_hub.register('source_test',app.state.source_testing.task)
        app.state.task_hub.register('source_candidate_check',app.state.source_admin.check)
        app.state.task_hub.register('actor_covers',app.state.actor_work_tools.covers)
        app.state.task_hub.register('work_cover',app.state.actor_work_tools.refresh_cover)
        app.state.task_hub.register('work_lookup',app.state.multi_source.lookup_task)
        app.state.task_hub.register('work_refresh',app.state.multi_source.refresh_work_task)
        app.state.task_hub.register('source_check',app.state.multi_source.check_task)
        app.state.task_hub.register('actor_collect',app.state.actor_collection.task)
        for kind,handler in {'actor_search':app.state.actor_center.search_task,'actor_profile':app.state.actor_center.profile_task,
            'actor_catalog':app.state.actor_center.catalog_task,'actor_followed':app.state.actor_center.followed_task,'actor_avatars':app.state.actor_avatars.task,
            'gfriends_check':app.state.actor_avatars.check_gfriends,
            'health_scan':app.state.health_check.scan,'link_check':app.state.health_check.check_links}.items():
            app.state.task_hub.register(kind,handler)
        async def make_backup(ctx,args):
            import asyncio
            await ctx.checkpoint();ctx.progress(0,1,'正在备份应用代码与界面')
            result=await asyncio.to_thread(app.state.application_backups.create)
            ctx.progress(1,1,'备份已完成');return result
        app.state.task_hub.register('backup',make_backup)
        app.state.task_hub.register('work_purge',app.state.work_management.purger.task)
        from .local_storage import LocalStorage
        app.state.local_storage=LocalStorage(app.state)
        app.state.task_hub.register('local_storage_fill',app.state.local_storage.task)
        app.state.local_storage.start()
        if app.state.work_management.purger.local_pending():await app.state.task_hub.start('work_purge',{})
        app.state.restoring=False;app.state.restart_required=False
        startup_stop=asyncio.Event()

        async def stopping_within(seconds):
            try:
                await asyncio.wait_for(startup_stop.wait(), timeout=seconds)
            except asyncio.TimeoutError:
                return startup_stop.is_set()
            return True

        async def reconcile_catalog():
            # Interactive search uses the source tables, so it is available during index repair.
            if await stopping_within(12):
                return
            import logging
            try:
                catalog=app.state.catalog
                after=''
                while not startup_stop.is_set():
                    codes=await asyncio.to_thread(catalog.repair_text_batch,after)
                    if not codes:
                        return
                    after=codes[-1]
                    if await stopping_within(.08):
                        return
            except Exception:
                logging.getLogger(__name__).exception('后台搜索索引维护失败')

        async def watch_application_version():
            import logging
            logger=logging.getLogger(__name__)
            while not await stopping_within(15):
                try:await asyncio.to_thread(app.state.application_backups.automatic)
                except Exception:logger.exception('应用自动备份失败，稍后重试')

        catalog_watch=asyncio.create_task(reconcile_catalog())
        backup_watch=asyncio.create_task(watch_application_version()) if db_path is None else None
        openlist_check=asyncio.create_task(app.state.openlist_video.check_connection()) if db_path is None else None
        try:
            yield
        finally:
            startup_stop.set()
            await app.state.detail_cache.close()
            await app.state.openlist_video.startup_files.close()
            await app.state.openlist_video.scan.close()
            if openlist_check:
                openlist_check.cancel()
                await asyncio.gather(openlist_check,return_exceptions=True)
            await catalog_watch
            if backup_watch:await backup_watch
        await app.state.local_storage.close()
        await app.state.multi_source.summaries.close()
        await app.state.samples.close()
        await app.state.detail_covers.close()
        await app.state.sample_visibility.close()
        await app.state.actor_avatar_settings.close()
        await app.state.bilingual.close()
        await app.state.task_hub.shutdown()
        await app.state.metadata.shutdown()
        app.state.jobs.shutdown()
        app.state.multi_source.close_log()
        from .local_translation import close_local_service
        await asyncio.to_thread(close_local_service)

    app = FastAPI(title='映藏 · 演员与作品资料库', version='8.58.0', lifespan=lifespan)
    install_video_routes(app)
    install_openlist_routes(app)
    install_library_routes(app)
    from .cinema import install_routes as install_cinema_routes
    install_cinema_routes(app)
    from .chrono_city import install_routes as install_chrono_city_routes
    install_chrono_city_routes(app)
    from .time_theater import install_routes as install_time_theater_routes
    install_time_theater_routes(app)
    install_studio_routes(app)
    from .quality_routes import install as install_quality_routes
    install_quality_routes(app)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost', '127.0.0.1', '[::1]', 'testserver'])

    @app.exception_handler(ConfirmationRequired)
    async def confirmation_error(request,error):
        return JSONResponse({'detail':str(error),'state':'confirmation_required'},status_code=428)

    @app.middleware('http')
    async def local_write_protection(request: Request, call_next):
        if request.url.path.startswith(('/api/videos','/api/library/videos','/play/')) or '/magnets' in request.url.path:
            return JSONResponse({'detail':'本版本仅提供作品元数据管理'},status_code=410)
        if request.url.path.startswith('/api/studio/ai/') or request.url.path.endswith('/similar'):
            return JSONResponse({'detail':'AI 推荐功能已移除，历史个人记录保留'},status_code=410)
        if request.url.path.startswith(('/api/videos','/api/library','/api/metadata','/api/studio','/center','/play/','/works/')) and request.client and request.client.host not in {'127.0.0.1','::1','testclient','testserver'}:
            return JSONResponse({'detail':'视频关联与播放功能仅允许本机访问'},status_code=403)
        if request.url.path.startswith(('/api/library','/api/metadata','/api/studio')):
            origin=request.headers.get('origin')
            if request.headers.get('sec-fetch-site')=='cross-site' or (origin and urlsplit(origin).netloc!=request.headers.get('host')):
                return JSONResponse({'detail':'资料与视频接口仅允许本机同源页面访问'},status_code=403)
        if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            origin = request.headers.get('origin')
            if origin and (urlsplit(origin).netloc != request.headers.get('host') or urlsplit(origin).scheme not in {'http', 'https'}):
                return JSONResponse({'detail': '拒绝来自其他网站的写入请求'}, status_code=403)
        if getattr(app.state,'restoring',False) and request.url.path!='/api/health':return JSONResponse({'detail':'正在恢复数据库，请稍候'},status_code=503)
        if getattr(app.state,'restart_required',False) and request.method in {'POST','PUT','PATCH','DELETE'}:
            return JSONResponse({'detail':'资料已恢复，请重启应用后再进行修改'},status_code=409)
        database=getattr(app.state,'db',None)
        token=REQUEST_DATABASE_EPOCH.set((str(database.path.resolve()),database.epoch)) if database else None
        try:response = await call_next(request)
        finally:
            if token is not None:REQUEST_DATABASE_EPOCH.reset(token)
        if getattr(app.state,'restart_required',False):response.headers['X-App-Restart-Required']='1'
        read_only_post=request.method=='POST' and request.url.path in {'/api/studio/search','/api/studio/search/selection'}
        if database and request.method in {'POST','PUT','PATCH','DELETE'} and not read_only_post and 200<=response.status_code<300 and not request.url.path.endswith('/progress'):
            try:
                from .studio_common import audit
                def save_audit():
                    with database.connect() as con:audit(con,'http.'+request.method,request.url.path)
                await asyncio.to_thread(save_audit)
            except Exception:
                import logging
                logging.getLogger(__name__).warning('操作完成，但写入审计摘要失败')
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN' if request.url.path=='/browse' else 'DENY'
        if request.url.path=='/browse':response.headers['Content-Security-Policy']="frame-ancestors 'self'"
        if response.headers.get('content-type','').startswith('text/html'):
            response.headers['Cache-Control'] = 'no-store'
        elif request.url.path.startswith('/static/') and request.url.path.endswith(('.js','.css')):
            response.headers['Cache-Control'] = 'no-cache'
        if request.url.path.startswith('/api/') and 'Cache-Control' not in response.headers:
            response.headers['Cache-Control'] = 'no-store'
        return response

    app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')

    @app.get('/', include_in_schema=False)
    def index():
        return FileResponse(ROOT / 'templates' / 'lobby.html', headers={'Cache-Control':'no-store'})

    @app.get('/browse',include_in_schema=False)
    def legacy_browser(actor_id:int|None=Query(None,ge=1),embedded:bool=False):
        if actor_id is not None:
            actor=app.state.db.get_actor(actor_id)
            if not actor or actor.get('deleted_at'):raise HTTPException(404,'演员不存在或已移至回收站')
        if embedded and actor_id is None:raise HTTPException(422,'嵌入作品浏览需要明确选择演员')
        return FileResponse(ROOT / 'templates' / 'index.html')

    @app.get('/api/health')
    async def health():
        return {'status': 'ok', 'version': '8.58.0','capabilities':['studio','actor_avatars','actor_work_sync'],'desktop_owned':bool(os.environ.get('AV_DESKTOP_TOKEN')),'requires_restart':getattr(app.state,'restart_required',False)}

    @app.get('/api/workflow/sites')
    def sites(source: str=Query('',pattern='^(|javbus|javdb|merge)$')):
        return app.state.workflow.sites(['javbus','javdb'] if source=='merge' else [source] if source else None)

    @app.post('/api/workflow/sites/confirm')
    def confirm_sites(data: SiteConfirmation):
        return app.state.workflow.confirm_sites(data.sources,data.confirmed,data.fingerprint)

    @app.post('/api/workflow/preview')
    def preview_actor(data: PreviewInput):
        try: return app.state.workflow.preview(data.model_dump(exclude={'site_token'}),data.site_token)
        except ConfirmationRequired: raise
        except ValueError as error: raise HTTPException(422,str(error)) from error
        except CrawlError as error: raise HTTPException(502,str(error)) from error

    @app.get('/api/workflow/previews/{preview_id}/image')
    def preview_image(preview_id: str,candidate_id: str,code: str,site_token: str=''):
        _,candidate=app.state.workflow.candidate(preview_id,candidate_id)
        app.state.workflow.require_sites(site_token,[candidate['profile']['source']])
        work=next((item for item in candidate['examples'] if item['code']==code),None)
        if not work: raise HTTPException(404,'示例作品不存在')
        downloader=ImageDownloader(app.state.settings.get())
        try:
            import io
            from PIL import Image
            raw=downloader.fetch(work['large_cover_url'] or work['cover_url'],work['detail_url'])
            with Image.open(io.BytesIO(raw)) as image:
                mime=Image.MIME.get(image.format,'image/jpeg'); image.verify()
            return Response(raw,media_type=mime,headers={'Cache-Control':'private, max-age=300'})
        except Exception as error: raise HTTPException(502,'示例图片不可用，请查看编号、标题或资料页核对') from error
        finally: downloader.close()

    @app.post('/api/workflow/collect',status_code=202)
    def collect(data: CollectInput):
        workflow=app.state.workflow
        with workflow.lock,app.state.jobs.lock,app.state.settings.lock:
            active=app.state.jobs.status()
            if active and active['state'] in {'queued','running','paused'}: raise HTTPException(409,'已有任务，请等待完成后再确认收集')
            records=[]
            if len({(item.preview_id,item.candidate_id) for item in data.identities})!=len(data.identities):
                raise ConfirmationRequired('确认的主页重复，请重新选择')
            for item in data.identities:
                if not item.confirmed: raise ConfirmationRequired('请先核对单体作品示例并确认女优身份')
                records.append(workflow.candidate(item.preview_id,item.candidate_id))
            allowed=list(dict.fromkeys(candidate['profile']['source'] for _,candidate in records))
            workflow.require_sites(data.site_token,allowed,consume=True)
            actors=[]; actor_sources={}; selected_profiles={}; preview_works={}
            for preview,candidate in records:
                identity=preview['identity']; profile=candidate['profile']
                actor=app.state.db.get_actor(identity['actor_id']) if identity.get('actor_id') else app.state.db.ensure_actor(identity['name'],identity['name_zh'],identity['name_ja'] or profile['name'],identity['aliases'])
                if actor.get('deleted_at'): raise HTTPException(409,'女优已删除，请重新搜索')
                app.state.db.bind_profile(actor['id'],profile['source'],profile['url'],profile['name'])
                preview_works.setdefault(str(actor['id']),[]).extend(candidate['examples'])
                actors.append(actor); actor_sources.setdefault(str(actor['id']),[]).append(profile['source'])
                selected_profiles.setdefault(str(actor['id']),[]).append(profile)
                preview['used']=True
            job=app.state.jobs.start(data.mode,actor_ids=list(dict.fromkeys(actor['id'] for actor in actors)),sources_override=allowed,actor_sources=actor_sources,profiles_override=selected_profiles,preview_works=preview_works) if data.sync else None
            return {'actors':list({actor['id']:actor for actor in actors}.values()),'job':job,'state':'collecting' if job else 'identity_confirmed'}

    @app.post('/api/actors/batch')
    def batch_actors(data: BatchInput):
        if not data.confirmed: raise ConfirmationRequired('请确认操作与所选女优名单')
        ids=[item.actor_id for item in data.changes]
        if len(set(ids))!=len(ids): raise HTTPException(422,'女优名单重复')
        from .database import actor_name,now
        with app.state.jobs.lock,app.state.db.connect() as con:
            for item in data.changes:
                row=con.execute('SELECT deleted_at FROM actors WHERE id=?',(item.actor_id,)).fetchone()
                if not row or row['deleted_at']: raise HTTPException(404,'所选女优已不存在，请重新选择')
                if data.operation=='delete' and app.state.jobs.actor_busy(item.actor_id): raise HTTPException(409,'所选女优正在同步，请先取消任务')
                if item.custom_name and not item.custom_name.isspace():
                    try: actor_name(item.custom_name)
                    except ValueError as error: raise HTTPException(422,str(error)) from error
                for group_id in item.group_ids or []:
                    if not con.execute('SELECT 1 FROM actor_groups WHERE id=?',(group_id,)).fetchone(): raise HTTPException(422,'分组不存在')
                for profile in item.profiles:
                    source=profile.get('source'); parts=urlsplit(profile.get('url',''))
                    pattern=r'/(?:uncensored/)?star/[^/]+/?$' if source=='javbus' else r'/actors/[^/]+/?$'
                    if source not in {'javbus','javdb'} or parts.scheme not in {'http','https'} or parts.netloc!=urlsplit(app.state.settings.get().base_url(source)).netloc or parts.query or parts.fragment or not re.search(pattern,parts.path): raise HTTPException(422,'绑定地址必须是对应资料源的女优主页')
            for item in data.changes:
                if data.operation=='delete': con.execute('UPDATE actors SET deleted_at=? WHERE id=?',(now(),item.actor_id))
                elif data.operation=='manage':
                    if item.custom_name is not None: con.execute('UPDATE actors SET custom_name=? WHERE id=?',(item.custom_name.strip(),item.actor_id))
                    if item.group_ids is not None:
                        con.execute('DELETE FROM actor_group_members WHERE actor_id=?',(item.actor_id,))
                        con.executemany('INSERT INTO actor_group_members VALUES(?,?)',[(item.actor_id,group_id) for group_id in dict.fromkeys(item.group_ids)])
                else:
                    for profile in item.profiles:
                        name=con.execute("SELECT COALESCE(NULLIF(name_ja,''),name) FROM actors WHERE id=?",(item.actor_id,)).fetchone()[0]
                        con.execute('INSERT INTO actor_sources(actor_id,source,profile_url,source_name) VALUES(?,?,?,?) ON CONFLICT DO NOTHING',(item.actor_id,profile['source'],profile['url'],name))
        return {'state':'completed','actor_ids':ids,'count':len(ids)}

    @app.get('/api/actors')
    def actors():
        return app.state.db.actors()

    @app.get('/api/actors/trash')
    def trash():
        return app.state.db.actors(deleted=True)

    @app.get('/api/groups')
    def groups():
        return app.state.db.groups()

    @app.post('/api/groups',status_code=201)
    def add_group(data: GroupInput):
        app.state.backups.snapshot('before-group-create')
        try: return app.state.db.save_group(data.name)
        except (ValueError,sqlite3.IntegrityError) as error: raise HTTPException(422,'分组名称无效或已存在') from error

    @app.put('/api/groups/order')
    def reorder_groups(data: GroupOrder):
        try:app.state.db.reorder_groups(data.group_ids)
        except ValueError as error:raise HTTPException(409,str(error)) from None
        return app.state.db.groups()

    @app.put('/api/groups/{group_id}')
    def rename_group(group_id: int,data: GroupInput):
        app.state.backups.snapshot('before-group-rename')
        try: return app.state.db.save_group(data.name,group_id)
        except (ValueError,sqlite3.IntegrityError) as error: raise HTTPException(422,'分组不存在或名称重复') from error

    @app.delete('/api/groups/{group_id}')
    def delete_group(group_id: int):
        app.state.backups.snapshot('before-group-delete')
        app.state.db.delete_group(group_id)
        return {'message':'分组已删除，女优保留'}

    @app.get('/api/actors/suggest')
    def suggest(q: str=Query(min_length=1,max_length=100),online: bool=False):
        if not q.strip(): raise HTTPException(422,'请输入演员姓名')
        return ActorResolver(app.state.db,app.state.settings.get()).suggest(q.strip(),online)

    @app.post('/api/actors', status_code=201)
    def add_actor(data: ActorInput):
        try:
            return app.state.db.ensure_actor(data.name,data.name_zh,data.name_ja,data.aliases)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get('/api/stats')
    def stats():
        return app.state.db.stats()

    def require_actor(actor_id):
        actor=app.state.db.get_actor(actor_id)
        if not actor or actor.get('deleted_at'):
            raise HTTPException(404, '演员不存在')

    @app.patch('/api/actors/{actor_id}')
    def edit_actor(actor_id: int,data: ActorEdit):
        require_actor(actor_id)
        if data.group_ids is not None:app.state.backups.snapshot('before-actor-groups')
        try: app.state.db.update_actor(actor_id,data.custom_name,data.group_ids)
        except ValueError as error: raise HTTPException(422,str(error)) from error
        return {'message':'女优资料已更新'}

    @app.delete('/api/actors/{actor_id}')
    def delete_actor(actor_id: int):
        require_actor(actor_id)
        if app.state.jobs.actor_busy(actor_id): raise HTTPException(409,'该女优正在同步，请先取消任务再删除')
        if any(ctx.data.get('args',{}).get('actor_id')==actor_id and ctx.data['state'] in {'queued','running','paused','cancelling'} for ctx in app.state.task_hub.contexts.values()):raise HTTPException(409,'该演员正在采集，请先取消任务再删除')
        app.state.db.delete_actor(actor_id)
        return {'message':'女优已移至回收站，可随时恢复'}

    @app.post('/api/actors/{actor_id}/restore')
    def restore_actor(actor_id: int):
        if not app.state.db.get_actor(actor_id): raise HTTPException(404,'女优记录不存在')
        app.state.db.restore_actor(actor_id)
        return {'message':'女优已恢复'}

    @app.get('/api/actors/{actor_id}/terms')
    def terms(actor_id: int):
        require_actor(actor_id)
        return app.state.db.terms(actor_id)

    @app.get('/api/actors/{actor_id}/codes')
    def codes(actor_id: int):
        require_actor(actor_id)
        with app.state.db.connect() as con:
            return [row[0] for row in con.execute('SELECT code FROM identity_works WHERE actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?) ORDER BY code COLLATE NOCASE',(actor_id,))]

    @app.get('/api/actors/{actor_id}/profiles')
    def profiles(actor_id: int):
        require_actor(actor_id)
        return app.state.db.profiles(actor_id)

    @app.put('/api/actors/{actor_id}/profiles')
    def bind_profile(actor_id: int, data: ProfileInput):
        require_actor(actor_id)
        parts = urlsplit(data.url)
        base = urlsplit(app.state.settings.get().base_url(data.source))
        pattern = r'/(?:uncensored/)?star/[^/]+(?:/\d+)?/?$' if data.source == 'javbus' else r'/actors/[^/]+/?$'
        if parts.scheme not in {'http', 'https'} or parts.netloc != base.netloc or not re.search(pattern, parts.path) or parts.fragment:
            raise HTTPException(422, '主页地址必须属于所选资料源，且是演员主页链接')
        app.state.db.bind_profile(actor_id, data.source, data.url, app.state.db.get_actor(actor_id)['name'])
        return {'message': '演员主页已绑定'}

    @app.get('/api/works')
    def works(actor_id: int, genre: list[str] = Query(default=[]), series: list[str] = Query(default=[]), studio: list[str] = Query(default=[]),
              genre_mode: str = Query('and', pattern='^(and|or)$'), q: str = '',
              sort: str = Query('release', pattern='^(release|latest|code|prefix)$'), page: int = Query(1, ge=1),
              page_size: int = Query(24, ge=1, le=100), batch_id: str = '',prefix: list[str] = Query(default=[]),exact_code: str=Query('',max_length=100),
              solo_only: bool=Query(False,deprecated=True,description='单人筛选已移除，此参数保留兼容但不再筛选'),include_genre: list[str]=Query(default=[]),exclude_genre: list[str]=Query(default=[]),
              include_series: list[str]=Query(default=[]),exclude_series: list[str]=Query(default=[]),
              include_studio: list[str]=Query(default=[]),exclude_studio: list[str]=Query(default=[]),video_status: str=Query('all',pattern='^(all|linked|unlinked)$'),year_min:int|None=Query(None,ge=1900,le=2100),year_max:int|None=Query(None,ge=1900,le=2100)):
        require_actor(actor_id)
        if sum(map(len,[genre,series,studio,prefix,include_genre,exclude_genre,include_series,exclude_series,include_studio,exclude_studio])) > 100:
            raise HTTPException(422, '最多选择 100 个筛选条件')
        if year_min and year_max and year_min>year_max:raise HTTPException(422,'起始年份不能晚于结束年份')
        return app.state.db.works(actor_id, genre, series, studio, genre_mode, q, sort, page, page_size, batch_id,prefix,exact_code,
                                  {'genre':include_genre,'series':include_series,'studio':include_studio},
                                  {'genre':exclude_genre,'series':exclude_series,'studio':exclude_studio},video_status=video_status,year_min=year_min,year_max=year_max)

    @app.put('/api/works/{code}/titles')
    def save_titles(code: str,data: TitlesInput):
        if not data.title_zh.strip() or not data.title_ja.strip():
            raise HTTPException(422,'中文标题和日文标题不能为空')
        with app.state.db.connect() as con:
            row=con.execute('SELECT title FROM works WHERE code=?',(code.upper(),)).fetchone()
        if not row: raise HTTPException(404,'作品不存在')
        app.state.db.save_titles(code.upper(),data.title_zh.strip(),data.title_ja.strip(),row['title'],'manual')
        return {'message':'双语标题已保存，自动同步会保留手动校对结果'}

    @app.get('/api/works/{code}/image')
    def image(code: str,kind: str=Query('cover',pattern='^(cover|large)$'),force: bool=False,site_token: str='',local_only:bool=False):
        if not app.state.db.image_work(code.upper()): raise HTTPException(404,'作品不存在')
        local=app.state.jobs.images.local_file(code.upper(),kind)
        if local_only:
            saved=local or app.state.jobs.images.previous_thumbnail(code.upper())
            if saved:return FileResponse(saved[0],media_type=saved[1],headers={'Cache-Control':'private, max-age=300','X-Image-Source':'local'})
            return FileResponse(ROOT/'static/placeholder.svg',media_type='image/svg+xml',headers={'Cache-Control':'private, max-age=60'})
        if local and not force:return FileResponse(local[0],media_type=local[1],headers={'Cache-Control':'private, max-age=86400','X-Image-Source':'local'})
        previous=app.state.jobs.images.previous_thumbnail(code.upper())
        if previous and not force and not app.state.jobs.images.cached(code.upper(),kind):
            return FileResponse(previous[0],media_type=previous[1],headers={'X-Cover-Quality':'previous-cache'})
        if force or not app.state.jobs.images.cached(code.upper(),kind):
            app.state.workflow.require_sites(site_token,app.state.settings.get().sources)
        try:
            path,mime=app.state.actor_work_tools.cover(code.upper(),force) if app.state.settings.get().auto_confirm_rules and kind=='cover' else app.state.jobs.images.get(code.upper(),kind,force)
            return FileResponse(path,media_type=mime,headers={'Cache-Control':'private, max-age=86400' if not force else 'no-cache'})
        except ImageError as error:
            raise HTTPException(502,str(error)) from error

    def lookup_service():
        return CatalogLookup(app.state.db,app.state.settings.get(),crawler_factory) if crawler_factory else CatalogLookup(app.state.db,app.state.settings.get())

    @app.post('/api/lookup/code')
    async def lookup_code(data: CodeInput):
        app.state.workflow.require_sites(data.site_token,['javbus','javdb'] if data.source=='merge' else [data.source])
        try:
            if crawler_factory is not None:return lookup_service().search(data.code,data.source,data.force)
            from .work_route import compatible_work
            class Context:
                async def checkpoint(self):pass
                def progress(self,*args,**values):pass
            payload=await app.state.multi_source.lookup_task(Context(),{'code':data.code,'force':data.force})
            if not payload.get('found'):raise CrawlError(payload.get('message','三级检索未找到作品'))
            work=compatible_work(payload,'routed')
            return {'id':payload['id'],'code':payload['code'],'works':[asdict(work)],'actors':[
                {'key':actor['key'],'name_ja':actor['name'],'name_zh':actor.get('name_zh',''),'display_name':actor['name'],
                 'actor_id':None,'profiles':[]} for actor in payload['actors']],
                'errors':[entry['message'] for entry in payload['errors']],'cached':payload['cached'],
                'title_zh':'','title_ja':payload.get('title','')}
        except ValueError as error: raise HTTPException(422,str(error)) from error
        except CrawlError as error: raise HTTPException(502,str(error)) from error

    @app.post('/api/lookup/import',status_code=201)
    def import_code_actors(data: CodeImport):
        raise ConfirmationRequired('请通过单体作品示例确认女优身份，再收录或收集；旧版直接导入入口已停用')

    @app.get('/api/settings')
    def settings():
        return asdict(app.state.settings.get())

    @app.get('/api/connection')
    def connection():
        return connection_info(app.state.settings.get())

    @app.put('/api/settings')
    def save_settings(data: SettingsInput):
        try:
            return asdict(app.state.settings.save(data.model_dump(exclude_unset=True)))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get('/api/jobs/latest')
    def latest():
        return app.state.jobs.status() or app.state.db.latest_job()

    @app.get('/api/jobs/{job_id}')
    def job(job_id: str):
        active = app.state.jobs.status()
        result = active if active and active['id'] == job_id else app.state.db.get_job(job_id)
        if result is None:
            raise HTTPException(404, '任务不存在')
        return result

    @app.post('/api/refresh', status_code=202)
    def refresh(data: RefreshInput):
        try:
            if data.mode in {'quick','deep','all'}:
                app.state.workflow.require_sites(data.site_token,app.state.settings.get().sources)
                raise ConfirmationRequired('收集作品前需核对单体作品并确认女优身份，请使用确认收集流程')
            if data.mode in {'images','details'}:
                with app.state.workflow.lock,app.state.jobs.lock,app.state.settings.lock:
                    active=app.state.jobs.status()
                    if active and active['state'] in {'queued','running','paused'}: raise BusyError('已有同步任务正在执行')
                    app.state.workflow.require_sites(data.site_token,app.state.settings.get().sources,consume=True)
                    return app.state.jobs.start(data.mode, data.actor_id,data.actor_ids)
            return app.state.jobs.start(data.mode, data.actor_id,data.actor_ids)
        except ConfirmationRequired: raise
        except BusyError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post('/api/jobs/{job_id}/cancel')
    def cancel(job_id: str):
        if not app.state.jobs.cancel(job_id):
            raise HTTPException(409, '任务已结束或不存在')
        return {'message': '正在取消'}

    return app


app = create_app()
