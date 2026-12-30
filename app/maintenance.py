"""SQLite 在线快照、可预览恢复和只读体检。恢复不会静默替换数据。"""
from __future__ import annotations
from contextlib import closing
import hashlib,json,re,shutil,sqlite3,stat,time,zipfile
from bs4 import BeautifulSoup
from pathlib import Path,PurePosixPath
from threading import Lock
from uuid import uuid4
from .database import now
from .language import match_key
from .metadata import MetadataError,public_url
from .studio_common import StudioError,audit,digest,dumps,require_confirmation
from .video import code_key

def sha_file(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):result.update(chunk)
    return result.hexdigest()

MIGRATION_SNAPSHOTS = {'before-actor-workspace-v1','before-metadata-only-v1','before-multi-source-extension',
    'before-source-catalog-v5','before-synopsis-sources-v7','before-source-groups-v6','before-new-releases-v1',
    'before-official-sample-gallery','before-sample-validation-v2','before-bilingual-summaries-v2','before-work-quality-v1','before-openlist-video-v1','before-cinema-v1'}


class Backups:
    def __init__(self,db,routine=True):
        self.routine=routine
        self.db=db;self.root=db.data_dir/'backups';self.root.mkdir(exist_ok=True);self.previews={}
        for folder in self.root.glob('.restore-*'):
            if folder.is_dir() and not folder.is_symlink() and folder.resolve().is_relative_to(self.root.resolve()):shutil.rmtree(folder,ignore_errors=True)
    def snapshot(self,reason='manual'):
        if not self.routine and reason!='manual' and reason not in MIGRATION_SNAPSHOTS:return None
        path=self.root/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:10]+'.sqlite3')
        with self.db.maintenance_lock,self.db.connect() as source:
            with closing(sqlite3.connect(path)) as target:source.backup(target)
        with self.db.connect() as con:audit(con,'backup.snapshot',path.name,None,{'reason':reason})
        return path.name
    def summary(self,con):
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        names=('works','actors','actor_works','work_terms','work_preferences','actor_profiles','rag_documents','saved_searches')
        return {'schema_version':con.execute('PRAGMA user_version').fetchone()[0],
            'counts':{name:con.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in names if name in tables}}
    def create(self,include_images=True,reason='manual'):
        if not self.routine and reason not in {'manual','before-restore'} and reason not in MIGRATION_SNAPSHOTS:return None
        name=uuid4().hex+'.zip';path=self.root/name;staging=self.root/(name+'.dbpart')
        try:
            configs={}
            with self.db.maintenance_lock,self.db.connect() as source:
                with closing(sqlite3.connect(staging)) as target:
                    source.backup(target);summary=self.summary(target)
                for filename in ('settings.json','desktop.json','desktop_state.json','.openlist.key','metadata_sources.json'):
                    source_file=self.db.data_dir/filename
                    if source_file.is_file() and not source_file.is_symlink():configs[filename]=source_file.read_bytes()
            manifest={'format':'yingku-local-v1','created_at':now(),'reason':reason,**summary,'database_sha256':sha_file(staging),'includes_images':bool(include_images),'files':{}}
            # 压缩在快照完成后进行，避免封面较多时阻塞日常只读检索。
            with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
                archive.write(staging,'library.sqlite3')
                for filename,content in configs.items():
                    archive.writestr(filename,content);manifest['files'][filename]=hashlib.sha256(content).hexdigest()
                if include_images and (self.db.data_dir/'images').is_dir():
                    for image in (self.db.data_dir/'images').iterdir():
                        if image.is_file() and not image.is_symlink() and re.fullmatch(r'[a-f0-9]{64}\.img',image.name):archive.write(image,'images/'+image.name)
                    samples=self.db.data_dir/'images/samples'
                    if samples.is_dir():
                        for image in samples.glob('*/*.img'):
                            relative=image.relative_to(self.db.data_dir).as_posix()
                            if image.is_file() and not image.is_symlink() and image.resolve().is_relative_to(samples.resolve()) and re.fullmatch(r'images/samples/[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[a-f0-9]{64}\.img',relative):archive.write(image,relative)
                archive.writestr('manifest.json',dumps(manifest))
            with self.db.connect() as con:audit(con,'backup.create',name,None,{'reason':reason,'images':include_images})
            return {'id':name,'size':path.stat().st_size,'manifest':manifest}
        except BaseException:
            path.unlink(missing_ok=True);raise
        finally:staging.unlink(missing_ok=True)
    def path(self,identity):
        if not re.fullmatch(r'[a-f0-9]{32}\.zip',identity):raise StudioError('备份标识无效')
        path=self.root/identity
        if not path.is_file():raise StudioError('备份不存在',404)
        return path
    def list(self):
        items=[]
        for path in sorted(self.root.glob('*.zip'),key=lambda p:p.stat().st_mtime,reverse=True)[:100]:
            try:
                with zipfile.ZipFile(path) as archive:
                    info=archive.getinfo('manifest.json')
                    if info.file_size>65536:continue
                    manifest=json.loads(archive.read(info))
                if manifest.get('format')=='yingku-local-v1':items.append({'id':path.name,'size':path.stat().st_size,'manifest':manifest})
            except (OSError,ValueError,KeyError,zipfile.BadZipFile):continue
        return items
    def validate_archive(self,path):
        try:
            with zipfile.ZipFile(path) as archive:
                infos=archive.infolist()
                if len(infos)>100000 or sum(i.file_size for i in infos)>2*1024**3:raise StudioError('备份内容过大')
                seen=set()
                for info in infos:
                    name=info.filename;relative=PurePosixPath(name)
                    if name in seen or relative.is_absolute() or '..' in relative.parts or '\\' in name or stat.S_ISLNK(info.external_attr>>16):raise StudioError('备份包含不安全路径或重复条目')
                    seen.add(name)
                    if name not in {'manifest.json','library.sqlite3','settings.json','desktop.json','desktop_state.json','.openlist.key','metadata_sources.json'} and not re.fullmatch(r'images/(?:samples/[A-Za-z0-9][A-Za-z0-9._-]{0,99}/)?[a-f0-9]{64}\.img',name):raise StudioError('备份包含不支持的文件')
                    if info.file_size>512*1024**2 or (info.compress_size and info.file_size/info.compress_size>300):raise StudioError('备份条目过大或压缩比例异常')
                if archive.getinfo('manifest.json').file_size>65536:raise StudioError('备份清单过大')
                manifest=json.loads(archive.read('manifest.json'))
                if manifest.get('format')!='yingku-local-v1':raise StudioError('不是本软件的备份格式')
                for filename,expected in manifest.get('files',{}).items():
                    if filename not in {'settings.json','desktop.json','desktop_state.json','.openlist.key','metadata_sources.json'} or hashlib.sha256(archive.read(filename)).hexdigest()!=expected:raise StudioError('备份配置校验失败')
                return manifest
        except (OSError,ValueError,KeyError,zipfile.BadZipFile):raise StudioError('备份文件损坏或格式不完整') from None
    def preview(self,identity):
        path=self.path(identity);manifest=self.validate_archive(path);token=uuid4().hex
        folder=self.root/('.restore-'+token);folder.mkdir();staged=folder/'library.sqlite3'
        try:
            with zipfile.ZipFile(path) as archive,archive.open('library.sqlite3') as source,staged.open('wb') as target:shutil.copyfileobj(source,target,1024*1024)
            if sha_file(staged)!=manifest.get('database_sha256'):raise StudioError('数据库校验摘要不一致，禁止恢复')
            with closing(sqlite3.connect('file:'+staged.resolve().as_posix()+'?mode=ro',uri=True)) as con:
                con.execute('PRAGMA trusted_schema=OFF')
                check=con.execute('PRAGMA quick_check').fetchone()[0]
                if check!='ok':raise StudioError('备份数据库完整性检查未通过')
                summary=self.summary(con)
                required={'works','actors','actor_works','work_terms','work_preferences','actor_profiles','studio_settings','managed_tasks'}
                tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not required<=tables or summary['schema_version']!=9:raise StudioError('此恢复入口只接受版本 9 完整备份；旧版本请使用离线回滚工具')
            with self.db.connect() as con:current=self.summary(con)
            self.previews[token]={'backup_id':identity,'path':staged,'expires_at':time.time()+900,'archive_hash':sha_file(path)}
            return {'preview_id':token,'backup_id':identity,'backup':summary,'current':current,'manifest':manifest,
                    'message':'恢复会替换当前资料；确认后会先备份当前状态。恢复完成需重新启动应用。'}
        except BaseException:
            shutil.rmtree(folder,ignore_errors=True);raise
    def restore(self,token,confirmed=False,phrase=''):
        require_confirmation(confirmed)
        if phrase!='恢复当前资料':raise StudioError('请输入“恢复当前资料”完成确认',428)
        preview=self.previews.get(token)
        if not preview or preview['expires_at']<time.time():raise StudioError('恢复预览已过期，请重新预览',409)
        path=self.path(preview['backup_id'])
        if sha_file(path)!=preview['archive_hash']:raise StudioError('备份在预览后发生变化，禁止恢复',409)
        with self.db.maintenance_lock:
            before=self.create(True,'before-restore')
            changes=[]
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    if info.filename in {'manifest.json','library.sqlite3'}:continue
                    destination=self.db.data_dir/info.filename
                    if destination.is_symlink() or not destination.resolve().is_relative_to(self.db.data_dir.resolve()):raise StudioError('恢复目标超出数据目录或指向符号链接')
                    staged=preview['path'].parent/info.filename
                    staged.parent.mkdir(parents=True,exist_ok=True)
                    with archive.open(info) as source,staged.open('wb') as target:shutil.copyfileobj(source,target)
                    changes.append((destination,staged,destination.exists()))
            database_changed=False;applied=[]
            try:
                with closing(sqlite3.connect('file:'+preview['path'].resolve().as_posix()+'?mode=ro',uri=True)) as source:
                    with self.db.connect() as target:source.backup(target)
                database_changed=True
                for destination,staged,existed in changes:
                    destination.parent.mkdir(parents=True,exist_ok=True)
                    staged.replace(destination);applied.append((destination,existed))
            except BaseException as error:
                try:
                    with zipfile.ZipFile(self.path(before['id'])) as safety:
                        if database_changed:
                            old_db=preview['path'].parent/'rollback.sqlite3'
                            with safety.open('library.sqlite3') as source,old_db.open('wb') as target:shutil.copyfileobj(source,target)
                            with closing(sqlite3.connect(old_db)) as source:
                                with self.db.connect() as target:source.backup(target)
                        for destination,existed in reversed(applied):
                            relative=destination.relative_to(self.db.data_dir).as_posix()
                            if existed:
                                with safety.open(relative) as source,destination.open('wb') as target:shutil.copyfileobj(source,target)
                            else:destination.unlink(missing_ok=True)
                except BaseException:raise StudioError('恢复失败且自动回退未完成，请停止操作并使用安全备份 '+before['id'],500) from None
                raise StudioError('恢复未完成，已回退到恢复前状态。安全备份：'+before['id'],500) from error
            with self.db.connect() as con:audit(con,'backup.restore',preview['backup_id'],None,{'before_backup':before['id']})
            self.db.epoch+=1
        self.previews.pop(token,None);shutil.rmtree(preview['path'].parent,ignore_errors=True)
        return {'restored':True,'requires_restart':True,'safety_backup':before['id'],'message':'恢复完成，恢复前状态已另存备份。请重启应用后继续修改资料。'}

