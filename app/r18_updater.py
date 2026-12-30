"""R18 import, official updates and recoverable private DB swaps."""
from __future__ import annotations
import asyncio,json,os,re,shutil,sqlite3,threading,time
import gzip
from contextlib import closing
from pathlib import Path
from unicodedata import normalize
import httpx
from .config import PROJECT_ROOT
from .private_sources import REQUIRED
from .r18_download import OfficialDump
from .r18_storage import access,process_lock
from .studio_common import StudioError

def atomic_json(path,value):
    temporary=path.with_suffix(path.suffix+'.tmp')
    with temporary.open('w',encoding='utf-8') as file:
        json.dump(value,file,ensure_ascii=False,indent=2);file.flush();os.fsync(file.fileno())
    os.replace(temporary,path)

def inspect_database(path,full=False,checkpoint=None):
    path=Path(path)
    with path.open('rb') as file:magic=file.read(16)
    if magic!=b'SQLite format 3\0':raise ValueError('新资料库不是 SQLite 文件')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=5)) as con:
        con.execute('PRAGMA query_only=ON');con.execute('PRAGMA trusted_schema=OFF');con.enable_load_extension(False)
        if checkpoint:
            def sql_check():
                checkpoint();return 0
            con.set_progress_handler(sql_check,100000)
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table,fields in REQUIRED.items():
            if table not in tables or not fields.issubset({r[1] for r in con.execute('PRAGMA table_info("'+table+'")')}):raise ValueError('R18 结构不兼容：'+table)
        if full and con.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError('SQLite 完整性检查未通过')
        counts={label:con.execute('SELECT count(*) FROM '+table).fetchone()[0] for label,table in [('works','derived_video'),('actresses','derived_actress'),('categories','derived_category')]}
        if not all(counts.values()):raise ValueError('新资料库的作品、演员或分类数据为空')
        if full:
            if con.execute("SELECT 1 FROM derived_video WHERE content_id IS NULL OR trim(content_id)='' LIMIT 1").fetchone():raise ValueError('作品缺失关键 content_id')
            if not con.execute("SELECT 1 FROM derived_video WHERE length(trim(dvd_id))>0 AND (length(trim(title_ja))>0 OR length(trim(title_en))>0) LIMIT 1").fetchone():raise ValueError('未找到具有番号与标题的有效作品')
        if full or checkpoint:
            if not con.execute('''SELECT 1 FROM derived_video_actress x JOIN derived_video v ON v.content_id=x.content_id
                JOIN derived_actress a ON a.id=x.actress_id LIMIT 1''').fetchone():raise ValueError('R18 演员关联业务查询失败')
            item=con.execute("SELECT dvd_id FROM derived_video WHERE trim(COALESCE(dvd_id,''))<>'' LIMIT 1").fetchone()
            if not item or not con.execute('''SELECT v.comment_ja,v.comment_en,m.name_ja,m.name_en FROM derived_video v
                LEFT JOIN derived_maker m ON v.maker_id=m.id WHERE v.dvd_id=? LIMIT 1''',item).fetchone():
                raise ValueError('R18 番号、简介和厂商业务查询失败')
            if not con.execute("SELECT 1 FROM derived_maker WHERE COALESCE(NULLIF(name_ja,''),NULLIF(name_en,'')) IS NOT NULL LIMIT 1").fetchone():
                raise ValueError('R18 厂商资料为空')
        manifest={}
        if '__preview_metadata' in tables:
            row=con.execute("SELECT value FROM __preview_metadata WHERE key='manifest'").fetchone()
            if row:manifest=json.loads(row[0])
        match=re.search(r'r18dotdev_dump_(\d{4}-\d{2}-\d{2})',manifest.get('source',''))
        return {**counts,'version':match[1] if match else '未知','size_bytes':path.stat().st_size}

