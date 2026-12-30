"""作品录入与经过预览确认的批量删除；视频文件始终独立保留。"""
import json,re,time,unicodedata,hashlib
from uuid import uuid4
from .database import actor_name,now
from .studio_common import StudioError,audit,digest,dumps,require_confirmation


class WorkManagement:
    def __init__(self,db,actors,multi,catalog,backups):
        self.db=db;self.actors=actors;self.multi=multi;self.catalog=catalog;self.backups=backups
        from .work_purge import WorkPurger
        self.purger=WorkPurger(db)

    def add(self,preview_id,actor_id=None,actor_name_value='',create_new=False,confirmed=False):
        require_confirmation(confirmed);p=self.multi.preview(preview_id)
        p=self.multi.prepare_payload(p)
        if not p.get('found') or not p.get('code') or not p.get('records'):raise StudioError('请先查询并核对真实作品资料')
        if bool(actor_id)==bool(actor_name_value.strip()):raise StudioError('请选择一个已有演员，或输入一位新演员姓名')
        with self.db.maintenance_lock:
            if actor_id:
                actor=self.actors.get(actor_id)
                if actor.get('deleted_at'):raise StudioError('所选演员已在回收站，请先恢复',409)
            else:
                name=actor_name(actor_name_value)
                matches=self.actors.identity_matches({'name':name,'aliases':[],'external_id':'','source_url':''},-1)
                if matches and not create_new:raise StudioError('存在同名或别名演员，请选择已有档案；如为不同演员，请明确勾选独立新建',409)
            from .actor_workspace import restore_record
            records=[restore_record(r) for r in p['records']]
            backup=self.backups.snapshot('before-work-add')
            with self.db.connect() as con:
                con.execute('BEGIN IMMEDIATE');created=False
                if not actor_id:
                    internal=name
                    if con.execute('SELECT 1 FROM actors WHERE name=?',(name,)).fetchone():internal+=' · '+uuid4().hex[:8]
                    actor_id=self.db.next_actor_id(con)
                    con.execute('INSERT INTO actors(id,name,name_zh,created_at) VALUES(?,?,?,?)',(actor_id,internal,name,now()))
                    con.execute("INSERT INTO actor_profiles(actor_id,stage_name,status) VALUES(?,?,'manual')",(actor_id,name))
                    self.db._aliases(con,actor_id,aliases=[name]);created=True
                exists=bool(con.execute('SELECT 1 FROM works WHERE code=?',(self.multi.storage_code(con,p['code']),)).fetchone())
                self.multi.save_work(con,p)
                linked=con.execute('INSERT OR IGNORE INTO actor_works VALUES(?,?)',(actor_id,p['code'])).rowcount
                audit(con,'work.add',p['code'],after={'actor_id':actor_id,'actor_created':created,'linked':linked})
            self.catalog.refresh_text([p['code']])
            if p.get('cover_url'):
                cached=self.db.data_dir/'previews'/'multisource'/(hashlib.sha256(p['cover_url'].encode()).hexdigest()+'.img')
                if cached.is_file():
                    try:self.multi.cache_cover(p['code'],cached,p['cover_url'])
                    except (OSError,ValueError):pass
        return {'code':p['code'],'actor_id':actor_id,'actor_created':created,'work_created':not exists,'linked':bool(linked),'safety_backup':backup}

    @staticmethod
    def criteria(values):
        kind=values.get('kind','tags');mode=values.get('mode','include')
        actor_id=values.get('actor_id')
        if actor_id is not None and (type(actor_id) is not int or actor_id<1):raise StudioError('演员范围无效')
        scope={'actor_id':actor_id} if actor_id is not None else {}
        if kind not in {'tags','prefix','codes'} or mode not in {'include','exclude'}:raise StudioError('删除条件无效')
        if kind=='codes':
            codes=list(dict.fromkeys(values.get('codes') or []))
            if not codes or len(codes)>500 or any(not isinstance(c,str) or not c.strip() or len(c)>100 for c in codes):raise StudioError('请选择 1～500 部明确的作品')
            return {'kind':'codes','codes':codes,'mode':'include','tags':[],'prefix':'',**scope}
        if kind=='prefix':
            prefixes=values.get('prefixes') or [values.get('prefix','')]
            if not 1<=len(prefixes)<=100:raise StudioError('请选择 1～100 个番号前缀')
            prefixes=[unicodedata.normalize('NFKC',p).strip().upper().replace('_','-') for p in prefixes]
            if any(not re.fullmatch(r'[A-Z0-9]+(?:-[A-Z0-9]+)*-?',p) or len(p)>40 for p in prefixes):raise StudioError('请选择明确的番号前缀，不能包含通配符')
            return {'kind':'prefix','prefix':prefixes[0],'prefixes':list(dict.fromkeys(prefixes)),'mode':'include','tags':[],**scope}
        tags=list(dict.fromkeys(t.strip() for t in values.get('tags',[]) if t.strip()))
        if not tags or len(tags)>100 or any(len(t)>150 for t in tags):raise StudioError('请选择 1～100 个标签，空条件不能删除全库')
        return {'kind':'tags','mode':mode,'tags':tags,'prefix':'',**scope}

    @staticmethod
    def matching(con,criteria):
        scope='';scope_args=[]
        if criteria.get('actor_id') is not None:
            actor=con.execute('SELECT deleted_at FROM actors WHERE id=?',(criteria['actor_id'],)).fetchone()
            if not actor:raise StudioError('演员不存在',404)
            if actor['deleted_at']:raise StudioError('演员已在回收站，请先恢复再删除作品',409)
            scope='EXISTS(SELECT 1 FROM identity_works aw WHERE aw.code=w.code AND aw.actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?)) AND ';scope_args=[criteria['actor_id']]
        if criteria['kind']=='prefix':
            from .code_aliases import aliases,canonical
            prefixes=criteria.get('prefixes') or [criteria['prefix']]
            prefixes=[aliases().get(p.rstrip('-'),p.rstrip('-'))+('-' if p.endswith('-') else '') for p in prefixes]
            rows=[row for row in con.execute('SELECT w.* FROM works w WHERE '+scope+'1=1 ORDER BY w.code',scope_args) if any(canonical(row['code']).startswith(p) for p in prefixes)]
        elif criteria['kind']=='codes':
            codes=criteria['codes'];rows=con.execute('SELECT w.* FROM works w WHERE '+scope+'w.code COLLATE NOCASE IN('+','.join('?' for _ in codes)+') ORDER BY w.code',scope_args+codes).fetchall()
        else:
            tags=criteria['tags'];marks=','.join('?' for _ in tags)
            predicate=f'''EXISTS(SELECT 1 FROM (SELECT code,name FROM work_terms UNION SELECT code,name FROM work_custom_tags) wt
                LEFT JOIN term_labels tl ON tl.original=wt.name WHERE wt.code=w.code AND
                (wt.name COLLATE NOCASE IN ({marks}) OR tl.zh COLLATE NOCASE IN ({marks}) OR
                wt.name IN(SELECT canonical FROM tag_aliases WHERE alias COLLATE NOCASE IN ({marks}))))'''
            rows=con.execute('SELECT w.* FROM works w WHERE '+scope+('NOT ' if criteria['mode']=='exclude' else '')+predicate+' ORDER BY w.code',scope_args+tags*3).fetchall()
        return [dict(r) for r in rows]

    def delete_options(self,actor_id=None):
        from collections import Counter
        from .code_aliases import prefix
        with self.db.connect() as con:
            if actor_id is not None:
                actor=con.execute('SELECT deleted_at FROM actors WHERE id=?',(actor_id,)).fetchone()
                if not actor:raise StudioError('演员不存在',404)
                if actor['deleted_at']:raise StudioError('演员已在回收站',409)
            rows=con.execute('SELECT w.code FROM works w'+(' JOIN identity_works aw ON aw.code=w.code WHERE aw.actor_id=(SELECT actor_id FROM actor_identity_map WHERE member_id=?)' if actor_id is not None else ''),(actor_id,) if actor_id is not None else ()).fetchall()
        counts=Counter(prefix(r[0]) for r in rows)
        return {'actor_id':actor_id,'total':len(rows),'prefixes':[{'name':name,'count':count} for name,count in sorted(counts.items())]}

    @staticmethod
    def snapshot(con,rows):
        # 同一作品的关联、评分或来源发生变化时必须重新预览。
        data=[]
        for row in rows:
            code=row['code'];entry={'work':row}
            for table,column in (('actor_works','code'),('work_video_links','code'),('work_preferences','code'),('work_terms','code'),('work_custom_tags','code'),('work_sources','code')):
                entry[table]=sorted(repr(tuple(r)) for r in con.execute('SELECT * FROM '+table+' WHERE '+column+'=?',(code,)))
            data.append(entry)
        return digest(data)

    def preview_delete(self,values):
        criteria=self.criteria(values)
        with self.db.connect() as con:
            rows=self.matching(con,criteria);identity=uuid4().hex
            payload={'criteria':criteria,'count':len(rows),'hash':self.snapshot(con,rows)}
            con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'work_delete','all',dumps(payload),time.time(),time.time()+600))
            codes={row['code'] for row in rows}
            actors=len({r[0] for r in con.execute('SELECT actor_id,code FROM identity_works') if r[1] in codes})
            shared=sum(1 for row in rows if criteria.get('actor_id') is not None and con.execute('SELECT COUNT(*) FROM identity_works WHERE code=?',(row['code'],)).fetchone()[0]>1)
            actor=con.execute('SELECT custom_name,name_zh,name FROM actors WHERE id=?',(criteria['actor_id'],)).fetchone() if criteria.get('actor_id') is not None else None
        scope=('仅从「'+(actor['custom_name'] or actor['name_zh'] or actor['name'])+'」的已添加作品中匹配；共享作品同时删除其他演员关联' if actor else '全部演员的作品资料及关联')+'；保留演员档案和所有视频文件'
        return {'id':identity,**payload,'sample':[{'code':r['code'],'title':r['title']} for r in rows[:50]],'sample_truncated':len(rows)>50,'scope':scope,'actor_count':actors,'shared_count':shared}

    def delete_targets(self,identity):
        with self.db.connect() as con:
            saved=con.execute("SELECT * FROM review_previews WHERE id=? AND kind='work_delete'",(identity,)).fetchone()
            if not saved or saved['expires_at']<time.time() or saved['applied_at']:raise StudioError('删除预览已过期或已经执行，请重新预览',409)
            payload=json.loads(saved['payload']);rows=self.matching(con,payload['criteria'])
            if self.snapshot(con,rows)!=payload['hash']:raise StudioError('作品或关联已变化，请重新预览后再确认',409)
            return [r['code'] for r in rows]

    def apply_delete(self,identity,confirmed=False):
        require_confirmation(confirmed)
        with self.db.maintenance_lock:
            with self.db.connect() as con:
                saved=con.execute("SELECT * FROM review_previews WHERE id=? AND kind='work_delete'",(identity,)).fetchone()
                if not saved or saved['expires_at']<time.time() or saved['applied_at']:raise StudioError('删除预览已过期或已经执行，请重新预览',409)
                payload=json.loads(saved['payload']);rows=self.matching(con,payload['criteria'])
                if self.snapshot(con,rows)!=payload['hash']:raise StudioError('作品或关联已变化，请重新预览后再确认',409)
                if not rows:raise StudioError('没有符合条件的作品，未执行删除')
            with self.db.connect() as con:
                con.execute('PRAGMA secure_delete=ON')
                con.execute('BEGIN IMMEDIATE')
                # Snapshot 与删除共用维护锁；SQLite 事务阻止其它连接的并发写入。
                current=self.matching(con,payload['criteria'])
                if self.snapshot(con,current)!=payload['hash']:raise StudioError('删除范围已变化，请重新预览',409)
                self.purger.capture(con,{r['code'] for r in current})
                self.purger.queue_local(con,{r['code'] for r in current})
                for row in current:
                    code=row['code']
                    videos=[r[0] for r in con.execute('SELECT video_id FROM work_video_links WHERE code=?',(code,))]
                    for table,column in (('recommendation_feedback','code'),('source_observations','code'),('source_work_previews','code'),('actor_online_works','code'),('metadata_results','target_code'),('work_search','code')):
                        con.execute('DELETE FROM '+table+' WHERE '+column+'=?',(code,))
                    con.execute('DELETE FROM works WHERE code=?',(code,))
                    for video in videos:
                        if not con.execute('SELECT 1 FROM work_video_links WHERE video_id=?',(video,)).fetchone():
                            record=con.execute('SELECT local_path FROM video_files WHERE id=?',(video,)).fetchone()
                            if record and record[0]:self.purger.video_paths.add(record[0])
                            con.execute('DELETE FROM video_files WHERE id=?',(video,))
                con.execute('UPDATE review_previews SET applied_at=? WHERE id=?',(now(),identity))
                audit(con,'work.bulk_delete',identity,after={'criteria':payload['criteria'],'codes':[r['code'] for r in rows],'count':len(rows)})
            self.purger.remember([r['code'] for r in rows]);self.multi.client=None
        return {'deleted':len(rows),'video_files_preserved':True}
