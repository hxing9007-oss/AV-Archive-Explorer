"""Read-only R18 projection and independent cache for the historical city."""
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import date
from io import BytesIO
from pathlib import Path
from threading import Lock
import json
import mimetypes
import re
import sqlite3
import time
import unicodedata
from uuid import uuid4
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from PIL import Image

from .manufacturer_regions import latin_name
from .openlist_video import local_request
from .studio_common import StudioError


CACHE_VERSION = 2
PAGE = 18


def identity(code, cid=''):
    code = unicodedata.normalize('NFKC', str(code or '')).upper().strip()
    if not code:
        return 'CID:'+str(cid).strip().casefold() if cid else ''
    match = re.fullmatch(r'([A-Z]+)[ _−‐–-]*(\d+)', code)
    if match:
        return match[1]+':'+str(int(match[2]))
    # Irregular numeric formats keep their segmentation.
    return re.sub(r'[ _]+', '-', code)


def year_of(value):
    try:
        value = str(value or '').strip()
        year = int(value) if re.fullmatch(r'[0-9]{4}', value) else date.fromisoformat(value[:10]).year
        return year if 1800 <= year <= 2100 else None
    except ValueError:
        return None


@contextmanager
def readonly(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=2)) as con:
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA query_only=ON')
        con.execute('PRAGMA trusted_schema=OFF')
        yield con


def fields(con, table):
    return {row['name'] for row in con.execute(f'PRAGMA table_info({table})')}


def select_columns(available, requested):
    return ','.join(name if name in available else f"NULL AS {name}" for name in requested)


