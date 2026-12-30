from __future__ import annotations

import hashlib
import io
import json
import time
import re
import sqlite3
from contextlib import closing,contextmanager,ExitStack
from functools import lru_cache
from pathlib import Path
from threading import Event, Lock, local
from urllib.parse import urlsplit
from uuid import uuid4

from curl_cffi import requests
from PIL import Image,UnidentifiedImageError

from .crawler import REQUIRED_COOKIES
from .sources import Cancelled,CrawlError
from .access_rules import AccessRules,USER_AGENT


class ImageError(CrawlError):
    pass

class ImageChanged(ImageError):
    """An in-flight response must not replace newer user-selected artwork."""


@lru_cache(maxsize=4096)
def _validated_local(path,modified,size):
    if not 0<size<=15*1024*1024:return None
    try:
        with Image.open(path) as picture:
            if picture.format not in {'JPEG','PNG','WEBP','GIF','AVIF'} or not 0<picture.width*picture.height<=30_000_000:return None
            mime=Image.MIME.get(picture.format,'image/jpeg');picture.verify()
        with Image.open(path) as picture:picture.load()
        return mime
    except (OSError,SyntaxError,ValueError,Image.DecompressionBombError):return None


def local_image(directory,key):
    if not re.fullmatch('[a-f0-9]{64}',key or ''):return None
    path=Path(directory)/(key+'.img')
    try:
        if path.is_symlink() or not path.is_file() or path.resolve().parent!=Path(directory).resolve():return None
        stat=path.stat();mime=_validated_local(str(path),stat.st_mtime_ns,stat.st_size)
        if mime:return path,mime
    except OSError:pass
    return None


class ImageDownloader:
    def __init__(self,settings,cancelled: Event | None=None):
        self.settings=settings; self.cancelled=cancelled or Event()
        self.local=local(); self.lock=Lock(); self.sessions=[]
        self.access_rules=AccessRules(settings,self.cancelled)

    def session(self):
        if not hasattr(self.local,'session'):
            self.local.session=requests.Session(impersonate='chrome120',proxy=self.settings.proxy or None,
                trust_env=not bool(self.settings.proxy),use_thread_local_curl=False)
            with self.lock: self.sessions.append(self.local.session)
        return self.local.session

    def fetch(self,url: str,referer: str) -> bytes:
        if (urlsplit(url).hostname or '').removeprefix('www.')=='javbus.com':raise ImageError('JavBus 已停用，保留旧缓存；可通过其他资料源补齐封面')
        from .metadata import PublicFetcher,MetadataError
        from .network import fetch_response
        fetcher=PublicFetcher(proxy=self.settings.proxy,proxy_hosts=(urlsplit(url).hostname,),timeout=min(self.settings.request_timeout,15),retries=0)
        try:return fetch_response(fetcher,url,15*1024*1024,self.cancelled,{'Referer':referer,'Accept':'image/avif,image/webp,image/*;q=0.9'})[0]
        except MetadataError as caught:
            if caught.kind=='cancelled':raise Cancelled('图片下载已取消') from None
            raise ImageError(str(caught)) from None

    def _fetch_once(self,url: str,referer: str) -> bytes:
        return self.fetch(url,referer)

    def close(self):
        for session in self.sessions: session.close()


