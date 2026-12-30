"""作品详情与本地视频管理；旧云盘表只保留数据，不再连接外部存储。"""
from __future__ import annotations

import hashlib
import io
import json
import math
import mimetypes
from pathlib import Path
import sqlite3
import time
from urllib.parse import quote

from PIL import Image

from .database import now
from .language import local_genre
from .video import VIDEO_EXTENSIONS,codes_in_name


def init_library_schema(con):
    columns={row['name'] for row in con.execute('PRAGMA table_info(works)')}
    additions={'description':"TEXT NOT NULL DEFAULT ''",'publisher':"TEXT NOT NULL DEFAULT ''",
        'director':"TEXT NOT NULL DEFAULT ''",'performers_json':"TEXT NOT NULL DEFAULT '[]'",
        'catalog_code':"TEXT NOT NULL DEFAULT ''",'favorite':'INTEGER NOT NULL DEFAULT 0',
        'metadata_source_name':"TEXT NOT NULL DEFAULT ''",'metadata_source_url':"TEXT NOT NULL DEFAULT ''",
        'metadata_updated_at':"TEXT NOT NULL DEFAULT ''",'metadata_status':"TEXT NOT NULL DEFAULT 'missing'",
        'metadata_overrides':"TEXT NOT NULL DEFAULT '{}'"}
    for key,definition in additions.items():
        if key not in columns:con.execute(f'ALTER TABLE works ADD COLUMN {key} {definition}')
    columns={row['name'] for row in con.execute('PRAGMA table_info(video_files)')}
    for key,definition in {'local_path':"TEXT NOT NULL DEFAULT ''",'width':'INTEGER','height':'INTEGER','duration_seconds':'REAL','source_id':'INTEGER'}.items():
        if key not in columns:con.execute(f'ALTER TABLE video_files ADD COLUMN {key} {definition}')
    con.executescript('''CREATE TABLE IF NOT EXISTS video_playback (
        video_id INTEGER PRIMARY KEY REFERENCES video_files(id) ON DELETE CASCADE,
        position REAL NOT NULL DEFAULT 0,duration REAL,completed INTEGER NOT NULL DEFAULT 0,
        favorite INTEGER NOT NULL DEFAULT 0,last_played_at TEXT,last_error TEXT NOT NULL DEFAULT '',
        progress_sequence INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS metadata_sources (
            id INTEGER PRIMARY KEY,name TEXT NOT NULL,base_url TEXT NOT NULL,kind TEXT NOT NULL,
            search_template TEXT NOT NULL DEFAULT '',items_path TEXT NOT NULL DEFAULT '',
            field_map TEXT NOT NULL DEFAULT '{}',enabled INTEGER NOT NULL DEFAULT 1,
            permitted INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS metadata_results (
            id TEXT PRIMARY KEY,target_code TEXT NOT NULL,cache_key TEXT NOT NULL,
            payload TEXT NOT NULL,state TEXT NOT NULL,created_at REAL NOT NULL,expires_at REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_metadata_results_cache ON metadata_results(cache_key,expires_at);
        CREATE TABLE IF NOT EXISTS metadata_tasks (
            id TEXT PRIMARY KEY,state TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS metadata_config(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    ''')


def apply_overrides(con,code):
    row=con.execute('SELECT metadata_overrides FROM works WHERE code=?',(code,)).fetchone()
    if not row:return
    values=json.loads(row[0] or '{}')
    allowed={'title','release_date','duration','series','studio','cover_url','large_cover_url'}
    values={key:value for key,value in values.items() if key in allowed}
    if values:con.execute('UPDATE works SET '+','.join(key+'=?' for key in values)+' WHERE code=?',[*values.values(),code])


