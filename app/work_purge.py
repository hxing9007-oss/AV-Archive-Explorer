"""Remove deleted-work data and exclusive application assets, including backup copies.

Private source databases and original user video files are never purged.
"""
import hashlib,json,re,sqlite3,time,zipfile,shutil
from contextlib import closing
from pathlib import Path
from uuid import uuid4
from .studio_common import StudioError

def fingerprint(value):
    text=re.sub(r'[-_\s]','',str(value or '').upper())
    match=re.fullmatch(r'([A-Z][A-Z0-9]*?|\d+[A-Z]+)(\d+)',text)
    if match:text=match[1]+':'+str(int(match[2]))
    return hashlib.sha256(text.encode()).hexdigest()

def columns(con,table):return {r[1] for r in con.execute('PRAGMA table_info("'+table.replace('"','""')+'")')}

# Use at most one bounded in-memory backup at a time; larger ones use disk.
MEMORY_BACKUP_LIMIT = 64 * 1024 * 1024

def resource_rows(con,table,fields,codes=None):
    statement='SELECT '+','.join('"'+field+'"' for field in sorted(fields))+' FROM "'+table+'"'
    if codes is None:
        yield from con.execute(statement)
        return
    codes=list(codes)
    for start in range(0,len(codes),500):
        batch=codes[start:start+500]
        yield from con.execute(statement+' WHERE code IN ('+','.join('?' for _ in batch)+')',batch)

def resource_urls(con,codes=None):
    """Collect declared resources before deleting the records that prove ownership."""
    tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")};urls=set()
    fields={'cover_url','large_cover_url','requested_url','downloaded_url','url','detail_url','source_url','referer','sample_video_url','avatar_url'}
    def collect(value):
        if isinstance(value,str):
            if value.startswith(('http://','https://')):urls.add(value)
            elif value.startswith(('[','{')):
                try:collect(json.loads(value))
                except ValueError:pass
        elif isinstance(value,list):
            for item in value:collect(item)
        elif isinstance(value,dict):
            for item in value.values():collect(item)
    for table in ('works','work_sources','work_images','work_samples','source_observations','actor_profiles'):
        if table not in tables:continue
        cols=columns(con,table)
        if codes is not None and 'code' not in cols:continue
        selected=fields&cols|({'sample_images'}&cols)
        if not selected:continue
        for row in resource_rows(con,table,selected,codes):
            for field in selected:collect(row[field])
    return urls

def work_texts(con,codes=None):
    fields=columns(con,'works')&{'title','title_ja','title_zh','description','summary_original','summary_ja','summary_zh'}
    return {row[field] for row in resource_rows(con,'works',fields,codes) for field in fields if row[field]} if fields else set()

def assets(con,hashes=None,*,codes=None):
    tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")};keys=set()
    for table in ('works','work_sources','work_images'):
        if table not in tables:continue
        cols=columns(con,table)
        if codes is not None and 'code' not in cols:continue
        selected=cols&{'code','cache_key','cover_url','large_cover_url','requested_url','downloaded_url'}
        if not selected:continue
        for row in resource_rows(con,table,selected,codes):
            item=dict(row)
            if hashes is not None and fingerprint(item.get('code','')) not in hashes:continue
            if item.get('cache_key'):keys.add(item['cache_key']+'.img')
            for field in ('cover_url','large_cover_url','requested_url','downloaded_url'):
                url=item.get(field)
                if not url:continue
                keys.add(hashlib.sha256(url.encode()).hexdigest()+'.img')
                for kind in ('cover','large'):keys.add(hashlib.sha256(('original:'+kind+':'+url).encode()).hexdigest()+'.img')
    if hashes is None and codes is None and 'actor_profiles' in tables and 'avatar_key' in columns(con,'actor_profiles'):
        keys.update(r[0]+'.img' for r in con.execute("SELECT avatar_key FROM actor_profiles WHERE avatar_key<>''"))
    return keys