class ChronoCity:
    def __init__(self, db, private):
        self.db, self.private = db, private
        self.folder = db.data_dir/'cache'/'chrono-city'
        self.cache = self.folder/'history.sqlite3'
        self.lock = Lock()
        self.progress = None

    def source(self):
        options = self.private.options()
        if options and options.get('revision'):
            path = Path(options['database_path']).resolve()
            if path != self.db.path.resolve():
                return 'r18', path
        return 'library', self.db.path.resolve()

    @staticmethod
    def revision(mode, path):
        info = path.stat()
        sidecar = Path(str(path)+'-wal')
        try:
            wal = sidecar.stat()
            extra = (wal.st_size, wal.st_mtime_ns) if wal.st_size>32 else ()
        except FileNotFoundError:
            extra = ()
        return json.dumps((CACHE_VERSION, mode, str(path), info.st_size, info.st_mtime_ns, extra))

    def ensure(self, refresh=False):
        requested = time.time()
        with self.lock:
            mode, path = self.source()
            from .r18_storage import access
            from contextlib import nullcontext
            with access() if mode=='r18' else nullcontext():
                stamp = self.revision(mode,path)
                if self.cache.is_file():
                    try:
                        with readonly(self.cache) as con:
                            source, generated = con.execute('SELECT source, generated FROM snapshot').fetchone()
                        if source==stamp and (not refresh or generated>=requested):
                            return self.cache
                    except (sqlite3.Error, TypeError):
                        pass
                self.folder.mkdir(parents=True, exist_ok=True)
                pending = self.folder/(uuid4().hex+'.part')
                self.progress = {'state':'reading','processed':0}
                try:
                    with readonly(path) as source, closing(sqlite3.connect(pending)) as con:
                        self.build(con,source,mode,stamp)
                    if self.revision(mode,path)!=stamp:
                        raise StudioError('资料库刚更新，请重新读取时城',409)
                    pending.replace(self.cache)
                finally:
                    pending.unlink(missing_ok=True)
                    self.progress = None
                return self.cache

    def build(self, con, source, mode, stamp):
        con.executescript("""
            CREATE TABLE snapshot(source TEXT,generated REAL,mode TEXT);
            CREATE TABLE makers(id TEXT PRIMARY KEY,name TEXT NOT NULL);
            CREATE TABLE series(id TEXT PRIMARY KEY,name TEXT NOT NULL);
            CREATE TABLE works(key TEXT PRIMARY KEY,cid TEXT NOT NULL,code TEXT NOT NULL,
              title TEXT NOT NULL,title_original TEXT NOT NULL,released TEXT NOT NULL,year INTEGER,maker TEXT NOT NULL,series TEXT NOT NULL);
            CREATE TABLE holding_conflicts(key TEXT PRIMARY KEY);
            CREATE TRIGGER capture_holding_conflict BEFORE INSERT ON works
            WHEN NEW.cid<>'' AND EXISTS (SELECT 1 FROM works w WHERE w.key=NEW.key AND w.cid<>NEW.cid
                AND (w.maker<>NEW.maker OR w.released<>NEW.released OR NEW.year IS NULL))
            BEGIN INSERT OR IGNORE INTO holding_conflicts VALUES(NEW.key); END;
        """)
        con.execute('INSERT INTO snapshot VALUES(?,?,?)',(stamp,time.time(),mode))
        con.execute('INSERT INTO makers VALUES(?,?)',('unknown','Unknown Studio'))
        makers, series = {}, {}
        if mode=='r18':
            core = fields(source,'derived_video')
            if not {'content_id','dvd_id','release_date'} <= core:
                raise StudioError('R18 离线库缺少时城需要的作品标识或发行日期字段',422)
            for table,target in [('derived_maker',makers),('derived_series',series)]:
                columns = fields(source,table)
                if 'id' not in columns:
                    continue
                for row in source.execute('SELECT '+select_columns(columns,('id','name_en','name_ja'))+f' FROM {table}'):
                    key = str(row['id'])
                    target[key] = (latin_name(row['name_en'],row['name_ja']) or 'Studio '+key) if table=='derived_maker' else (
                        row['name_en'] or row['name_ja'] or 'Series '+key)
            cursor = source.execute('SELECT '+select_columns(core,(
                'content_id','dvd_id','title_en','title_ja','release_date','maker_id','series_id'))+' FROM derived_video ORDER BY rowid')
        else:
            cursor = source.execute('SELECT code,title,title_zh,title_ja,release_date,studio,series FROM works ORDER BY rowid')
        query = """INSERT INTO works VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(key) DO UPDATE SET cid=excluded.cid,code=excluded.code,title=excluded.title,
              title_original=excluded.title_original,released=excluded.released,year=excluded.year,maker=excluded.maker,series=excluded.series
            WHERE works.year IS NULL AND excluded.year IS NOT NULL"""
        processed=0
        while batch := cursor.fetchmany(8192):
            rows=[]
            for row in batch:
                if mode=='r18':
                    cid,code,english,japanese,released,maker,group = tuple(row)
                    maker = str(maker) if str(maker) in makers else 'unknown'
                    group = str(group) if str(group) in series else ''
                    title, original = japanese or english, japanese
                else:
                    code,raw,chinese,japanese,released,studio,group = tuple(row)
                    cid, title, original = '', chinese or raw, japanese
                    label = latin_name(studio)
                    maker = 'local:'+label.casefold() if label else 'unknown'
                    if label:
                        makers.setdefault(maker,label)
                    if group:
                        series.setdefault(group,group)
                key = identity(code,cid)
                if key:
                    rows.append((key,cid or '',code or '',title or '',original or '',str(released or ''),year_of(released),maker,group or ''))
            con.executemany(query,rows)
            processed+=len(batch)
            self.progress={'state':'reading','processed':processed}
        self.progress={'state':'indexing','processed':processed}
        con.executemany('INSERT INTO makers VALUES(?,?)',makers.items())
        con.executemany('INSERT INTO series VALUES(?,?)',series.items())
        con.executescript("""
            DROP TRIGGER capture_holding_conflict;
            CREATE INDEX city_works_year ON works(year DESC,key);
            CREATE INDEX city_works_district ON works(maker,year DESC,key);
            CREATE INDEX city_works_exhibit ON works(maker,series,year DESC,key);
            CREATE INDEX city_works_cid ON works(cid);
            CREATE TABLE annual AS SELECT maker,year,count(*) AS count FROM works GROUP BY maker,year;
            CREATE TABLE exhibits AS SELECT maker,series,MIN(year) AS first,COUNT(*) AS count
                FROM works WHERE series<>'' GROUP BY maker,series;
            CREATE INDEX city_exhibits_maker ON exhibits(maker,count DESC);
        """)
        con.execute('UPDATE snapshot SET generated=?',(time.time(),))
        con.commit()

    def overview(self, refresh=False):
        with readonly(self.ensure(refresh)) as con:
            districts={}
            for row in con.execute("""SELECT a.*,m.name FROM annual a JOIN makers m ON m.id=a.maker
                    ORDER BY a.maker,a.year"""):
                district=districts.setdefault(row['maker'],{'id':row['maker'],'name':row['name'],'years':[],'total':0,'unknown':0})
                district['total']+=row['count']
                if row['year'] is None:
                    district['unknown']=row['count']
                else:
                    district['years'].append([row['year'],row['count']])
            for item in districts.values():
                item['series']=[dict(row) for row in con.execute("""SELECT e.series AS id,s.name,e.first,e.count
                    FROM exhibits e JOIN series s ON s.id=e.series WHERE e.maker=? ORDER BY e.count DESC,e.series LIMIT 5""",(item['id'],))]
            first,last=con.execute('SELECT MIN(year),MAX(year) FROM annual').fetchone()
            mode=con.execute('SELECT mode FROM snapshot').fetchone()[0]
        return {'source':mode,'first':first,'last':last,'districts':sorted(districts.values(),key=lambda d:(-d['total'],d['id']))}

    def local_works(self, codes):
        if not codes:
            return {}
        with self.db.connect() as con:
            rows=con.execute('SELECT code,title,title_zh,title_ja FROM works WHERE code IN (SELECT value FROM json_each(?))',
                             (json.dumps(codes),))
            return {row['code']:dict(row) for row in rows}

    def actors(self, rows):
        cids=[row['cid'] for row in rows if row['cid']]
        result=defaultdict(list)
        mode,path=self.source()
        if mode=='r18' and cids:
            from .r18_storage import access
            with access(), readonly(path) as con:
                for table,relation,column in [('derived_actress','derived_video_actress','actress_id'),
                                              ('derived_actor','derived_video_actor','actor_id')]:
                    if not {'id','name_kanji'}<=fields(con,table) or not {'content_id',column}<=fields(con,relation):
                        continue
                    for row in con.execute(f"""SELECT r.content_id,a.id,a.name_kanji FROM {relation} r
                        JOIN {table} a ON r.{column}=a.id WHERE r.content_id IN (SELECT value FROM json_each(?))""",(json.dumps(cids),)):
                        if row['name_kanji']:
                            value={'name':row['name_kanji'],'id':str(row['id']),'kind':table}
                            if value not in result[row['content_id']]:
                                result[row['content_id']].append(value)
        return result

    def gallery(self, maker, year, group, view, page, code=''):
        filters,args=[],[]
        if maker:
            filters.append('w.maker=?');args.append(maker)
        if group:
            filters.append('w.series=?');args.append(group)
        if code:
            filters.append('w.key=?');args.append(identity(code))
        if view=='unknown':
            filters.append('w.year IS NULL')
        elif year is not None:
            filters.append('w.year=?' if view=='annual' else 'w.year<=?');args.append(year)
        where='WHERE '+' AND '.join(filters) if filters else ''
        with readonly(self.ensure()) as con:
            rows=[dict(row) for row in con.execute(f"""SELECT w.*,m.name AS studio,s.name AS series_name
                FROM works w JOIN makers m ON m.id=w.maker LEFT JOIN series s ON s.id=w.series
                {where} ORDER BY w.year DESC,w.key LIMIT ? OFFSET ?""",(*args,PAGE+1,(page-1)*PAGE))]
        local=self.local_works([row['code'] for row in rows])
        featured=rows[:PAGE]
        credits=self.actors(featured)
        categories=defaultdict(list)
        if local:
            with self.db.connect() as con:
                for term in con.execute("""SELECT code,name FROM work_terms
                        WHERE kind='category' AND code IN (SELECT value FROM json_each(?))
                        ORDER BY code,name""",(json.dumps(list(local)),)):
                    if len(categories[term['code']])<16:
                        categories[term['code']].append(term['name'])
        for row in featured:
            saved=local.get(row['code'])
            row['actors']=credits[row['cid']]
            if saved:
                url=quote(saved['code'],safe='')
                row.update(title=saved['title_zh'] or saved['title'] or row['title'], local=True,
                           detail='/works/'+url, cover='/api/works/'+url+'/image?local_only=true')
                row['title_original']=saved['title_ja'] or row['title_original']
                row['tags']=categories[saved['code']]
                if not row['actors']:
                    with self.db.connect() as con:
                        local_cast=con.execute("""SELECT a.id,COALESCE(NULLIF(a.custom_name,''),a.name) AS name
                            FROM identity_works iw JOIN actors a ON a.id=iw.actor_id
                            WHERE iw.code=? AND a.deleted_at IS NULL""",(saved['code'],))
                        row['actors']=[{**dict(actor),'kind':'local'} for actor in local_cast]
            elif row['cid']:
                row['cover']='/api/studio/chrono-city/cover?cid='+quote(row['cid'],safe='')
        return {'items':featured,'next':len(rows)>PAGE,'page':page}

    def cached_cover(self, cid, images):
        mode,path=self.source()
        if mode=='r18':
            from .r18_storage import access
            with access(), readonly(path) as con:
                available=fields(con,'derived_video')
                wanted=[name for name in ('jacket_thumb_url','jacket_full_url') if name in available]
                row=con.execute('SELECT '+','.join(wanted)+' FROM derived_video WHERE content_id=? LIMIT 1',(cid,)).fetchone() if wanted else None
            for url in dict.fromkeys(filter(None,row or ())):
                body=images.network_cached(url)
                if not body or len(body)>15*1024*1024:
                    continue
                try:
                    with Image.open(BytesIO(body)) as image:
                        if image.format not in {'JPEG','PNG','WEBP','GIF','AVIF'} or image.width*image.height>30_000_000:
                            continue
                        mime=Image.MIME[image.format]
                        image.verify()
                    return body,mime
                except (OSError,SyntaxError,ValueError,Image.DecompressionBombError,KeyError):
                    continue
        raise StudioError('没有已缓存的封面',404)

    def search(self, q):
        clean=q.strip()
        if not clean:
            return {'items':[]}
        escaped=clean.replace('\x00','').replace('!','!!').replace('%','!%').replace('_','!_')
        pattern='%'+escaped+'%'
        with readonly(self.ensure()) as con:
            makers=[dict(row) for row in con.execute("SELECT id,name FROM makers WHERE name LIKE ? ESCAPE '!' LIMIT 12",(pattern,))]
            works=[dict(row) for row in con.execute("""SELECT key,code,title,maker,year,series FROM works
                WHERE key=? OR code LIKE ? ESCAPE '!' OR title LIKE ? ESCAPE '!' LIMIT 18""",
                (identity(clean),pattern,pattern))]
            mode,path=self.source()
            actors=[]
            if mode=='r18':
                from .r18_storage import access
                with access(), readonly(path) as raw:
                    if {'id','name_kanji'}<=fields(raw,'derived_actress') and {'content_id','actress_id'}<=fields(raw,'derived_video_actress'):
                        columns=fields(raw,'derived_actress')
                        names=['name_kanji']+(['name_romaji'] if 'name_romaji' in columns else [])
                        where=' OR '.join(f"{name} LIKE ? ESCAPE '!'" for name in names)
                        for actor in raw.execute(f'SELECT id,name_kanji FROM derived_actress WHERE {where} LIMIT 12',[pattern]*len(names)):
                            examples=[row[0] for row in raw.execute('SELECT content_id FROM derived_video_actress WHERE actress_id=? LIMIT 100',(actor['id'],))]
                            hit=con.execute("""SELECT maker,code,title,year,series FROM works WHERE cid IN
                                (SELECT value FROM json_each(?)) ORDER BY year DESC LIMIT 1""",(json.dumps(examples),)).fetchone()
                            actors.append({'name':actor['name_kanji'],**(dict(hit) if hit else {})})
            else:
                with self.db.connect() as local:
                    for actor in local.execute("""SELECT a.name,(SELECT aw.code FROM actor_works aw
                            WHERE aw.actor_id=a.id ORDER BY aw.code LIMIT 1) AS code
                            FROM actors a WHERE a.deleted_at IS NULL AND a.name LIKE ? ESCAPE '!' LIMIT 12""",(pattern,)):
                        hit=con.execute('SELECT maker,code,title,year,series FROM works WHERE key=?',(identity(actor['code']),)).fetchone()
                        actors.append({'name':actor['name'],**(dict(hit) if hit else {})})
        return {'items':[{'kind':'district',**item} for item in makers]+
                [{'kind':'work',**item} for item in works]+[{'kind':'actor',**item} for item in actors]}

    def cast_history(self, person, kind, maker):
        mode,path=self.source()
        name,avatar,biography,raw_id='','','',str(person)
        if kind=='local':
            with self.db.connect() as local:
                actor=local.execute("""SELECT a.name,a.custom_name,COALESCE(ap.avatar_key,'') AS avatar,
                    COALESCE(ap.biography,'') AS biography
                    FROM actors a LEFT JOIN actor_profiles ap ON ap.actor_id=a.id
                    WHERE a.id=? AND a.deleted_at IS NULL""",(person,)).fetchone()
                if not actor:
                    raise StudioError('演员档案不存在',404)
                name=actor['custom_name'] or actor['name']
                avatar=f'/api/studio/actors/{person}/avatar' if actor['avatar'] else ''
                biography=actor['biography']
                keys={identity(row[0]) for row in local.execute('SELECT code FROM identity_works WHERE actor_id=?',(person,))}
            column='key'
        elif mode=='r18':
            table,relation,fk={
                'derived_actress':('derived_actress','derived_video_actress','actress_id'),
                'derived_actor':('derived_actor','derived_video_actor','actor_id')
            }[kind]
            from .r18_storage import access
            with access(), readonly(path) as raw:
                if not {'id','name_kanji'}<=fields(raw,table) or not {'content_id',fk}<=fields(raw,relation):
                    raise StudioError('当前 R18 库没有对应的演员关联表',404)
                row=raw.execute(f'SELECT name_kanji FROM {table} WHERE id=?',(person,)).fetchone()
                if not row:
                    raise StudioError('演员资料不存在',404)
                name=row[0]
                keys={row[0] for row in raw.execute(f'SELECT content_id FROM {relation} WHERE {fk}=?',(person,)) if row[0]}
            column='cid'
        else:
            raise StudioError('当前未启用 R18 离线资料',404)
        code_filter=f'{column} IN (SELECT value FROM json_each(?))'
        params=[json.dumps(sorted(keys))]
        if maker:
            code_filter+=' AND maker=?';params.append(maker)
        with readonly(self.ensure()) as con:
            values=dict(con.execute(f'SELECT year,COUNT(*) FROM works WHERE {code_filter} GROUP BY year',params))
            examples=[dict(row) for row in con.execute(f"""SELECT code,title,year,maker,series FROM works
                WHERE {code_filter} ORDER BY year DESC,key LIMIT 8""",params)]
        return {'id':raw_id,'name':name,'avatar':avatar,'biography':biography,
                'total':sum(values.values()),'unknown':values.pop(None,0),
                'years':sorted(values.items()),'examples':examples}


