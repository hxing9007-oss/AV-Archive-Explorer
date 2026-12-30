from __future__ import annotations

import copy
from dataclasses import replace
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Event, RLock, Thread
from uuid import uuid4

from .config import SettingsStore
from .crawler import Crawler
from .database import Database, now
from .models import Profile, Work
from .language import ActorResolver, LanguageError, Translator
from .images import ImageStore,ImageDownloader,ImageError
from .sources import Cancelled, ChallengeError, CrawlError

logger = logging.getLogger(__name__)
SOURCE_NAMES = {'javbus': 'JavBus', 'javdb': 'JavDB'}


class BusyError(RuntimeError):
    pass


class JobManager:
    def __init__(self, db: Database, settings: SettingsStore, crawler_factory=Crawler,translator_factory=Translator):
        self.db, self.settings, self.crawler_factory = db, settings, crawler_factory
        self.translator_factory=translator_factory
        self.images=ImageStore(db,settings)
        self.lock = RLock()
        self.active = None
        self.cancelled = Event()
        self.pause_gate=Event();self.pause_gate.set()
        self.thread = None

    def status(self) -> dict | None:
        with self.lock:
            return copy.deepcopy(self.active)

    def start(self, mode: str, actor_id: int | None = None,actor_ids: list[int] | None=None,sources_override=None,actor_sources=None,profiles_override=None,preview_works=None) -> dict:
        with self.lock:
            if self.active and self.active['state'] in {'queued', 'running','paused'}:
                raise BusyError('已有同步任务正在执行')
            if mode not in {'quick', 'deep', 'all','translate','images','details'}:
                raise ValueError('不支持的同步模式')
            ids = actor_ids or ([row['id'] for row in self.db.actors()] if mode=='all' else [actor_id])
            if not profiles_override:
                from .actor_identity import members
                with self.db.connect() as con:ids=[member for identity in ids for member in members(con,identity)]
            actors = [self.db.get_actor(value) for value in dict.fromkeys(ids)]
            if not actors or any(item is None or item.get('deleted_at') for item in actors):
                raise ValueError('请先添加演员')
            config = self.settings.get()
            if sources_override: config=replace(config,sources=tuple(sources_override))
            if mode=='translate' and config.translation_provider=='off':
                raise ValueError('请先在设置中启用在线翻译或本地 LibreTranslate')
            if mode=='images' and not config.download_images:
                raise ValueError('请先在设置中启用封面下载')
            job = {'id': uuid4().hex, 'mode': mode, 'actor_id': actor_id, 'sources': list(config.sources),
                   'state': 'queued', 'created_at': now(), 'finished_at': None, 'new_count': 0,'actor_sources':actor_sources or {},'selected_profiles':profiles_override or {},'preview_works':preview_works or {},
                   'processed': 0, 'pages': 0, 'detail_done': 0, 'detail_total': 0, 'detail_success': 0,
                   'source_detail_done': 0, 'source_detail_total': 0, 'skipped_details': 0,
                   'translation_total':0,'translation_done':0,'translation_success':0,
                   'image_total':0,'image_done':0,'image_success':0,'actor_ids':[item['id'] for item in actors],
                   'actors_total': len(actors), 'actors_done': 0, 'current_actor': '', 'current_source': '',
                   'current_page': 0, 'total_pages': 0, 'message': '同步任务排队中', 'errors': [], 'error_count': 0, 'results': []}
            self.active = job
            self.cancelled = Event()
            self.pause_gate=Event();self.pause_gate.set()
            self.db.save_job(job)
            self.thread = Thread(target=self._run, args=(actors, config), daemon=True, name='catalog-sync')
            self.thread.start()
            return copy.deepcopy(job)

    def actor_busy(self,actor_id: int) -> bool:
        with self.lock:
            return bool(self.active and self.active['state'] in {'queued','running','paused'} and
                        actor_id in self.active.get('actor_ids',[self.active.get('actor_id')]))

    def cancel(self, job_id: str) -> bool:
        with self.lock:
            if not self.active or self.active['id'] != job_id or self.active['state'] not in {'queued', 'running','paused'}:
                return False
            self.cancelled.set()
            self.pause_gate.set()
            self.active['message'] = '正在取消，等待进行中的请求结束；已入库数据保留'
            self.db.save_job(self.active)
            return True

    def shutdown(self):
        self.cancelled.set()
        self.pause_gate.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)

    def pause(self,job_id,resume=False):
        with self.lock:
            if not self.active or self.active['id']!=job_id or self.active['state'] not in {'queued','running','paused'}:return False
            if resume:self.pause_gate.set();self.active.update(state='running',message='已继续任务')
            else:self.pause_gate.clear();self.active.update(state='paused',message='已暂停，新请求等待继续；在途请求可完成')
            self.db.save_job(self.active);return True

    def _checkpoint(self):
        while not self.pause_gate.wait(.2):
            if self.cancelled.is_set():raise Cancelled('任务已取消，已有资料保留')
        if self.cancelled.is_set():raise Cancelled('任务已取消，已有资料保留')

    def _update(self, **values):
        with self.lock:
            self.active.update(values)
            self.db.save_job(self.active)

    def _error(self, message: str):
        with self.lock:
            self.active['error_count'] += 1
            if len(self.active['errors']) < 100:
                self.active['errors'].append(message)
            self.db.save_job(self.active)

    def _store_listing(self, actor_id: int, work: Work):
        is_new = self.db.upsert(actor_id, work, self.active['id'])
        with self.lock:
            self.active['new_count'] += int(is_new)
            self.active['processed'] += 1

    def _details(self, crawler: Crawler, actor_id: int, source: str, works: list[Work]):
        total = len(works)
        self._update(source_detail_done=0, source_detail_total=total,
                     detail_total=self.active['detail_total'] + total)
        if not works:
            return
        self._update(message=f'正在抓取第 1/{total} 部作品详情分类 · {SOURCE_NAMES[source]}')
        blocked = Event()
        block_reason = {'message': '该资料源要求验证，已暂停后续请求'}

        def fetch(work):
            self._checkpoint()
            crawler.check_cancelled()
            if blocked.is_set():
                raise ChallengeError(block_reason['message'])
            try:
                self.db.mark_detail_failed(work.code,source)
                route=getattr(self,'routed_detail',None)
                return route(work,crawler.check_cancelled,self._update) if route else crawler.detail(work)
            except ChallengeError as error:
                block_reason['message'] = str(error)
                blocked.set()
                raise

        with ThreadPoolExecutor(max_workers=crawler.settings.detail_workers, thread_name_prefix='catalog-detail') as pool:
            futures = {pool.submit(fetch, work): work for work in works}
            try:
                for future in as_completed(futures):
                    crawler.check_cancelled()
                    work = futures[future]
                    try:
                        full = future.result()
                        if full.code != work.code or full.source != source or not full.detail_complete:
                            raise CrawlError('详情结果未通过编号与来源校验')
                        self.db.upsert(actor_id, full, self.active['id'])
                        self.active['detail_success'] += 1
                    except ChallengeError:
                        for pending in futures:
                            pending.cancel()
                        raise
                    except Cancelled:
                        raise
                    except CrawlError as error:
                        self.db.mark_detail_failed(work.code,source)
                        self._error(f'{SOURCE_NAMES[source]} / {work.code}：{error}')
                    except Exception:
                        self.db.mark_detail_failed(work.code,source)
                        logger.exception('详情同步失败：%s', work.code)
                        self._error(f'{SOURCE_NAMES[source]} / {work.code}：详情同步失败，重新同步会自动续爬')
                    done = self.active['source_detail_done'] + 1
                    self._update(detail_done=self.active['detail_done'] + 1, source_detail_done=done,
                                 message=f'正在抓取第 {done}/{total} 部作品详情分类 · {SOURCE_NAMES[source]}')
            except BaseException:
                for future in futures:
                    future.cancel()
                raise

    def _repair_source(self,crawler,actor,source):
        initial_errors=self.active['error_count']; initial_success=self.active['detail_success']
        self._update(current_actor=actor['name'],current_source=source,message=f'正在补齐 {actor["name"]} 的缺失详情 · {SOURCE_NAMES[source]}')
        pending=self.db.pending(actor['id'],source)
        from urllib.parse import urlsplit
        expected=urlsplit(crawler.settings.base_url(source)).netloc
        valid=[]
        for work in pending:
            if urlsplit(work.detail_url).scheme not in {'http','https'} or urlsplit(work.detail_url).netloc!=expected:
                self._error(f'{SOURCE_NAMES[source]} / {work.code}：详情地址与已确认资料源不符，请先更新资料源或重新同步')
            else: valid.append(work)
        self._details(crawler,actor['id'],source,valid)
        errors=self.active['error_count']-initial_errors
        successful=self.active['detail_success']-initial_success
        return {'actor_id':actor['id'],'name':actor['name'],'source':source,
                'state':'completed' if not errors else 'partial' if successful else 'failed',
                'pages':0,'new_count':0,'detail_count':len(pending),'repaired':successful}

    def _sync_source(self, crawler: Crawler, actor: dict, source: str, deep: bool) -> dict:
        actor_id = actor['id']
        initial_errors = self.active['error_count']
        initial_new = self.active['new_count']
        self._update(current_actor=actor['name'], current_source=source,
                     message=f'正在查找 {actor["name"]} 的 {SOURCE_NAMES[source]} 演员主页')
        cached = self.db.profiles(actor_id, source)
        if self.active.get('selected_profiles'):
            profiles=[Profile(**profile) for profile in self.active['selected_profiles'].get(str(actor_id),[]) if profile['source']==source]
        else:
            profiles = [Profile(row['source_name'], row['profile_url'], source) for row in cached] if cached else crawler.resolve(actor.get('name_ja') or actor['name'], source)
        if not profiles:
            raise CrawlError('没有找到演员主页')
        for profile in profiles:
            self.db.bind_profile(actor_id, source, profile.url, profile.name)
            if not actor.get('name_ja'):
                self.db.set_actor_names(actor_id,name_ja=profile.name,aliases=[actor['name'],profile.name])
        statuses = self.db.statuses(actor_id, source)
        queue = {}
        source_pages = 0
        scan_ok = True
        seen = set()
        for profile in profiles:
            url, page, total_pages = crawler.first_page(source, profile.url), 1, 1
            visited, signatures = set(), set()
            try:
                while url:
                    crawler.check_cancelled()
                    if page > crawler.settings.max_pages:
                        raise CrawlError('已达到翻页上限，未标记为完整扫描')
                    if url in visited:
                        raise CrawlError('检测到分页链接循环，已停止该主页扫描')
                    visited.add(url)
                    self._update(current_page=page, total_pages=total_pages,
                                 message=f'正在扫描 {actor["name"]} · {SOURCE_NAMES[source]} 第 {page} 页')
                    listing = crawler.listing(source, url, page)
                    signature = tuple(sorted(work.code for work in listing.works))
                    if signature and signature in signatures:
                        raise CrawlError('分页返回重复页面，未标记为完整扫描')
                    signatures.add(signature)
                    total_pages = max(total_pages, listing.total_pages)
                    for work in listing.works:
                        if work.code in seen:
                            continue
                        seen.add(work.code)
                        self._store_listing(actor_id, work)
                        if deep or not statuses.get(work.code, False):
                            queue[work.code] = work
                        else:
                            self.active['skipped_details'] += 1
                    source_pages += 1
                    self._update(pages=self.active['pages'] + 1, total_pages=total_pages)
                    url = listing.next_url
                    page += 1
                self.db.mark_scanned(actor_id, source, profile.url)
            except (ChallengeError,Cancelled):
                raise
            except CrawlError as error:
                scan_ok = False
                self._error(f'{actor["name"]} / {SOURCE_NAMES[source]}：{error}')
        for work in self.db.pending(actor_id, source):
            if self.active.get('selected_profiles') and work.code not in seen: continue
            queue.setdefault(work.code, work)
        self._details(crawler, actor_id, source, list(queue.values()))
        errors = self.active['error_count'] - initial_errors
        return {'actor_id': actor_id, 'name': actor['name'], 'source': source,
                'state': 'completed' if not errors else 'partial' if scan_ok or seen else 'failed',
                'pages': source_pages, 'new_count': self.active['new_count'] - initial_new,
                'detail_count': len(queue), 'scan_complete': scan_ok}

    def _localize(self,actor,translator):
        if not translator.enabled:
            return None
        titles=self.db.pending_titles(actor['id'])
        genres=self.db.pending_genres(actor['id'])
        metadata=self.db.pending_metadata(actor['id'])
        batch_size=translator.settings.translation_batch_size if hasattr(translator,'settings') else 4
        tasks=([('titles',titles[index:index+batch_size]) for index in range(0,len(titles),batch_size)]
               if hasattr(translator,'bilingual_many') else [('title',item) for item in titles])+[('genre',item) for item in genres]+[('metadata',item) for item in metadata]
        if not tasks:
            return None
        initial_errors=self.active['error_count']; successful=0; consecutive_errors=0
        total=len(titles)+len(genres)+len(metadata)
        self._update(translation_total=self.active['translation_total']+total,
                     message=f'正在补全 {actor["name"]} 的中日文标题与中文标签 · 0/{total}')
        def translate(kind,item):
            self._checkpoint()
            if self.cancelled.is_set(): raise Cancelled('任务已取消')
            if kind=='titles': return translator.bilingual_many(item)
            if kind=='title': return translator.bilingual(item['code'],item['title'])
            if kind=='metadata':
                zh,detected=translator.translate(item['original'],'zh')
                from .language import has_kana
                ja=item['original'] if detected.lower().startswith('ja') or has_kana(item['original']) else translator.translate(item['original'],'ja')[0]
                return zh,ja
            return translator.translate(item,'zh')[0]
        workers=translator.settings.translation_workers if hasattr(translator,'settings') else self.settings.get().translation_workers
        with ThreadPoolExecutor(max_workers=workers,thread_name_prefix='metadata-translate') as pool:
            futures={pool.submit(translate,kind,item):(kind,item) for kind,item in tasks}
            done=0
            try:
                for future in as_completed(futures):
                    if self.cancelled.is_set(): raise Cancelled('任务已取消，已保存译文保留')
                    kind,item=futures[future]
                    units=len(item) if kind=='titles' else 1
                    pause=False
                    try:
                        result=future.result()
                        if kind=='titles':
                            for title in item:
                                zh,ja=result[title['code']]
                                self.db.save_titles(title['code'],zh,ja,title['title'])
                        elif kind=='title': self.db.save_titles(item['code'],result[0],result[1],item['title'])
                        elif kind=='metadata': self.db.save_metadata(item['kind'],item['original'],*result)
                        else: self.db.save_genre_label(item,result)
                        successful+=units; consecutive_errors=0
                        self.active['translation_success']+=units
                    except LanguageError as error:
                        if kind=='titles':
                            for title in item: self.db.fail_title(title['code'],str(error))
                        elif kind=='title': self.db.fail_title(item['code'],str(error))
                        label='标题批次 '+','.join(title['code'] for title in item) if kind=='titles' else '标题 '+item['code'] if kind=='title' else '系列/制作商 '+item['original'] if kind=='metadata' else '类别 '+item
                        self._error(label+'：'+str(error))
                        consecutive_errors+=1
                        if translator.unavailable.is_set() or consecutive_errors>=3:
                            pause=True
                    done+=units
                    self._update(translation_done=self.active['translation_done']+units,
                                 message=f'正在补全 {actor["name"]} 的中日文标题与中文标签 · {done}/{total}')
                    if pause:
                        for pending in futures: pending.cancel()
                        break
            except BaseException:
                for future in futures: future.cancel()
                raise
        errors=self.active['error_count']-initial_errors
        return {'actor_id':actor['id'],'name':actor['name'],'source':'localization',
                'state':'completed' if not errors else 'partial' if successful else 'failed','translated':successful}

    def _cache_images(self,actor,settings):
        if not settings.download_images: return
        codes=[code for code in self.db.image_codes(actor['id']) if not self.images.cached(code)]
        result={'actor_id':actor['id'],'name':actor['name'],'source':'images','state':'completed','cached':0}
        if not codes: return result
        successful=0; errors=0
        self._update(image_total=self.active['image_total']+len(codes),message=f'正在缓存 {actor["name"]} 的封面图片 · 0/{len(codes)}')
        downloader=ImageDownloader(settings,self.cancelled)
        def download_one(code):
            self._checkpoint()
            return self.images.get(code,downloader=downloader)
        try:
            with ThreadPoolExecutor(max_workers=settings.image_workers,thread_name_prefix='cover-cache') as pool:
                futures={pool.submit(download_one,code):code for code in codes}
                failures=0
                for future in as_completed(futures):
                    if self.cancelled.is_set():
                        for pending in futures: pending.cancel()
                        raise Cancelled('任务已取消，已缓存图片保留')
                    try:
                        future.result(); success=self.active['image_success']+1; failures=0; successful+=1
                    except ImageError as error:
                        self._error(f'封面 {futures[future]}：{error}'); failures+=1; errors+=1; success=self.active['image_success']
                    done=self.active['image_done']+1
                    self._update(image_done=done,image_success=success,
                                 message=f'正在缓存封面图片 · {done}/{self.active["image_total"]}')
                    if failures>=5:
                        for pending in futures: pending.cancel()
                        break
        finally: downloader.close()
        return {**result,'state':'completed' if not errors else 'partial' if successful else 'failed','cached':successful}

    def _run(self, actors, settings):
        crawler = None
        translator=None
        try:
            self._update(state='running', message='正在连接资料源')
            if self.active['mode'] not in {'translate','images'}:
                crawler = self.crawler_factory(settings, self.cancelled)
                crawler.network_refresh=True
                crawler.pause_gate=self.pause_gate
            translator=self.translator_factory(self.db,settings,self.cancelled)
            for actor in actors:
                self._checkpoint()
                self._update(current_actor=actor['name'])
                for work in self.active.get('preview_works',{}).get(str(actor['id']),[]):
                    self.active['new_count']+=int(self.db.upsert(actor['id'],Work(**work),self.active['id']))
                self._update()
                self.db.mark_attempt(actor['id'])
                if self.active['mode']!='details' and not actor.get('name_ja') and settings.online_name_lookup:
                    self._update(message=f'正在匹配 {actor["name"]} 的中文别名与日文姓名')
                    matches=ActorResolver(self.db,settings).suggest(actor['name'],online=True)['items']
                    exact=[item for item in matches if item['score']>=0.99 and item.get('name_ja')]
                    if len(exact)==1:
                        self.db.set_actor_names(actor['id'],exact[0].get('name_zh',''),exact[0]['name_ja'],exact[0]['aliases'])
                        actor=self.db.get_actor(actor['id'])
                actor_results = []
                for source in settings.sources if crawler else []:
                    if self.active.get('actor_sources') and source not in self.active['actor_sources'].get(str(actor['id']),[]): continue
                    crawler.check_cancelled()
                    try:
                        result = self._repair_source(crawler,actor,source) if self.active['mode']=='details' else self._sync_source(crawler, actor, source, self.active['mode'] == 'deep')
                    except Cancelled:
                        raise
                    except CrawlError as error:
                        self._error(f'{actor["name"]} / {SOURCE_NAMES[source]}：{error}')
                        result = {'actor_id': actor['id'], 'name': actor['name'], 'source': source, 'state': 'failed'}
                    except Exception:
                        logger.exception('资料源同步异常')
                        self._error(f'{actor["name"]} / {SOURCE_NAMES[source]}：同步异常，请查看终端日志')
                        result = {'actor_id': actor['id'], 'name': actor['name'], 'source': source, 'state': 'failed'}
                    actor_results.append(result)
                    with self.lock:
                        self.active['results'].append(result)
                    self._update()
                if self.active['mode']!='details' and actor_results and all(result['state'] == 'completed' for result in actor_results):
                    self.db.mark_synced(actor['id'])
                if self.active['mode']=='details':
                    image_result=localized=None
                elif crawler and settings.download_images and translator.enabled:
                    with ThreadPoolExecutor(max_workers=2,thread_name_prefix='assets-and-titles') as assets:
                        image_future=assets.submit(self._cache_images,actor,settings)
                        title_future=assets.submit(self._localize,actor,translator)
                        localized=title_future.result(); image_result=image_future.result()
                else:
                    image_result=self._cache_images(actor,settings) if self.active['mode']!='translate' else None
                    localized=self._localize(actor,translator) if self.active['mode']!='images' else None
                if image_result:
                    with self.lock: self.active['results'].append(image_result)
                if localized:
                    with self.lock: self.active['results'].append(localized)
                elif not crawler and self.active['mode']!='images':
                    with self.lock: self.active['results'].append({'actor_id':actor['id'],'source':'localization','state':'completed','translated':0})
                self._update(actors_done=self.active['actors_done'] + 1)
            self._checkpoint()
            state = 'completed'
            if self.active['error_count']:
                state = 'failed' if all(result['state'] == 'failed' for result in self.active['results']) else 'partial'
            message = (f'详情补齐完成：成功 {self.active["detail_success"]}/{self.active["detail_total"]} 部' if self.active['mode']=='details' else
                       f'封面缓存完成：新增 {self.active["image_success"]} 张图片' if self.active['mode']=='images' else
                       f'双语资料补全完成：新增 {self.active["translation_success"]} 项译文' if not crawler else
                       f'同步完成：新增 {self.active["new_count"]} 部，已完成 {self.active["detail_success"]} 次详情分类抓取，补全 {self.active["translation_success"]} 项译文')
            if state == 'failed':
                message = '同步失败：' + self.active['errors'][0]
            elif state == 'partial':
                message += f'，{self.active["error_count"]} 项未完成，可重新同步续爬'
            self._update(state=state, finished_at=now(), message=message)
        except Cancelled as error:
            self._update(state='cancelled', finished_at=now(), message=str(error))
        except Exception:
            logger.exception('同步任务异常')
            self._update(state='failed', finished_at=now(), message='同步任务异常退出，已入库数据保留，请查看终端日志')
        finally:
            if crawler:
                crawler.close()
            if translator: translator.close()