class WorkPurger:
    def __init__(self,db):self.db=db;self.root=db.data_dir.resolve();self.project=self.root.parent.parent.resolve();self.video_paths=set()

    def capture(self,con,codes):
        for key,values in (('work-purge-urls-v1',resource_urls(con,codes)),('work-purge-assets-v1',assets(con,codes=codes)),('work-purge-texts-v1',work_texts(con,codes))):
            old=con.execute('SELECT value FROM studio_settings WHERE key=?',(key,)).fetchone()
            if old:values.update(json.loads(old[0]))
            con.execute('INSERT INTO studio_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps(sorted(values))))

    def queue_local(self,con,codes):
        row=con.execute("SELECT value FROM studio_settings WHERE key='work-purge-local-codes-v1'").fetchone()
        pending=set(json.loads(row[0])) if row else set()
        pending.update(codes)
        con.execute("INSERT INTO studio_settings VALUES('work-purge-local-codes-v1',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(sorted(pending)),))
        con.execute("DELETE FROM studio_settings WHERE key='work-purge-local-paused'")

    def local_pending(self,include_paused=False):
        with self.db.connect() as con:
            row=con.execute("SELECT value FROM studio_settings WHERE key='work-purge-local-codes-v1' AND (? OR NOT EXISTS (SELECT 1 FROM studio_settings WHERE key='work-purge-local-paused'))",(include_paused,)).fetchone()
        return json.loads(row[0]) if row else []

    def clean_network(self,hashes,report,*,targeted=False,checkpoint=None):
        from .request_manager import configure,safe_url
        network=self.root/'network'
        if not (network/'requests.sqlite3').is_file():return
        manager=configure(network)
        with self.db.connect() as con:
            row=con.execute("SELECT value FROM studio_settings WHERE key='work-purge-urls-v1'").fetchone()
            urls={safe_url(u) for u in json.loads(row[0])} if row else set()
            live={safe_url(u) for u in resource_urls(con)}
        urls-=live
        inspected_bodies={}
        removed_bodies=set()
        with manager.cache_lock:
            with manager.connect() as con:
                con.execute('PRAGMA secure_delete=ON')
                for index,row in enumerate(con.execute('SELECT key,url,final_url,body_hash,validation FROM responses').fetchall()):
                    if checkpoint and index%32==0:checkpoint()
                    removed=row['url'] in urls or row['final_url'] in urls or ((self.contains(row['url'],hashes) or self.contains(row['final_url'],hashes)) and row['url'] not in live and row['final_url'] not in live)
                    if not targeted and not removed and row['validation'] in {'public_document','json'} and re.fullmatch('[a-f0-9]{64}',row['body_hash']):
                        digest=row['body_hash']
                        if digest not in inspected_bodies:
                            path=manager.bodies/(digest+'.bin')
                            inspected_bodies[digest]=path.is_file() and not path.is_symlink() and path.stat().st_size<=15_000_000 and self.contains(path.read_text('utf-8',errors='ignore'),hashes)
                        removed=inspected_bodies[digest]
                    if removed:
                        removed_bodies.add(row['body_hash'])
                        con.execute('DELETE FROM responses WHERE key=?',(row['key'],));con.execute('DELETE FROM negative_cache WHERE key=?',(row['key'],));report['database_rows']+=1
                keep={r[0] for r in con.execute("SELECT DISTINCT body_hash FROM responses WHERE body_hash<>''")}
            # Reclaim unreferenced cache bodies too: they have no surviving resource owner.
            paths=(manager.bodies/(digest+'.bin') for digest in removed_bodies if re.fullmatch('[a-f0-9]{64}',digest)) if targeted else manager.bodies.glob('*.bin')
            for path in paths:
                if path.is_symlink() or not re.fullmatch('[a-f0-9]{64}',path.stem) or path.stem in keep:continue
                try:
                    if path.is_file():path.unlink();report['cache_files']+=1
                except OSError:report['errors'].append('网络图片缓存仍在使用，下次继续清理')
            try:
                if not targeted:
                    with manager.connect() as con:con.execute('VACUUM');con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            except sqlite3.Error:report['errors'].append('网络缓存空间整理未完成，可重试')

    @staticmethod
    def contains(text,hashes):
        if fingerprint(text) in hashes:return True
        return any(fingerprint(m[0]) in hashes for m in re.finditer(r'(?<![A-Za-z0-9])(?:FC2[-_ ]?(?:PPV[-_ ]?)?\d{5,10}|[A-Za-z]{2,15}[-_ ]?\d{2,10}|\d+[A-Za-z]{2,15}[-_ ]?\d{2,10}|\d{6}[-_]\d{2,4})',str(text),re.I))

    @classmethod
    def scrub(cls,value,hashes):
        if isinstance(value,dict):
            if any(fingerprint(value.get(k,'')) in hashes for k in ('code','dvd_id','catalog_code','target_code')):return None
            return {k:clean for k,v in value.items() if (clean:=cls.scrub(v,hashes)) is not None}
        if isinstance(value,list):return [clean for v in value if (clean:=cls.scrub(v,hashes)) is not None]
        if isinstance(value,str) and cls.contains(value,hashes):return None
        return value

    def remember(self,codes):
        from .code_aliases import canonical,variants
        with self.db.connect() as con:
            row=con.execute("SELECT value FROM studio_settings WHERE key='work-purge-hashes-v1'").fetchone();hashes=set(json.loads(row[0])) if row else set()
            for code in codes:
                hashes.update(fingerprint(c) for c in (variants(code) if canonical(code)==code.upper() else [code]))
            con.execute("INSERT INTO studio_settings VALUES('work-purge-hashes-v1',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(sorted(hashes)),))
            con.execute("INSERT INTO studio_settings VALUES('work-purge-pending','true') ON CONFLICT(key) DO UPDATE SET value='true'")
        return hashes

    def historical(self):
        with self.db.connect() as con:
            codes=set()
            for row in con.execute("SELECT after_json FROM audit_log WHERE action='work.bulk_delete'"):
                try:codes.update(json.loads(row[0]).get('codes',[]))
                except (ValueError,TypeError):pass
            existing={fingerprint(r[0]) for r in con.execute('SELECT code FROM works')}
        return [code for code in codes if fingerprint(code) not in existing]

    def clean_database(self,con,hashes,checkpoint=None):
        con.row_factory=sqlite3.Row;con.execute('PRAGMA foreign_keys=ON');con.execute('PRAGMA secure_delete=ON')
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        primary=Path(con.execute('PRAGMA database_list').fetchone()[2]).resolve()==self.db.path.resolve()
        candidates=assets(con,hashes);changes=0
        texts=work_texts(con,{r[0] for r in con.execute('SELECT code FROM works') if fingerprint(r[0]) in hashes})
        if primary:
            carried=con.execute("SELECT value FROM studio_settings WHERE key='work-purge-texts-v1'").fetchone()
            if carried:texts.update(json.loads(carried[0]))
        video_ids={r[0] for r in con.execute('SELECT video_id,code FROM work_video_links') if fingerprint(r[1]) in hashes} if 'work_video_links' in tables else set()
        with con:
            for table in sorted(tables-{'works','video_files','sqlite_sequence'}):
                if checkpoint:checkpoint()
                cols=columns(con,table)
                for field in ('code','target_code'):
                    if field not in cols:continue
                    values={r[0] for r in con.execute('SELECT DISTINCT "'+field+'" FROM "'+table+'"') if fingerprint(r[0]) in hashes}
                    for code in values:changes+=con.execute('DELETE FROM "'+table+'" WHERE "'+field+'"=?',(code,)).rowcount
            if 'video_files' in tables:
                for row in con.execute('SELECT * FROM video_files').fetchall():
                    if row['id'] not in video_ids and fingerprint(row['code']) not in hashes and not self.contains(row['name'],hashes):continue
                    if 'work_video_links' in tables and con.execute('SELECT 1 FROM work_video_links WHERE video_id=?',(row['id'],)).fetchone():continue
                    if 'local_path' in row.keys() and row['local_path']:self.video_paths.add(row['local_path'])
                    changes+=con.execute('DELETE FROM video_files WHERE id=?',(row['id'],)).rowcount
            if 'works' in tables:
                for row in con.execute('SELECT code FROM works').fetchall():
                    if fingerprint(row[0]) in hashes:changes+=con.execute('DELETE FROM works WHERE code=?',(row[0],)).rowcount
            for table in ('review_previews','source_work_previews','managed_tasks','actor_catalog_pages','actor_notifications','actor_release_checks','metadata_results','lookup_cache','jobs','chat_messages','health_reports','audit_log','studio_settings'):
                if table not in tables:continue
                cols=columns(con,table);fields=[f for f in ('payload','args','before_json','after_json','data','result','value_json','value') if f in cols]
                if not fields:continue
                try:rows=con.execute('SELECT rowid AS purge_rowid,* FROM "'+table+'"').fetchall()
                except sqlite3.OperationalError:continue
                for index,row in enumerate(rows):
                    if checkpoint and index%32==0:checkpoint()
                    if table=='studio_settings' and row['key'].startswith('work-purge-'):
                        if not primary and row['key'] in {'work-purge-assets-v1','work-purge-video-assets-v1','work-purge-urls-v1','work-purge-texts-v1'} and row['value']!='[]':con.execute('UPDATE studio_settings SET value=\'[]\' WHERE key=?',(row['key'],));changes+=1
                        continue
                    updates={};remove=False
                    if 'entity' in cols and fingerprint(row['entity']) in hashes:remove=True
                    for field in fields:
                        original=row[field]
                        try:value=json.loads(original)
                        except (ValueError,TypeError):continue
                        clean=self.scrub(value,hashes)
                        if clean==value:continue
                        if clean is None:remove=True;break
                        updates[field]=json.dumps(clean,ensure_ascii=False,separators=(',',':'))
                    if remove:changes+=con.execute('DELETE FROM "'+table+'" WHERE rowid=?',(row['purge_rowid'],)).rowcount
                    elif updates:
                        if 'expires_at' in cols:updates['expires_at']=0
                        con.execute('UPDATE "'+table+'" SET '+','.join('"'+f+'"=?' for f in updates)+' WHERE rowid=?',[*updates.values(),row['purge_rowid']]);changes+=1
            if 'translation_cache' in tables and texts:
                protected_texts=work_texts(con)
                for text in texts-protected_texts:changes+=con.execute('DELETE FROM translation_cache WHERE original=? OR translated=?',(text,text)).rowcount
            if 'managed_tags' in tables and 'work_terms' in tables:
                used={r[0] for r in con.execute('SELECT DISTINCT name FROM work_terms')}
                if 'source_terms' in tables:used.update(r[0] for r in con.execute('SELECT DISTINCT name FROM source_terms'))
                if 'work_custom_tags' in tables:used.update(r[0] for r in con.execute('SELECT DISTINCT name FROM work_custom_tags'))
                if 'tag_aliases' in tables:used.update(r[0] for r in con.execute('SELECT canonical FROM tag_aliases'))
                for row in con.execute('SELECT name FROM managed_tags WHERE custom=0').fetchall():
                    if row[0] not in used:changes+=con.execute('DELETE FROM managed_tags WHERE name=?',(row[0],)).rowcount
                if 'term_labels' in tables:
                    for row in con.execute('SELECT original FROM term_labels').fetchall():
                        if row[0] not in used and not con.execute('SELECT 1 FROM managed_tags WHERE name=?',(row[0],)).fetchone():changes+=con.execute('DELETE FROM term_labels WHERE original=?',(row[0],)).rowcount
            if 'source_health' in tables:
                for row in con.execute('SELECT source,last_error FROM source_health').fetchall():
                    if self.contains(row['last_error'] or '',hashes):changes+=con.execute("UPDATE source_health SET last_error='' WHERE source=?",(row['source'],)).rowcount
        return changes,candidates,assets(con)

    def clean_sqlite_file(self,path,hashes,in_place=False):
        if not in_place:
            temporary=path.with_name(path.name+'.purgepart')
            try:
                result=None
                with closing(sqlite3.connect(path,timeout=1)) as source:
                    if source.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:raise StudioError('备份仍在使用，稍后重试')
                    if path.stat().st_size <= MEMORY_BACKUP_LIMIT:
                        with closing(sqlite3.connect(':memory:')) as memory:
                            source.backup(memory)
                            result=self.clean_backup_connection(memory,hashes,path.name)
                            if result[0]:
                                with closing(sqlite3.connect(temporary)) as dest:memory.backup(dest)
                    else:
                        with closing(sqlite3.connect(temporary)) as dest:source.backup(dest)
                if result is None:result=self.clean_sqlite_file(temporary,hashes,True)
                if result[0]:
                    temporary.replace(path)
                    for suffix in ('-wal','-shm'):Path(str(path)+suffix).unlink(missing_ok=True)
                return result
            finally:temporary.unlink(missing_ok=True)
        with closing(sqlite3.connect(path)) as con:
            return self.clean_backup_connection(con,hashes,path.name)

    def clean_backup_connection(self,con,hashes,label):
        con.row_factory=sqlite3.Row
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='works'").fetchone():return 0,set(),set()
        result=self.clean_database(con,hashes)
        if result[0]:con.execute('VACUUM')
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise StudioError('备份清理校验失败：'+label)
        return result

    def clean_zip_database(self,archive,item,target,hashes):
        with archive.open(item) as src:
            header=src.read(20)
            if header[:16]!=b'SQLite format 3\x00':return 0,set(),set()
            if item.file_size <= MEMORY_BACKUP_LIMIT and header[18:20]==b'\x01\x01' and hasattr(sqlite3.Connection,'deserialize'):
                with closing(sqlite3.connect(':memory:')) as memory:
                    memory.deserialize(header+src.read())
                    result=self.clean_backup_connection(memory,hashes,item.filename)
                    if result[0]:
                        with closing(sqlite3.connect(target)) as dest:memory.backup(dest)
                    return result
            with target.open('wb') as dst:
                dst.write(header)
                shutil.copyfileobj(src,dst)
        return self.clean_sqlite_file(target,hashes,True)

    def clean_zip(self,path,hashes,protected,known_candidates=()):
        scratch=self.root/('.purge-'+uuid4().hex);scratch.mkdir();target=path.with_name(path.name+'.purgepart')
        candidates=set(known_candidates);keep=set(protected);replacements={};manifest=None;changes=0
        try:
            with zipfile.ZipFile(path) as source:
                for item in source.infolist():
                    if not item.filename.lower().endswith(('.sqlite3','.sqlite','.db')) or 'private_sources/' in item.filename or 'r18' in Path(item.filename).name.lower():continue
                    if item.file_size>500_000_000:raise StudioError('备份数据库过大，未自动改写：'+path.name)
                    extracted=scratch/(uuid4().hex+'.sqlite3')
                    count,found,live=self.clean_zip_database(source,item,extracted,hashes)
                    candidates.update(found);keep.update(live);changes+=count
                    if count:replacements[item.filename]=extracted
                discarded={item.filename for item in source.infolist() if {'images','previews'}.intersection(Path(item.filename).parts) and (Path(item.filename).name in candidates-keep or 'samples' in Path(item.filename).parts and any(self.contains(part,hashes) for part in Path(item.filename).parts))}
                if not replacements and not discarded:return 0,candidates,keep
                changes+=len(discarded)
                if 'manifest.json' in source.namelist():
                    manifest=json.loads(source.read('manifest.json'))
                    if 'library.sqlite3' in replacements:
                        database=replacements['library.sqlite3'];manifest['database_sha256']=hashlib.sha256(database.read_bytes()).hexdigest()
                        with closing(sqlite3.connect(database)) as con:
                            tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                            manifest['counts']={k:con.execute('SELECT COUNT(*) FROM "'+k+'"').fetchone()[0] for k in manifest.get('counts',{}) if k in tables}
                with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as dest:
                    for item in source.infolist():
                        if item.filename=='manifest.json' and manifest is not None:dest.writestr(item,json.dumps(manifest,ensure_ascii=False));continue
                        if item.filename in replacements:dest.write(replacements[item.filename],item.filename);continue
                        if item.filename in discarded:continue
                        with source.open(item) as src,dest.open(item,'w') as dst:shutil.copyfileobj(src,dst)
            with zipfile.ZipFile(target) as check:
                if check.testzip():raise StudioError('备份压缩包清理校验失败')
            target.replace(path);return changes,candidates,keep
        finally:
            target.unlink(missing_ok=True)
            assert scratch.resolve().is_relative_to(self.root);shutil.rmtree(scratch)

    def run(self,codes=(),progress=None,include_backups=True,checkpoint=None,known_hashes=()):
        if not include_backups:
            codes=set(codes)|set(self.local_pending(include_paused=True))
            hashes={fingerprint(code) for code in codes}|set(known_hashes)
            if not hashes:return {'database_rows':0,'backup_files':0,'cache_files':0,'errors':[],'original_videos_preserved':True}
            if progress:progress(0,3,'正在清理作品资料与简介缓存…')
        else:hashes=self.remember(codes)
        with self.db.connect() as con:
            current={fingerprint(r[0]) for r in con.execute('SELECT code FROM works')};hashes-=current
            changes,candidates,protected=self.clean_database(con,hashes,checkpoint)
            carry=con.execute("SELECT value FROM studio_settings WHERE key='work-purge-assets-v1'").fetchone()
            if carry:candidates.update(json.loads(carry[0]))
            video_carry=con.execute("SELECT value FROM studio_settings WHERE key='work-purge-video-assets-v1'").fetchone()
            if video_carry:self.video_paths.update(str(self.root/p) for p in json.loads(video_carry[0]))
        report={'database_rows':changes,'backup_files':0,'cache_files':0,'errors':[],'original_videos_preserved':True}
        if progress and not include_backups:progress(1,3,'正在清理作品的网络与图片缓存…')
        try:self.clean_network(hashes,report,targeted=not include_backups,checkpoint=checkpoint)
        except (OSError,sqlite3.Error):report['errors'].append('网络缓存清理未完成，可重试')
        paths=[]
        if include_backups:
            for folder in (self.root/'backups',self.project/'data/migration-backups',self.project/'data/archives'):
                if folder.is_dir():paths.extend(p for p in folder.rglob('*') if p.suffix.lower() in {'.sqlite3','.sqlite','.db','.zip'} and p.is_file() and not p.is_symlink())
            paths.extend(self.root.glob('*backup*.sqlite3'))
        for i,path in enumerate(dict.fromkeys(paths)):
            if not path.resolve().is_relative_to(self.project) or 'private_sources' in path.parts:continue
            if progress:progress(i,len(paths),'正在清理历史备份中的已删作品资料…')
            try:
                count,found,live=self.clean_zip(path,hashes,protected,candidates) if path.suffix=='.zip' else self.clean_sqlite_file(path,hashes)
                candidates.update(found);protected.update(live);report['backup_files']+=bool(count)
            except Exception as error:report['errors'].append(path.name+'：'+str(error))
        candidates={name for name in candidates if re.fullmatch(r'[a-f0-9]{64}\.img',name)}
        managed_video_paths={str(Path(p).resolve()) for p in self.video_paths if any(Path(p).resolve().is_relative_to(folder.resolve()) for folder in (self.root/'cache',self.root/'video_cache'))}
        with self.db.connect() as con:
            protected_videos={Path(r[0]).resolve() for r in con.execute("SELECT local_path FROM video_files WHERE local_path<>''")}
            con.execute("INSERT INTO studio_settings VALUES('work-purge-assets-v1',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(sorted(candidates-protected)),))
            con.execute("INSERT INTO studio_settings VALUES('work-purge-video-assets-v1',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps([str(Path(p).relative_to(self.root)) for p in managed_video_paths]),))
        image_dirs=(self.root/'images',self.root/'previews')
        if not include_backups:image_dirs+=(self.root/'previews/multisource',)
        for directory in image_dirs:
            if not directory.is_dir() or not directory.resolve().is_relative_to(self.root):continue
            paths=directory.rglob('*.img') if include_backups else (directory/name for name in candidates-protected)
            for path in paths:
                if checkpoint:checkpoint()
                if path.is_symlink() or path.name not in candidates-protected:continue
                if not path.is_file():continue
                try:path.unlink();report['cache_files']+=1
                except OSError as error:report['errors'].append('缓存清理失败：'+path.name)
        if progress and not include_backups:progress(2,3,'正在移除该作品的剧照及独占文件…')
        from .openlist_prefetch import CACHE_NAME
        startup=self.root/'openlist-startup'
        if startup.is_dir() and startup.resolve()==startup.absolute():
            folders=startup.iterdir() if include_backups or known_hashes else (startup/code for code in codes)
            for folder in folders:
                if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}',folder.name) or fingerprint(folder.name) not in hashes:
                    continue
                if not folder.is_dir() or folder.resolve()!=folder.absolute():continue
                for path in folder.iterdir():
                    if checkpoint:checkpoint()
                    if not CACHE_NAME.fullmatch(path.name) or not path.is_file() or path.is_symlink():continue
                    try:path.unlink();report['cache_files']+=1
                    except OSError:report['errors'].append('视频头缓存仍在使用，下次继续清理')
                try:folder.rmdir()
                except OSError:pass
        directories=(self.root/'samples',self.root/'images/samples',self.root/'cache',self.root/'video_cache',self.project/'data/samples')
        if not include_backups:
            if known_hashes:
                codes.update(path.name for base in directories if base.is_dir() and base.resolve().is_relative_to(self.project)
                             for path in base.iterdir() if path.is_dir() and fingerprint(path.name) in hashes)
            directories=tuple(base/code for base in directories for code in codes if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}',code) and (base/code).resolve().parent==base.resolve() and fingerprint(code) in hashes)
        for directory in directories:
            if not directory.is_dir():continue
            for path in sorted(directory.rglob('*'),key=lambda p:len(p.parts),reverse=True):
                if checkpoint:checkpoint()
                if path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()):continue
                if path.resolve() in protected_videos:continue
                if path.is_file() and (not include_backups or self.contains(path.name,hashes) or any(self.contains(p,hashes) for p in path.relative_to(directory).parts)):
                    try:path.unlink();report['cache_files']+=1
                    except OSError:report['errors'].append('剧照或作品缓存仍在使用，下次继续清理')
                elif path.is_dir() and not any(path.iterdir()):
                    try:path.rmdir()
                    except OSError:pass
            if not include_backups:
                try:directory.rmdir()
                except OSError:pass
        remaining_videos=[]
        for value in managed_video_paths:
            if checkpoint:checkpoint()
            path=Path(value).resolve()
            with self.db.connect() as con:still_used=con.execute('SELECT 1 FROM video_files WHERE local_path=?',(value,)).fetchone()
            if not still_used and path.is_file() and not path.is_symlink() and any(path.is_relative_to(p.resolve()) for p in (self.root/'cache',self.root/'video_cache')):
                try:path.unlink();report['cache_files']+=1
                except OSError:report['errors'].append('应用视频缓存尚在使用，下次继续清理');remaining_videos.append(str(path.relative_to(self.root)))
        self.video_paths.clear()
        remaining_names={p.name for directory in image_dirs if directory.is_dir() for p in directory.rglob('*.img') if p.is_file()} if include_backups else {name for name in candidates-protected if any((directory/name).is_file() for directory in image_dirs)}
        with self.db.connect() as con:
            con.execute("UPDATE studio_settings SET value=? WHERE key='work-purge-assets-v1'",(json.dumps(sorted((candidates-protected)&remaining_names)),))
            con.execute("UPDATE studio_settings SET value=? WHERE key='work-purge-video-assets-v1'",(json.dumps(remaining_videos),))
            if not include_backups and not report['errors']:
                con.execute("DELETE FROM studio_settings WHERE key IN ('work-purge-local-codes-v1','work-purge-local-paused','work-purge-urls-v1','work-purge-texts-v1')")
                con.execute("UPDATE studio_settings SET value='false' WHERE key='work-purge-pending'")
        if not include_backups:
            if progress:progress(3,3,'部分本地文件暂未清理' if report['errors'] else '当前资料库与作品独占文件清理完成')
            return report
        logs=self.root/'logs'
        if logs.is_dir():
            for path in logs.glob('*.log*'):
                if not path.is_file() or path.is_symlink():continue
                lines=path.read_text('utf-8',errors='replace').splitlines(keepends=True);filtered=[line for line in lines if not self.contains(line,hashes)]
                if filtered!=lines:path.write_text(''.join(filtered),'utf-8')
        (self.root/'.purge-browser-cache').touch()
        try:
            with self.db.connect() as con:con.execute('VACUUM')
        except sqlite3.Error:report['errors'].append('数据库空闲页整理未完成，下次可重试')
        with self.db.connect() as con:
            con.execute("INSERT INTO studio_settings VALUES('work-purge-pending',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",('true' if report['errors'] else 'false',))
            if not report['errors']:con.execute("DELETE FROM studio_settings WHERE key IN ('work-purge-urls-v1','work-purge-texts-v1')")
        return report

    async def task(self,ctx,args):
        import asyncio
        from .task_hub import TaskCancelled
        def checkpoint():
            while not ctx.gate.is_set():
                if ctx.cancelled:raise TaskCancelled()
                time.sleep(.1)
            if ctx.cancelled:raise TaskCancelled()
        def progress(done,total,message):
            checkpoint()
            ctx.progress(done,total,message)
        try:
            result=await asyncio.to_thread(self.run,progress=progress,include_backups=False,checkpoint=checkpoint)
        except TaskCancelled:
            with self.db.connect() as con:
                con.execute("INSERT OR IGNORE INTO studio_settings VALUES('work-purge-local-paused','true')")
            raise
        result['state']='partial' if result['errors'] else 'completed'
        result['message']=f"已清理 {result['cache_files']} 个作品专属缓存文件。"+('部分文件仍被占用，可重试清理。' if result['errors'] else '当前资料库清理完成。')
        return result

def clear_browser_cache(root,browser_dir=None):
    root=Path(root).resolve();marker=root/'.purge-browser-cache'
    browser_dir=Path(browser_dir or root/'webview').resolve()
    if not marker.exists():return
    failures=False
    for path in list(browser_dir.rglob('*')):
        if path.name not in {'Cache','Code Cache','GPUCache','Media Cache','CacheStorage'} or not path.is_dir() or path.is_symlink():continue
        if not path.resolve().is_relative_to(browser_dir):continue
        try:shutil.rmtree(path)
        except OSError:failures=True
    if not failures:marker.unlink(missing_ok=True)