class Library:
    def __init__(self,db):self.db=db

    def work(self,code):
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM works WHERE code=? COLLATE NOCASE',(code,)).fetchone()
            if not row:raise LookupError('作品不存在')
            item=dict(row);code=item['code']
            item['actors']=[dict(r) for r in con.execute('''SELECT a.id,COALESCE(fd.name,NULLIF(a.custom_name,''),NULLIF(a.name_zh,''),a.name) AS name,
                a.name_ja,a.custom_name,a.name AS source_name,fd.name AS fusion_name FROM actors a
                JOIN identity_works aw ON aw.actor_id=a.id LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id WHERE aw.code=?''',(code,))]
            from .language import match_key
            folded={match_key(value) for row in con.execute('''SELECT n.name,n.name_zh,n.name_ja,n.alias,n.stage_name,n.custom_name
                FROM identity_names n JOIN identity_works aw ON aw.actor_id=n.actor_id WHERE aw.code=?''',(code,)) for value in row if value}
            item['performers']=list(dict.fromkeys([a['name'] for a in item['actors']]+[
                value for value in json.loads(item['performers_json'] or '[]') if match_key(value) not in folded]))
            for actor in item['actors']:
                profile=con.execute('''SELECT avatar_key FROM actor_profiles WHERE actor_id=COALESCE(
                    (SELECT portrait_id FROM actor_fusion_display WHERE actor_id=?),?)''',(actor['id'],actor['id'])).fetchone()
                actor['avatar_image']='/api/studio/actors/'+str(actor['id'])+'/avatar' if profile and profile[0] else ''
            item['genres']=[r[0] for r in con.execute('SELECT DISTINCT COALESCE(l.zh,t.name) FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name WHERE t.code=? ORDER BY 1',(code,))]
            item['series_label']=self.db.metadata_label(con,'series',item['series']) if item['series'] else None
            item['studio_label']=self.db.metadata_label(con,'studio',item['studio']) if item['studio'] else None
            from .bilingual import label,actor_labels
            for field in ('publisher','director'):item[field+'_label']=label(con,field,item[field])
            item['genre_labels']=[{'original':r['name'],'zh':r['zh'],'ja':r['name']} for r in con.execute('SELECT DISTINCT t.name,COALESCE(l.zh,t.name) AS zh FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name WHERE t.code=? ORDER BY zh',(code,))]
            item['performer_labels']=[label(con,'actor_name',name) for name in item['performers']]
            for actor in item['actors']:
                actor_labels(con,actor)
                fused=actor.pop('fusion_name')
                if fused:actor['display_name']=actor['display_name_zh']=fused
            item['sources']=[dict(r) for r in con.execute('SELECT source,detail_url,series,studio,last_synced_at FROM work_sources WHERE code=? ORDER BY source',(code,))]
            item['videos']=[self.public_video(dict(r)) for r in con.execute('''SELECT v.*,l.id AS link_id FROM video_files v
                JOIN work_video_links l ON l.video_id=v.id WHERE l.code=? ORDER BY l.id''',(code,))]
        item['display_code']=item['catalog_code'] or (code if not code.startswith('LOCAL-') else '')
        item['image_url']='/api/library/works/'+quote(code,safe='')+'/cover'
        from .cover_quality import for_work
        item['cover_quality']=for_work(self.db,code)
        if item['cover_quality']['revision']:item['image_url']+='?cover='+item['cover_quality']['revision']
        item['favorite']=bool(item['favorite']);return item

    def video(self,video_id):
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM video_files WHERE id=?',(video_id,)).fetchone()
            if not row:raise LookupError('视频记录不存在')
            return dict(row)

    def public_video(self,row):
        from .video import VideoLibrary
        result=VideoLibrary.public(row);path=Path(row.get('local_path') or '')
        result['available']=path.is_file() if row.get('local_path') else bool(row.get('media_url')) and not row.get('source_id')
        result['format']=Path(row['name']).suffix.lstrip('.').upper()
        with self.db.connect() as con:
            history=con.execute('SELECT * FROM video_playback WHERE video_id=?',(row['id'],)).fetchone()
            result['work_codes']=[r[0] for r in con.execute('SELECT code FROM work_video_links WHERE video_id=?',(row['id'],))]
        result['history']=dict(history) if history else {'position':0,'duration':None,'completed':False,'favorite':False,'last_played_at':None,'progress_sequence':0}
        result['retired_source']=bool(row.get('source_id'));return result

    def videos(self,q='',page=1,page_size=30):
        escaped=q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        with self.db.connect() as con:
            where="source_id IS NULL AND (name LIKE ? ESCAPE '\\' OR code LIKE ? ESCAPE '\\')";args=['%'+escaped+'%']*2
            total=con.execute('SELECT COUNT(*) FROM video_files WHERE '+where,args).fetchone()[0]
            rows=con.execute('SELECT * FROM video_files WHERE '+where+' ORDER BY id DESC LIMIT ? OFFSET ?',[*args,page_size,(page-1)*page_size]).fetchall()
        return {'items':[self.public_video(dict(row)) for row in rows],'total':total,'page':page,'page_size':page_size}

    def register_local(self,path,code=''):
        path=Path(path).expanduser()
        if not path.is_absolute() or not path.is_file():raise ValueError('请提供已经存在的本地视频完整路径')
        path=path.resolve()
        if path.suffix.lower() not in VIDEO_EXTENSIONS-{'.m3u8'}:raise ValueError('请选择支持的视频文件扩展名；本地 HLS 文件请使用已有媒体地址入口')
        from .sources import normalize_code
        with self.db.connect() as con:
            option=con.execute("SELECT value FROM metadata_config WHERE key='settings'").fetchone()
        auto_code=json.loads(option[0]).get('auto_code',True) if option else True
        codes=codes_in_name(path.name) if auto_code else []
        if code:
            with self.db.connect() as con:existing=con.execute('SELECT code FROM works WHERE code=? COLLATE NOCASE',(code,)).fetchone()
            code=existing[0] if existing else normalize_code(code)
        else:code=codes[0] if len(codes)==1 else 'LOCAL-'+hashlib.sha256(str(path).casefold().encode()).hexdigest()[:16].upper()
        identity=hashlib.sha256(('local:'+str(path).casefold()).encode()).hexdigest();stamp=now()
        with self.db.connect() as con:
            con.execute('''INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at)
                VALUES(?,?,'',?,?) ON CONFLICT(code) DO NOTHING''',(code,path.stem,stamp,stamp))
            con.execute('''INSERT INTO video_files(identity,name,code,size,provenance,created_at,updated_at,local_path)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(identity) DO UPDATE SET name=excluded.name,size=excluded.size,
                local_path=excluded.local_path,updated_at=excluded.updated_at''',(identity,path.name,code,path.stat().st_size,'local',stamp,stamp,str(path)))
            video_id=con.execute('SELECT id FROM video_files WHERE identity=?',(identity,)).fetchone()[0]
            con.execute('INSERT INTO work_video_links(code,video_id,binding_method,associated_at) VALUES(?,?,?,?) ON CONFLICT DO NOTHING',(code,video_id,'manual',stamp))
        return {'video':self.public_video(self.video(video_id)),'code':code,'detail_url':'/works/'+quote(code,safe='')}

    def update(self,code,values,source_name='手动录入',source_url='',status='manual'):
        self.work(code)
        text_fields={'title','title_zh','title_ja','description','release_date','duration','series','studio','publisher','director','catalog_code','cover_url'}
        cleaned={key:str(value or '').strip() for key,value in values.items() if key in text_fields}
        if cleaned.get('description') and hasattr(self,'summaries'):
            translated=self.summaries.prepare({'description':cleaned['description']},translate=False)
            cleaned.update({k:v for k,v in translated.items() if k.startswith('summary_') or k=='description'})
        if any(len(str(value))>30000 for value in cleaned.values()):raise ValueError('字段内容过长')
        if 'title' in cleaned and not cleaned['title']:raise ValueError('作品标题不能为空')
        for key in ('cover_url',):
            if cleaned.get(key):
                from .video import checked_url
                cleaned[key]=checked_url(cleaned[key])
        performers=[str(v).strip()[:150] for v in values.get('performers',[]) if str(v).strip()][:100]
        genres=list(dict.fromkeys(str(v).strip()[:150] for v in values.get('genres',[]) if str(v).strip()))[:100]
        with self.db.connect() as con:
            old=con.execute('SELECT metadata_overrides FROM works WHERE code=?',(code,)).fetchone()
            overrides=json.loads(old[0] or '{}')
            overrides.update({k:v for k,v in cleaned.items() if k in {'title','release_date','duration','series','studio','cover_url'}})
            if 'cover_url' in cleaned:cleaned['large_cover_url']=cleaned['cover_url'];overrides['large_cover_url']=cleaned['cover_url']
            cleaned.update(metadata_overrides=json.dumps(overrides,ensure_ascii=False),metadata_source_name=source_name,
                metadata_source_url=source_url,metadata_updated_at=now(),metadata_status=status,last_synced_at=now())
            if 'performers' in values:cleaned['performers_json']=json.dumps(performers,ensure_ascii=False)
            if 'title_zh' in values or 'title_ja' in values:cleaned['title_translation_status']='manual'
            con.execute('UPDATE works SET '+','.join(key+'=?' for key in cleaned)+' WHERE code=?',[*cleaned.values(),code])
            if 'genres' in values or cleaned.get('series') or cleaned.get('studio'):
                row=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
                con.execute('''INSERT INTO work_sources(code,source,title,detail_url,series,studio,last_synced_at)
                    VALUES(?,'metadata',?,?,?,?,?) ON CONFLICT(code,source) DO UPDATE SET title=excluded.title,
                    detail_url=excluded.detail_url,series=excluded.series,studio=excluded.studio,last_synced_at=excluded.last_synced_at''',
                    (code,row['title'],source_url,row['series'],row['studio'],now()))
                if 'genres' in values:
                    con.execute("DELETE FROM source_terms WHERE code=? AND source='metadata'",(code,))
                    for name in genres:
                        con.execute("INSERT OR IGNORE INTO source_terms VALUES(?,'metadata',?)",(code,name))
                        label,complete=local_genre(name)
                        con.execute('INSERT OR IGNORE INTO term_labels VALUES(?,?,?)',(name,label,'local' if complete else 'pending'))
                    con.execute('DELETE FROM work_terms WHERE code=?',(code,))
                    con.execute("INSERT OR IGNORE INTO work_terms(code,kind,name) SELECT code,'category',name FROM source_terms WHERE code=?",(code,))
                from .taxonomy import apply_taxonomy
                apply_taxonomy(con,code)
        return self.work(code)

    def favorite(self,code,value):
        self.work(code)
        with self.db.connect() as con:con.execute('UPDATE works SET favorite=? WHERE code=?',(int(value),code))

    def progress(self,video_id,position,duration=None,completed=False,sequence=0,width=None,height=None):
        self.video(video_id)
        if not math.isfinite(position) or position<0 or (duration is not None and (not math.isfinite(duration) or duration<=0)):raise ValueError('播放时间无效')
        if duration:position=min(position,duration)
        with self.db.connect() as con:
            con.execute('''INSERT INTO video_playback(video_id,position,duration,completed,last_played_at,progress_sequence)
                VALUES(?,?,?,?,?,?) ON CONFLICT(video_id) DO UPDATE SET position=excluded.position,duration=excluded.duration,
                completed=excluded.completed,last_played_at=excluded.last_played_at,progress_sequence=excluded.progress_sequence
                WHERE excluded.progress_sequence>=video_playback.progress_sequence''',
                (video_id,position,duration,int(completed or bool(duration and position>=max(duration-5,duration*.98))),now(),sequence))
            if width and height:con.execute('UPDATE video_files SET width=?,height=?,duration_seconds=? WHERE id=?',(int(width),int(height),duration,video_id))

    def clear_history(self,video_id):
        self.video(video_id)
        with self.db.connect() as con:con.execute('UPDATE video_playback SET position=0,duration=NULL,completed=0,last_played_at=NULL,progress_sequence=0 WHERE video_id=?',(video_id,))

    def cache_cover(self,code,raw,url=''):
        if len(raw)>15*1024*1024:raise ValueError('图片超过 15 MB')
        try:
            with Image.open(io.BytesIO(raw)) as image:
                if image.width*image.height>30_000_000:raise ValueError('图片尺寸过大')
                mime=Image.MIME.get(image.format,'');image.verify()
        except (OSError,SyntaxError,Image.DecompressionBombError):raise ValueError('封面不是有效图片，或图片内容已经损坏') from None
        if not mime or mime=='image/svg+xml':raise ValueError('请选择有效的 PNG/JPEG/WebP 等图片')
        url=url or 'local-cover:'+hashlib.sha256(raw).hexdigest()
        with self.db.connect() as con:
            con.execute('UPDATE works SET cover_url=?,large_cover_url=? WHERE code=?',(url,url,code))
            row=con.execute('SELECT metadata_overrides FROM works WHERE code=?',(code,)).fetchone();overrides=json.loads(row[0] or '{}');overrides.update(cover_url=url,large_cover_url=url)
            con.execute('UPDATE works SET metadata_overrides=? WHERE code=?',(json.dumps(overrides),code))
        folder=self.db.data_dir/'images';folder.mkdir(exist_ok=True)
        for kind in ('cover','large'):
            key=hashlib.sha256(('original:'+kind+':'+url).encode()).hexdigest()
            path=folder/(key+'.img');temporary=path.with_suffix('.part');temporary.write_bytes(raw);temporary.replace(path)
            self.db.save_image(code,kind,url,url,key,mime)
        return {'image_url':'/api/library/works/'+quote(code,safe='')+'/cover?v='+hashlib.sha256(raw).hexdigest()[:12]}

    def cache_plan(self):
        folder=(self.db.data_dir/'previews').resolve();files=[]
        if folder.exists():
            for path in folder.iterdir():
                if path.is_file() and not path.is_symlink() and time.time()-path.stat().st_mtime>86400:files.append(path)
        with self.db.connect() as con:expired=con.execute('SELECT COUNT(*) FROM metadata_results WHERE expires_at<?',(time.time(),)).fetchone()[0]
        return {'expired_metadata':expired,'temporary_images':len(files),'bytes':sum(p.stat().st_size for p in files)},files

    def clear_cache(self):
        plan,files=self.cache_plan()
        for path in files:path.unlink(missing_ok=True)
        with self.db.connect() as con:con.execute('DELETE FROM metadata_results WHERE expires_at<?',(time.time(),))
        return plan