class HealthCheck:
    def __init__(self,db,metadata,catalog):
        self.db=db;self.metadata=metadata;self.catalog=catalog
        self.media_lock=Lock()
        self.media_snapshot=None

    def media_stamp(self):
        stamp=[]
        for path in (self.db.path,Path(str(self.db.path)+'-wal')):
            try:
                info=path.stat()
            except FileNotFoundError:
                stamp.append(None)
            else:
                stamp.append((info.st_size,info.st_mtime_ns))
        return tuple(stamp)

    def media_report(self, kind, page, size, *, refresh=False):
        previous=self.media_snapshot
        with self.media_lock:
            stamp=self.media_stamp()
            snapshot=self.media_snapshot
            if (snapshot is None or snapshot[0]!=stamp or time.monotonic()-snapshot[1]>=30
                    or refresh and snapshot is previous):
                work_count,counts,groups=self.scan_media()
                snapshot=(stamp,time.monotonic(),work_count,counts,groups)
                self.media_snapshot=snapshot
        _,_,work_count,counts,groups=snapshot
        filtered=groups[kind]
        start=(page-1)*size
        return {'work_count':work_count,'counts':counts,'items':filtered[start:start+size],
                'total':len(filtered),'page':page,'page_size':size}

    def scan_media(self):
        from .summaries import SUMMARY_TEXT_FIELDS
        from .synopsis_text import invalid_reason

        fields=', '.join(SUMMARY_TEXT_FIELDS)
        with self.db.connect() as con:
            works=con.execute(f'SELECT code,title,title_zh,release_date,{fields} FROM works ORDER BY release_date DESC,code').fetchall()
            cover_rows=con.execute("SELECT code,cache_key FROM work_images WHERE status='complete' AND kind IN ('cover','large')").fetchall()
            sample_rows=con.execute("SELECT code,cache_name FROM work_samples WHERE state='complete'").fetchall()
        images=self.db.data_dir/'images';samples=images/'samples'
        def present(path):
            try:
                info=path.stat()
                return stat.S_ISREG(info.st_mode) and info.st_size>0
            except OSError:return False
        covers={row['code'] for row in cover_rows if re.fullmatch(r'[a-f0-9]{64}',row['cache_key'] or '')
                and present(images/(row['cache_key']+'.img'))}
        stills=set()
        for row in sample_rows:
            code,name=row['code'],row['cache_name']
            if code not in stills and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}',code) and re.fullmatch(r'[a-f0-9]{64}\.img',name or '') and present(samples/code/name):
                stills.add(code)
        groups={key:[] for key in ('cover','summary','stills','any')}
        for row in works:
            code,title=row['code'],row['title_zh'] or row['title']
            missing=[]
            if code not in covers:missing.append('cover')
            if not any(row[field] and not invalid_reason(row[field],title,code) for field in SUMMARY_TEXT_FIELDS):missing.append('summary')
            if code not in stills:missing.append('stills')
            if not missing:continue
            item={'code':code,'title':title,'release_date':row['release_date'],'missing':missing}
            groups['any'].append(item)
            for field in missing:groups[field].append(item)
        return len(works),{kind:len(items) for kind,items in groups.items()},groups

    async def scan(self,ctx,args):
        issues=[]
        def add(kind,entity,message,**detail):issues.append({'kind':kind,'entity':str(entity),'message':message,**detail})
        with self.db.connect() as con:
            works=[dict(r) for r in con.execute('SELECT code,title,description,detail_url,cast_count,performers_json FROM works')]
            tags={r[0]:r[1] for r in con.execute('SELECT code,COUNT(*) FROM work_terms GROUP BY code')}
            links={}
            for row in con.execute('SELECT actor_id,code FROM actor_works'):links.setdefault(row[1],set()).add(row[0])
            aliases={}
            for row in con.execute('SELECT actor_id,normalized FROM actor_aliases'):aliases.setdefault(row[1],set()).add(row[0])
            tag_rows=[r[0] for r in con.execute('SELECT DISTINCT name FROM work_terms')]
        normalized={}
        for row in works:normalized.setdefault(code_key(row['code']),[]).append(row['code'])
        for codes in normalized.values():
            if len(codes)>1:add('duplicate_works',codes[0],'番号忽略分隔符后相同，仅为疑似重复',codes=codes)
        for alias,ids in aliases.items():
            if len(ids)>1:add('duplicate_actors',alias,'多个演员使用相同别名，不会自动合并',actor_ids=sorted(ids))
        for index,row in enumerate(works):
            await ctx.checkpoint();code=row['code']
            if not links.get(code):add('missing_actor_links',code,'没有稳定的演员关联；可在作品详情中人工绑定')
            if not tags.get(code):add('missing_tags',code,'作品尚未保存类别标签')
            if not row['description'].strip():add('missing_description',code,'作品简介为空，可选择可信资料源补全')
            if row['cast_count'] is not None and row['cast_count']>0 and len(links.get(code,set()))>row['cast_count']:
                add('suspect_actor_links',code,'本地关联人数大于来源记录人数，请人工核对',linked=len(links[code]),reported=row['cast_count'])
            try:performers=json.loads(row['performers_json'] or '[]')
            except ValueError:performers=[];add('suspect_actor_links',code,'演员姓名字段不是有效 JSON')
            if not isinstance(performers,list):performers=[];add('suspect_actor_links',code,'演员姓名字段不是列表，需要人工核对')
            for name in performers:
                ids=aliases.get(match_key(str(name)),set())
                if len(ids)==1 and not ids<=links.get(code,set()):add('suspect_actor_links',code,'公开演员名与稳定关联不一致，需核对后补充',suggested_actor_ids=sorted(ids))
            if row['detail_url']:
                try:public_url(row['detail_url'])
                except MetadataError:add('invalid_source',code,'来源链接格式不可用于公开采集')
            if index%100==0:ctx.progress(index,len(works),'扫描本地结构与元数据')
        for tag in tag_rows:
            if len(tag)>100 or tag.strip()!=tag or re.search(r'https?://|[\x00-\x1f\ufffd]',tag) or tag.isdigit():add('abnormal_tags',tag,'标签包含异常格式，需要人工核对')
        counts={}
        for issue in issues:counts[issue['kind']]=counts.get(issue['kind'],0)+1
        identity=uuid4().hex;data={'id':identity,'counts':counts,'issues':issues,'work_count':len(works),'created_at':now(),'links_checked_online':False,
            'message':'本次为本地只读扫描，未将未验证链接当作失效链接。在线链接检查需单独选择并提交。'}
        with self.db.connect() as con:con.execute('INSERT INTO health_reports VALUES(?,?,?)',(identity,dumps(data),now()))
        ctx.progress(len(works),len(works),'体检报告已生成');return {'report_id':identity,'counts':counts}
    def report(self,identity='',kind='',page=1,size=50):
        with self.db.connect() as con:
            row=con.execute('SELECT payload FROM health_reports '+('WHERE id=?' if identity else 'ORDER BY created_at DESC LIMIT 1'),(identity,) if identity else ()).fetchone()
        if not row:return {'counts':{},'items':[],'total':0,'page':page,'page_size':size}
        data=json.loads(row[0]);issues=[i for i in data.pop('issues') if not kind or i['kind']==kind]
        return {**data,'items':issues[(page-1)*size:page*size],'total':len(issues),'page':page,'page_size':size}
    async def check_links(self,ctx,args):
        require_confirmation(args.get('confirmed'));codes=list(dict.fromkeys(args.get('codes',[])))
        if not codes or len(codes)>30:raise StudioError('每次请选择 1～30 部作品验证来源链接')
        results=[]
        for index,code in enumerate(codes):
            await ctx.checkpoint();work=self.catalog.library.work(code);url=work['metadata_source_url'] or work['detail_url']
            status='unknown';message='没有来源链接'
            if url:
                try:
                    raw,headers,final=await self.metadata.download(public_url(url))
                    soup=BeautifulSoup(raw[:100000],'html.parser');title=soup.title.get_text(' ',strip=True) if soup.title else ''
                    if headers.get('cf-mitigated','')=='challenge' or re.search(r'just a moment|captcha|verify you are human|access denied',title,re.I) or soup.select_one('#challenge-form'):raise MetadataError('来源需要验证，不能确认链接状态',403)
                    status='reachable';message='公开页面可连接，内容身份仍需核对'
                except MetadataError as error:status='expired' if error.status in {404,410} else 'unknown';message=str(error)
            results.append({'code':code,'status':status,'message':message});ctx.progress(index+1,len(codes),'正在按访问规则检查来源链接')
        identity=uuid4().hex;issues=[{'kind':'expired_links' if r['status']=='expired' else 'unverified_links','entity':r['code'],'message':r['message']} for r in results if r['status']!='reachable']
        counts={}
        for issue in issues:counts[issue['kind']]=counts.get(issue['kind'],0)+1
        data={'id':identity,'counts':counts,'issues':issues,'link_results':results,'created_at':now(),'links_checked_online':True}
        with self.db.connect() as con:con.execute('INSERT INTO health_reports VALUES(?,?,?)',(identity,dumps(data),now()))
        return {'report_id':identity,'results':results}