class R18Updater:
    def __init__(self,private,settings,transport=None):
        self.private=private;self.settings=settings
        self.folder=PROJECT_ROOT/'data/private_sources';self.folder.mkdir(parents=True,exist_ok=True)
        self.target=self.folder/'r18.db';self.state_path=self.folder/'r18-update.json'
        self.marker=self.folder/'.r18-swap.json';self.lock_path=self.folder/'.r18-update.lock'
        self.old=self.folder/'.r18-previous.db';self.stage=self.folder/'.r18-update'
        self.lock=threading.Lock();self.current_cache=None;self.current_stamp=None;self.transport=transport
        self.recover()

    def state(self):
        try:return json.loads(self.state_path.read_text('utf-8'))
        except (OSError,ValueError):return {}

    def save(self,**values):
        with self.lock:
            data={**self.state(),**values};atomic_json(self.state_path,data);return data

    def recover(self):
        try:
            with process_lock(self.lock_path):
                if not self.marker.exists():return
                with access(exclusive=True):
                    marker=json.loads(self.marker.read_text('utf-8'))
                    if marker.get('phase')=='verified' and self.target.exists():
                        try:inspect_database(self.target,checkpoint=lambda:None)
                        except (OSError,ValueError,sqlite3.Error):
                            if not self.old.exists():raise
                        else:
                            self.old.unlink(missing_ok=True);self.marker.unlink();return
                    if self.old.exists():
                        os.replace(self.old,self.target)
                        atomic_json(self.state_path,marker.get('previous_state',{}))
                    elif not self.target.exists():raise RuntimeError('更新恢复缺少原始资料库，请保留现场文件')
                    self.marker.unlink();self.save(message='已恢复上次中断的数据库切换',phase='idle')
        except Exception as error:
            self.save(message='更新恢复未完成：'+str(error),phase='recovery_required')

    def status(self):
        with access():
            stamp=(self.target.stat().st_mtime_ns,self.target.stat().st_size) if self.target.exists() else None
            if self.current_stamp!=stamp or self.current_cache is None:
                try:self.current_cache={**inspect_database(self.target),'status':'可用'} if stamp else {'version':'未安装','size_bytes':0,'works':0,'status':'未安装'}
                except (OSError,ValueError,sqlite3.Error):self.current_cache={'version':'未知','size_bytes':stamp[1],'works':0,'status':'无法读取'}
                self.current_stamp=stamp
            state=self.state();current=dict(self.current_cache)
        installed=state.get('installed',{})
        if installed.get('size_bytes')==current['size_bytes'] and installed.get('mtime_ns')==(stamp or (None,None))[0]:current['version']=installed['version']
        return {**state,'current':current,'database_path':str(self.target)}

    def official(self):
        return OfficialDump(self.settings.get().proxy,self.transport)

    def check_official(self):
        try:
            info=self.official().check()
        except httpx.HTTPStatusError as error:
            raise StudioError(str(error),502) from None
        except (httpx.TransportError,ImportError):
            raise StudioError('无法连接 R18 官方更新地址，请检查网络或项目代理',503) from None
        except ValueError as error:
            raise StudioError(str(error),422) from None
        current=self.status()['current']
        return {'current':current,'remote':info,'available':current['status']!='可用' or info['version']>current['version'] or current['version']=='未知'}

    def configured_target(self):
        config=self.private.config()
        configured=config.get('database_path')
        if configured and (PROJECT_ROOT/configured).resolve()!=self.target.resolve():
            raise StudioError('当前私人数据源使用自定义路径。为保留路径设置，请使用现有的本地导入功能。',409)
        if not configured:
            raise StudioError('请先在私人数据源中确认 R18 使用的文件路径，自动更新不会改写路径或启用状态。',409)
        return config

    def check_mappings(self,candidate):
        path=self.private.db.data_dir/'cinema_region_overrides.json'
        if not path.exists():return []
        state=json.loads(path.read_text('utf-8'))
        assignments=state.get('assignments',{})
        regions=[*state.get('names',{}),*assignments.values()]
        makers={int(key) for key in assignments if key.isdecimal()}
        labels=set()
        for region in regions:
            if match:=re.fullmatch(r'([ml])(\d+)',region):
                (makers if match[1]=='m' else labels).add(int(match[2]))
            elif match:=re.fullmatch(r'c(\d+)-(\d+)',region):
                makers.update(map(int,match.groups()))

        def identities(database,table,keys):
            with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=5)) as con:
                con.execute('PRAGMA trusted_schema=OFF')
                return {int(key):{normalize('NFKC',name).strip().casefold() for name in names if name}
                        for key,*names in con.execute(f'SELECT id,name_ja,name_en FROM {table} WHERE CAST(id AS INTEGER) IN (SELECT value FROM json_each(?))',(json.dumps(sorted(keys)),))}

        warnings=[]
        for table,keys,label in [('derived_maker',makers,'厂商'),('derived_label',labels,'厂牌')]:
            if not keys:continue
            new=identities(candidate,table,keys)
            old=identities(self.target,table,keys) if self.target.exists() else {}
            if any(old[key] and new[key] and old[key].isdisjoint(new[key]) for key in old.keys()&new.keys()):
                raise ValueError(f'新版 R18 中手动配置引用的{label}名称发生变化，请核对对应关系。已保留原库及手动设置。')
            if missing:=keys-new.keys():
                warnings.append(f'新版 R18 缺少 {len(missing)} 个手动设置引用的{label}，原有设置已保留。')
        return warnings

    def refresh_derived(self,ctx,info):
        from .manufacturer_analysis import ManufacturerAnalysis
        ctx.progress(0,0,'正在刷新厂商统计与星系数据',phase='analyzing')
        warnings=list(info.get('settings_warnings',[]))
        try:
            ManufacturerAnalysis(self.private.db).refresh_analysis()
        except (StudioError,OSError,sqlite3.Error,ValueError,RuntimeError):
            warnings.append('厂商统计未能刷新。新数据库已启用，可在布局设置重新分析。')
        self.save(warnings=warnings)

    def replace(self,candidate,info):
        with access(exclusive=True):
            if self.marker.exists() or self.old.exists():raise RuntimeError('存在未完成的切换文件，请先重新启动应用恢复')
            for suffix in ('-wal','-shm','-journal'):
                if Path(str(self.target)+suffix).exists():raise RuntimeError('R18 数据库存在 WAL/共享内存或事务日志，可能被其他程序占用；原库未改动')
            before=self.state();atomic_json(self.marker,{'phase':'prepared','previous_state':before})
            moved=False;had_original=self.target.exists();installed_new=False
            try:
                if self.target.exists():os.rename(self.target,self.old);moved=True
                os.rename(candidate,self.target)
                installed_new=True
                verified=inspect_database(self.target,checkpoint=lambda:None)
                if verified['works']!=info['works']:raise ValueError('替换后作品数量与校验结果不一致')
                installed={**info,'size_bytes':self.target.stat().st_size,'mtime_ns':self.target.stat().st_mtime_ns}
                self.save(installed=installed,warnings=[],phase='completed',message='数据库更新成功，校验与替换后读取均通过',updated_at=time.strftime('%Y-%m-%d %H:%M:%S'))
                atomic_json(self.marker,{'phase':'verified','previous_state':before})
            except BaseException:
                if moved:os.replace(self.old,self.target)
                elif installed_new and not had_original:self.target.unlink(missing_ok=True)
                atomic_json(self.state_path,before);self.marker.unlink(missing_ok=True);raise
            # A deletion failure leaves a verified marker for startup cleanup, never rolls back good data.
            try:
                self.old.unlink(missing_ok=True);self.marker.unlink(missing_ok=True)
            except OSError:
                self.save(message='新库已校验并启用，旧版本暂被占用，将在下次启动时清理')
            self.current_stamp=None
            with self.private.lock:self.private.cache.clear()

    def run(self,ctx,cancel,source_path=None,automatic=False):
        from import_r18_preview import import_new_database
        def checkpoint():
            if cancel.is_set():raise RuntimeError('R18 数据库更新已取消，原数据库保留')
        last=[0.0]
        def progress(phase,message,done=0,total=0,**values):
            checkpoint()
            if phase!=ctx.data.get('phase') or time.monotonic()-last[0]>=.5:
                ctx.progress(done,total,message,phase=phase,**values);last[0]=time.monotonic()
        with process_lock(self.lock_path):
            if self.marker.exists():raise RuntimeError('数据库切换需要恢复，请先重新启动应用')
            if self.stage.resolve()!=self.stage or self.target.resolve()!=self.target:
                raise RuntimeError('更新路径包含链接，已停止替换')
            config=self.configured_target() if automatic else None
            progress('checking','正在检查官方数据包版本' if automatic else '正在检查所选本地文件')
            if automatic:
                check=self.check_official()
                if not check['available']:
                    return {'message':'当前数据库已是最新版本','current':check['current']}
                remote=check['remote']
            else:
                source=Path(source_path).resolve(strict=True)
                if not source.is_file() or not source.name.lower().endswith(('.db','.sqlite','.sqlite3','.sql','.sql.gz','.db.gz','.sqlite.gz','.sqlite3.gz')):raise ValueError('请选择 SQLite 数据库或 R18 的 .sql / .sql.gz 备份文件')
                if source==self.target.resolve() or source.is_relative_to(self.stage.resolve()) or source==self.private.db.path.resolve():raise ValueError('不能选择正在使用的私人库、正式作品数据库或更新临时文件')
                if source.name.startswith('.r18-'):raise ValueError('不能选择内部恢复文件')
                source_stamp=(source.stat().st_size,source.stat().st_mtime_ns)
                for suffix in ('-wal','-shm','-journal'):
                    if Path(str(source)+suffix).exists():raise RuntimeError('所选文件存在 SQLite 日志或共享内存，请先关闭编辑该数据库的程序')
            old=self.status()['current']
            if self.stage.exists():shutil.rmtree(self.stage)
            self.stage.mkdir();candidate=self.stage/'new.db'
            try:
                def space(size):
                    needed=max(size+old['size_bytes']*2,size*3,1024**3 if automatic else 0)
                    if shutil.disk_usage(self.folder).free<needed:raise OSError('磁盘可用空间不足，更新至少需要 '+str(round(needed/1024**3,1))+' GiB')
                import hashlib
                if automatic:
                    space(remote['size_bytes'])
                    try:archive,checksum=self.official().download(self.stage,remote,checkpoint,progress,space)
                    except httpx.HTTPStatusError as error:raise StudioError(str(error),502) from None
                    except (httpx.TransportError,ImportError):raise StudioError('R18 数据包下载中断，请检查网络或项目代理后重试',503) from None
                    filename=remote['filename']
                else:
                    space(source_stamp[0]);filename=source.name;archive=self.stage/filename
                    digest=hashlib.sha256();copied=0
                    with source.open('rb') as original,archive.open('xb') as dest:
                        while chunk:=original.read(1024*1024):
                            checkpoint();dest.write(chunk);digest.update(chunk);copied+=len(chunk)
                            progress('copying','正在读取所选文件',copied,source_stamp[0])
                        dest.flush();os.fsync(dest.fileno())
                    if (source.stat().st_size,source.stat().st_mtime_ns)!=source_stamp or copied!=source_stamp[0]:raise RuntimeError('所选文件在读取过程中发生变化，请关闭写入程序后重试')
                    checksum=digest.hexdigest()
                checkpoint()
                with archive.open('rb') as file:magic=file.read(16)
                if magic==b'SQLite format 3\0':archive.rename(candidate)
                elif magic.startswith(b'\x1f\x8b') and not filename.lower().endswith('.sql.gz'):
                    with gzip.open(archive,'rb') as src,candidate.open('xb') as dest:
                        size=0
                        while chunk:=src.read(1024*1024):
                            checkpoint();size+=len(chunk)
                            if size>32*1024**3:raise ValueError('解压数据库超过安全大小限制')
                            dest.write(chunk);progress('extracting','正在解压 SQLite 数据库',size)
                else:
                    progress('extracting','正在读取压缩包中的 PostgreSQL SQL' if magic.startswith(b'\x1f\x8b') else '正在读取 PostgreSQL SQL')
                    try:
                        import_new_database(archive,candidate,progress=lambda table,n,total:progress('indexing' if table=='indexes' else 'importing','正在建立检索索引' if table=='indexes' else f'正在导入 {table} · {n:,} 行',total,imported_rows=total),checkpoint=checkpoint)
                    except RuntimeError as error:
                        checkpoint()
                        if isinstance(error.__cause__,(gzip.BadGzipFile,EOFError)):
                            raise ValueError('官方压缩包无法完整解压，请重试下载') from error
                        raise ValueError(f'无法将 R18 SQL 转换为 SQLite。{error}') from error
                progress('validating','正在验证数据库完整性、结构和数据')
                info=inspect_database(candidate,full=True,checkpoint=checkpoint)
                if info['works']<old['works']*.9:raise ValueError('新库作品数量异常减少超过 10%，已停止替换')
                match=re.search(r'(\d{4}-\d{2}-\d{2})',filename)
                if info['version']=='未知' and match:info['version']=match[1]
                checkpoint();info.update(source_filename=filename,source_sha256=checksum)
                if automatic:
                    if info['version']!=remote['version']:raise ValueError('数据库版本与官方文件名不一致')
                    if config!=self.configured_target():raise RuntimeError('更新期间私人数据源设置已变更，原库保留')
                    info['settings_warnings']=self.check_mappings(candidate)
                # The COPY importer trades durability for throughput in staging. Persist the
                # validated result before the live database is renamed or the old copy removed.
                with candidate.open('r+b') as file:os.fsync(file.fileno())
                progress('replacing','正在关闭读取并安全替换数据库')
                self.replace(candidate,info)
                if automatic:self.refresh_derived(ctx,info)
                ctx.progress(1,1,'R18 数据库更新成功',phase='completed')
                status=self.status()
                return {'message':status['message'],'current':status['current'],'warnings':status.get('warnings',[])}
            except BaseException as error:
                self.save(phase='cancelled' if cancel.is_set() else 'failed',message=str(error));raise
            finally:
                if self.stage.exists():shutil.rmtree(self.stage)

    async def task(self,ctx,args):
        from .task_hub import TaskCancelled
        updater=self
        class Cancellation:
            def is_set(self):
                while not ctx.gate.is_set() and not ctx.cancelled:time.sleep(.1)
                return ctx.cancelled
        worker=asyncio.create_task(asyncio.to_thread(updater.run,ctx,Cancellation(),args.get('source_path'),args.get('automatic',False)))
        try:return await asyncio.shield(worker)
        except asyncio.CancelledError:
            ctx.cancelled=True
            try:await worker
            except Exception:pass
            raise
        except Exception:
            if ctx.cancelled and ctx.data.get('phase') not in {'replacing','analyzing','completed'}:raise TaskCancelled() from None
            raise