def install_routes(app):
    mimetypes.add_type('application/javascript','.mjs',strict=True)
    api=APIRouter(prefix='/api/studio/chrono-city',dependencies=[Depends(local_request)])

    @api.get('/interior/summary')
    def interior_summary(maker: str = Query(min_length=1, max_length=250)):
        from .city_interiors import summary
        return summary(app.state.db, maker)

    @api.get('/interior/inventory')
    def interior_inventory(maker: str = Query(min_length=1, max_length=250), refresh: bool = False):
        from .city_interiors import inventory
        return inventory(app.state.db, maker, refresh)

    @api.get('/interior/works')
    def interior_works(maker: str = Query(min_length=1, max_length=250),
                       q: str = Query('', max_length=200), year: int | None = Query(None, ge=0, le=2100),
                       series: str | None = Query(None, max_length=1000), prefix: str = Query('', max_length=100),
                       actor: int | None = Query(None, ge=1, le=9223372036854775807),
                       page: int = Query(1, ge=1, le=1000000), favorites: bool = False):
        from .city_interiors import works
        return works(app.state.db, maker, q=q, year=year, series=series, prefix=prefix,
                     actor=actor, page=page, favorites=favorites)

    @api.get('/interior/actors')
    def interior_actors(maker: str = Query(min_length=1, max_length=250),
                        q: str = Query('', max_length=200), year: int | None = Query(None, ge=0, le=2100),
                        series: str | None = Query(None, max_length=1000), prefix: str = Query('', max_length=100),
                        page: int = Query(1, ge=1, le=1000000)):
        from .city_interiors import actors
        return actors(app.state.db, maker, q=q, year=year, series=series, prefix=prefix, page=page)

    @api.get('/s1/portraits')
    def portraits(after: int = Query(0, ge=0, le=9223372036854775807)):
        from .s1_interior import portraits as s1_portraits
        return s1_portraits(app.state.db, app.state.chrono_city.private, after)

    @api.get('/streets')
    def streets():
        from .city_atlas import atlas
        return atlas(app.state.db)

    @api.get('/overview')
    def overview(refresh:bool=False):
        return app.state.chrono_city.overview(refresh)

    @api.get('/progress')
    def progress():
        return app.state.chrono_city.progress or {'state':'idle'}

    @api.get('/gallery')
    def gallery(maker:str=Query('',max_length=120),year:int|None=Query(None,ge=1800,le=2100),
                series:str=Query('',max_length=120),view:str=Query('history',pattern='^(history|annual|unknown)$'),
                page:int=Query(1,ge=1,le=5000),code:str=Query('',max_length=100)):
        return app.state.chrono_city.gallery(maker,year,series,view,page,code)

    @api.get('/cover')
    def cover(cid:str=Query(min_length=1,max_length=120)):
        encoded,mime=app.state.chrono_city.cached_cover(cid,app.state.jobs.images)
        return Response(encoded,media_type=mime,headers={'Cache-Control':'private, max-age=3600'})

    @api.get('/search')
    def search(q:str=Query('',min_length=1,max_length=100)):
        return app.state.chrono_city.search(q)

    @api.get('/actors/{person}')
    def cast_history(person:int,kind:str=Query(pattern='^(local|derived_actress|derived_actor)$'),
                     maker:str=Query('',max_length=120)):
        return app.state.chrono_city.cast_history(person,kind,maker)

    app.include_router(api)