class ImageStore:
    def __init__(self,db,settings_store):
        self.db=db; self.settings_store=settings_store
        from .config import within_project
        from .private_sources import PrivateSources
        self.private_sources=PrivateSources(db)
        self.directory=within_project(db.data_dir/'images'); self.directory.mkdir(parents=True,exist_ok=True)
        self.lock=Lock(); self.key_locks={};self.deleting=set()

    @contextmanager
    def block_for_delete(self,codes):
        codes=set(codes)
        with self.lock:self.deleting.update(codes)
        try:
            with ExitStack() as stack:
                for code in sorted(codes):
                    for kind in ('cover','large'):stack.enter_context(self._key_lock(code+':'+kind))
                yield
        finally:
            with self.lock:self.deleting.difference_update(codes)

    def _key_lock(self,key):
        with self.lock: return self.key_locks.setdefault(key,Lock())

    def _cached(self,record,requested):
        if record and record['status']=='complete' and record['requested_url']==requested:
            expected=hashlib.sha256(('original:'+record['kind']+':'+record['downloaded_url']).encode()).hexdigest()
            if record['cache_key']!=expected: return None
            path=self.directory/(record['cache_key']+'.img')
            return local_image(self.directory,record['cache_key'])
        return None

    def network_cached(self,url):
        """Recover validated public image bytes, independent of HTTP variant/expiry."""
        if re.search(r'[?&](?:token|key|auth|sig|sign|credential|password)',url,re.I):return None
        from .config import within_project
        try:
            folder=within_project(self.db.data_dir/'network');database=folder/'requests.sqlite3'
            if not database.is_file() or database.is_symlink():return None
            with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=1)) as con:
                con.execute('PRAGMA query_only=ON');con.execute('PRAGMA trusted_schema=OFF');con.enable_load_extension(False)
                rows=con.execute("SELECT body_hash,byte_size FROM responses WHERE url=? AND status=200 AND validation='decoded_image' ORDER BY fetched_at DESC LIMIT 5",(url,)).fetchall()
            for digest,size in rows:
                if not re.fullmatch('[a-f0-9]{64}',digest) or not 0<size<=15*1024*1024:continue
                path=within_project(folder/'bodies'/(digest+'.bin'))
                if path.is_symlink() or not path.is_file():continue
                stat=path.stat()
                if stat.st_size!=size or not _validated_local(str(path),stat.st_mtime_ns,stat.st_size):continue
                raw=path.read_bytes()
                if hashlib.sha256(raw).hexdigest()==digest:return raw
        except (OSError,ValueError,sqlite3.Error):pass
        return None

    def r18_covers(self,code,diagnose=False):
        from .metasources.base import SourceError
        from .metasources.r18local import R18Local
        from .studio_common import StudioError
        try:
            options=self.private_sources.options()
            if options:return R18Local(options).cover_candidates(code,diagnose)
            if diagnose:raise SourceError('disabled','R18 离线库未配置或已停用')
        except (StudioError,OSError,ValueError) as error:
            if diagnose:raise SourceError('source_unavailable',str(error)) from None
            return []
        return []

    def get(self,code: str,kind: str='cover',force: bool=False,downloader=None,retry_missing=False):
        work=self.db.image_work(code)
        if not work: raise ImageError('作品不存在')
        code=work['code']
        cached=self.local_file(code,kind)
        if cached and not force:return cached
        requested=work['large_cover_url'] or work['cover_url']
        with self._key_lock(code+':'+kind):
            if code in self.deleting or not self.db.image_work(code):raise ImageChanged('作品已删除或正在删除，停止获取封面')
            record=self.db.image_record(code,kind)
            cached=self.local_file(code,kind)
            if cached and not force: return cached
            from .cover_quality import acceptable,inspect_file
            quality=inspect_file(cached[0]) if cached else {}
            if quality.get('level')=='high':return cached
            preferred=self.r18_covers(code)
            if preferred and not force:
                with self.db.connect() as con:
                    row=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
                if row and 'metadata_overrides' in row.keys():
                    overrides=json.loads(row['metadata_overrides'] or '{}')
                    if {'cover_url','large_cover_url'}.intersection(overrides):preferred=[]
            if not requested and not preferred: raise ImageError('该作品尚无图片地址，请先补全详情')
            if not preferred and record and record['status']=='failed' and record['requested_url']==requested and not force and not retry_missing and time.time()-record['attempted_at']<60 and not self.network_cached(requested):
                raise ImageError(record['error'])
            settings=self.settings_store.get()
            if not settings.download_images: raise ImageError('图片下载已关闭，可在设置中启用')
            owned=downloader is None
            downloader=downloader or ImageDownloader(settings)
            urls=list(dict.fromkeys([*preferred,*filter(None,(requested,work['cover_url'] if kind=='cover' else ''))]))
            failure='图片下载失败'
            try:
                for url in urls:
                    if cached and record and record['downloaded_url']==url:continue
                    try:
                        from .request_manager import REFRESH
                        token=REFRESH.set(False if url in preferred else REFRESH.get() or force)
                        try:
                            raw=None if force and url not in preferred else self.network_cached(url)
                            if raw is None:raw=downloader.fetch(url,'' if url in preferred else work['detail_url'])
                        finally:REFRESH.reset(token)
                        with Image.open(io.BytesIO(raw)) as image:
                            if image.width*image.height>30000000: raise ImageError('图片尺寸过大，未写入缓存')
                            image.load()
                            if image.format not in {'JPEG','PNG','WEBP','GIF','AVIF'}: raise ImageError('图片格式不受支持')
                            if not acceptable(image.size,quality):raise ImageError('候选图分辨率不足，已保留现有封面')
                            mime=Image.MIME.get(image.format,'image/jpeg')
                        cache_key=hashlib.sha256(('original:'+kind+':'+url).encode()).hexdigest()
                        path=self.directory/(cache_key+'.img')
                        temporary=self.directory/(cache_key+'.'+uuid4().hex+'.part')
                        try:
                            temporary.write_bytes(raw)
                            with self.db.maintenance_lock,self.db.connect() as con:
                                con.execute('BEGIN IMMEDIATE')
                                latest=con.execute('SELECT cover_url,large_cover_url FROM works WHERE code=?',(code,)).fetchone()
                                if not latest:raise ImageChanged('作品已删除，停止保存封面')
                                if (latest['cover_url'],latest['large_cover_url'])!=(work['cover_url'],work['large_cover_url']):
                                    local=self.local_file(code,kind)
                                    if local:return local
                                    raise ImageChanged('封面来源已更新，已停止旧图片的保存')
                                temporary.replace(path)
                                self.db.save_image(code,kind,requested,url,cache_key,mime,connection=con)
                        finally:
                            temporary.unlink(missing_ok=True)
                        return path,mime
                    except ImageChanged:raise
                    except (ImageError,UnidentifiedImageError,OSError,Image.DecompressionBombError) as error:
                        failure=str(error) if isinstance(error,ImageError) else '图片内容无法解码，未缓存验证页或无效文件'
                if cached:return cached
                self.db.save_image(code,kind,requested,error=failure)
                raise ImageError(failure)
            finally:
                if owned: downloader.close()

    def cached(self,code: str,kind: str='cover') -> bool:
        return bool(self.cached_file(code,kind))

    def local_file(self,code: str,kind: str='cover'):
        """A saved work/file association remains valid even after its remote URL expires."""
        work=self.db.image_work(code)
        if not work:return None
        for role in dict.fromkeys((kind,'cover' if kind=='large' else 'large')):
            record=self.db.image_record(work['code'],role)
            if record and record['status']=='complete':
                cached=local_image(self.directory,record['cache_key'])
                if cached:return cached
        return None

    def quality(self,code):
        from .cover_quality import for_work
        return for_work(self.db,code)

    def cached_file(self,code: str,kind: str='cover'):
        work=self.db.image_work(code)
        if not work: return None
        requested=work['large_cover_url'] or work['cover_url']
        record=self.db.image_record(code,kind)
        cached=self._cached(record,requested)
        if cached:return cached
        # 大图地址补齐后，原已缓存且仍属于当前作品的封面可继续显示。
        # 不复用与当前封面/大图地址均无关的旧文件，也不跳过内容哈希核对。
        if kind=='cover' and record and record['downloaded_url'] in {work['cover_url'],work['large_cover_url']}:
            return self._cached(record,record['requested_url'])
        return None

    def previous_thumbnail(self,code):
        """保留旧版已下载封面供展示；不将缩略图标记为已补齐高清原图。"""
        import re
        work=self.db.image_work(code);record=self.db.image_record(code,'cover')
        if not work or not record or record['status']!='complete' or not re.fullmatch('[a-f0-9]{64}',record['cache_key'] or ''):return None
        if record['downloaded_url'] not in {work['cover_url'],work['large_cover_url']}:return None
        path=self.directory/(record['cache_key']+'.img')
        if not path.is_file():return None
        try:
            with Image.open(path) as image:
                mime=Image.MIME.get(image.format,'');image.verify()
                if mime.startswith('image/') and mime!='image/svg+xml':return path,mime
        except (OSError,SyntaxError):pass
        return None
