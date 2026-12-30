"""Yearly exhibitions over Chrono City's read-only release index."""
from contextlib import nullcontext
from io import BytesIO
import json
import sqlite3
import re
from pathlib import Path
from threading import Lock
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, RedirectResponse, Response
from PIL import Image

from .chrono_city import ChronoCity, fields, identity, readonly, select_columns
from .config import ROOT
from .database import code_prefix
from .openlist_video import local_request
from .r18_storage import access
from .studio_common import StudioError
from .theater_holdings import STATES, evidence, membership_sql

CAST = {
    'derived_actress': ('derived_video_actress', 'actress_id'),
    'derived_actor': ('derived_video_actor', 'actor_id'),
    'local': ('identity_works', 'actor_id'),
}
PAGE = 12
SOURCE = '^(library|r18)$'
SCOPE = '^(all|maker|actor|series)$'


class TheaterCatalog(ChronoCity):
    def __init__(self, city, mode):
        super().__init__(city.db, city.private)
        self.mode = mode
        if mode == 'library':
            self.folder = self.folder/'personal'
            self.cache = self.folder/'history.sqlite3'
        else:
            self.lock = city.lock

    def source(self):
        if self.mode == 'library':
            return 'library', self.db.path.resolve()
        config = self.private.config()
        if not config.get('database_path'):
            raise StudioError('请先在数据管理中配置 R18 私人数据库', 404)
        return 'r18', Path(self.private.validate(config)['database_path']).resolve()


def holdings(catalogs):
    personal = catalogs['library']
    with readonly(personal.db.path.resolve()) as con:
        count = con.execute('SELECT COUNT(*) FROM works').fetchone()[0]
    result = {'library': {'available': True, 'count': count}}
    r18 = catalogs['r18']
    try:
        r18.source()
        data = r18.private.validate(r18.private.config())
        result['r18'] = {'available': True, 'count': data['works']}
    except (OSError, StudioError) as error:
        result['r18'] = {'available': False, 'message': str(error)}
    return result


def compare(catalogs, year, maker, membership, page):
    """Compare distinct release keys. CID-only entries have no matchable work number."""
    personal = catalogs['library'].ensure()
    reference = catalogs['r18'].ensure()
    confirmed, uncertain = evidence(catalogs['library'].db.path, reference)
    status, lookup = membership_sql('main', confirmed, uncertain)
    with readonly(reference) as con:
        con.execute('ATTACH DATABASE ? AS personal', (personal.as_uri()+'?mode=ro',))
        match = """SELECT w.key,w.year,w.maker FROM main.works w
            WHERE w.key IN (SELECT value FROM json_each(:confirmed))"""
        yearly = {}
        for field, query in {
            'r18': 'SELECT year,SUM(count) FROM main.annual GROUP BY year',
            'library': 'SELECT year,SUM(count) FROM personal.annual GROUP BY year',
            'matched': f'SELECT year,COUNT(*) FROM ({match}) GROUP BY year',
        }.items():
            for value, count in con.execute(query, lookup):
                yearly.setdefault(value, {'year': value, 'r18': 0, 'library': 0, 'matched': 0})[field] = count
        years = sorted(yearly.values(), key=lambda row: (row['year'] is None, row['year'] or 0))
        condition = 'year IS NULL' if year is None else 'year=:year'
        params = {**lookup,'year':year,'maker':maker,'membership':membership,'limit':PAGE+1,'offset':(page-1)*PAGE}
        makers = [dict(row) for row in con.execute(f"""WITH counts AS (
            SELECT maker,count FROM main.annual WHERE {condition}),
            hits AS (SELECT maker,COUNT(*) AS matched FROM ({match}) WHERE {condition} GROUP BY maker)
            SELECT counts.maker AS id,m.name,counts.count AS total,COALESCE(hits.matched,0) AS matched
            FROM counts JOIN main.makers m ON m.id=counts.maker LEFT JOIN hits ON hits.maker=counts.maker
            ORDER BY total DESC,counts.maker""", params)]
        predicates = ['w.'+condition]
        if maker:
            predicates.append('w.maker=:maker')
        if membership != 'all':
            predicates.append(f'({status})=:membership')
        rows = [dict(row) for row in con.execute(f"""SELECT w.key,w.cid,w.code,w.title,w.title_original,w.released,
            m.name AS studio,s.name AS series_name,{status} AS membership
            FROM main.works w JOIN main.makers m ON m.id=w.maker LEFT JOIN main.series s ON s.id=w.series
            WHERE {' AND '.join(predicates)} ORDER BY w.key LIMIT :limit OFFSET :offset""", params)]
    for item in rows[:PAGE]:
        if item['key'] in confirmed:
            item['detail'] = '/works/'+quote(confirmed[item['key']], safe='')
        if item['membership']=='unmatched':
            item['holding_reason'] = uncertain.get(item['key'], '缺少可比番号，或 R18 同番号记录存在冲突')
        if item['cid']:
            item['cover'] = '/api/studio/time-theater/cover?source=r18&cid='+quote(item['cid'], safe='')
    return {'years': years, 'makers': makers, 'items': rows[:PAGE], 'next': len(rows)>PAGE}


def cast_tables(con, mode):
    if mode == 'library':
        return ['local']
    return [kind for kind, (relation, foreign) in CAST.items() if kind != 'local'
            and {'id', 'name_kanji'} <= fields(con, kind)
            and {foreign, 'content_id'} <= fields(con, relation)]


def cast_sql(kind):
    relation, foreign = CAST[kind]
    if kind == 'local':
        return relation, 'actors', 'code', foreign, "COALESCE(NULLIF(a.custom_name,''),a.name)", 'a.deleted_at IS NULL'
    return relation, kind, 'cid', foreign, "COALESCE(NULLIF(a.name_kanji,''),CAST(a.id AS TEXT))", '1=1'


def overview(city):
    with readonly(city.ensure()) as con:
        year_counts = [[row[0], row[1]] for row in con.execute(
            'SELECT year,SUM(count) FROM annual GROUP BY year ORDER BY year')]
        mode = con.execute('SELECT mode FROM snapshot').fetchone()[0]
    return {'source': mode, 'unknown': next((n for y, n in year_counts if y is None), 0),
            'years': [[y, n] for y, n in year_counts if y is not None]}


def exhibition(city, images, year, scope, key, page, *, include_cast=True, cast_only=False,
               membership='all', include_holdings=False, spectrum=False, month=None):
    mode, source = city.source()
    index = city.ensure()
    show_holdings = include_holdings and mode == 'r18'
    confirmed, uncertain = evidence(city.db.path, index) if show_holdings else ({}, {})
    terms, args = [], {}
    with (access() if mode == 'r18' else nullcontext()), readonly(source) as con:
        con.create_function('theater_identity', 1, identity, deterministic=True)
        con.create_function('theater_prefix', 1, code_prefix, deterministic=True)
        con.execute('ATTACH DATABASE ? AS history', (index.as_uri()+'?mode=ro',))
        if mode == 'r18':
            con.execute('PRAGMA history.mmap_size=1073741824')
        kinds = cast_tables(con, mode)
        label = ''
        if scope in ('maker', 'series'):
            table = 'makers' if scope == 'maker' else 'series'
            found = con.execute(f'SELECT name FROM history.{table} WHERE id=? AND id<>\'\'', (key,)).fetchone()
            if found:
                label = found[0]
                terms.append(f'w.{scope}=:topic')
                args['topic'] = key
        elif scope == 'actor':
            kind, _, person = key.partition(':')
            if (kind in kinds or kind == 'local') and re.fullmatch(r'[0-9]{1,18}', person):
                person = int(person)
                relation, people, column, foreign, name, valid = cast_sql(kind)
                if kind == 'local' and mode == 'r18':
                    con.execute('ATTACH DATABASE ? AS library', (city.db.path.as_uri()+'?mode=ro',))
                    relation, people = 'library.'+relation, 'library.'+people
                found = con.execute(f'SELECT {name} FROM {people} a WHERE id=? AND {valid}', (person,)).fetchone()
                if found:
                    label = found[0]
                    reference = 'theater_identity(code)' if kind == 'local' else 'content_id'
                    match = 'key' if kind == 'local' else column
                    terms.append(f'w.{match} IN (SELECT {reference} FROM {relation} WHERE {foreign}=:person)')
                    args['person'] = person
        if scope != 'all' and not label:
            raise StudioError('这个专题在当前资料库中不存在', 404)
        history_where = ' AND '.join(terms) or '1=1'
        years = [list(row) for row in con.execute(
            f'SELECT year,COUNT(*) FROM history.works w WHERE {history_where} GROUP BY year ORDER BY year', args)] if scope != 'all' and not cast_only and not spectrum and page == 1 else []
        selected = 'w.year IS NULL' if year is None else 'w.year=:year'
        query = ' AND '.join([history_where, selected])
        bindings = {**args,'year':year}
        status, lookup = membership_sql('history', confirmed, uncertain)
        holdings_counts = None
        scoped_query = query
        if show_holdings:
            bindings.update(lookup)
            if page == 1 and not cast_only and not spectrum:
                holdings_counts = dict(con.execute(f"""SELECT {status} AS holding_state, COUNT(*)
                    FROM history.works w WHERE {query} GROUP BY holding_state""", bindings))
            if membership != 'all':
                scoped_query = f'{query} AND ({status})=:membership'
                bindings['membership'] = membership
        if spectrum:
            result = spectrum_page(con, scoped_query, bindings, status, month, page)
            cover_availability(con, city, result['items'])
        else:
            makers = [dict(row) for row in con.execute(f"""SELECT w.maker AS id,m.name,COUNT(*) AS count
                FROM history.works w JOIN history.makers m ON m.id=w.maker
                WHERE {scoped_query} GROUP BY w.maker ORDER BY count DESC,w.maker LIMIT 8""", bindings)] if not cast_only and page == 1 else []
            series = [dict(row) for row in con.execute(f"""SELECT w.series AS id,s.name,COUNT(*) AS count
                FROM history.works w JOIN history.series s ON s.id=w.series
                WHERE {scoped_query} GROUP BY w.series ORDER BY count DESC,w.series LIMIT 8""", bindings)] if not cast_only and page == 1 else []
            actors = []
            for kind in kinds if include_cast and page == 1 else []:
                relation, people, column, foreign, name, valid = cast_sql(kind)
                ref = 'r.code=w.code COLLATE NOCASE' if kind == 'local' else 'r.content_id=w.cid AND w.cid<>\'\''
                # Aggregate relationship rows before reading names. This also counts a work
                # once when an imported credit occurs at multiple ordinal positions.
                actors.extend(dict(row) for row in con.execute(f"""SELECT a.id,{name} AS name,ranked.count,:kind AS kind
                    FROM (SELECT r.{foreign} AS id,COUNT(DISTINCT w.key) AS count
                        FROM history.works w JOIN {relation} r ON {ref}
                        WHERE {scoped_query} GROUP BY r.{foreign} ORDER BY count DESC,id LIMIT 12) ranked
                    JOIN {people} a ON a.id=ranked.id WHERE {valid}""", {**bindings,'kind':kind}))
            actors = sorted(actors, key=lambda item: (-item['count'], item['kind'], item['id']))[:8]
            for actor in actors:
                if actor['kind'] == 'local':
                    actor['avatar'] = f"/api/studio/actors/{actor['id']}/avatar"
                elif 'image_url' in fields(con, actor['kind']):
                    actor['avatar'] = f"/api/studio/time-theater/portrait/{actor['kind']}/{actor['id']}"
            if cast_only:
                return {'actors': actors}
            holding_column = f',({status}) AS membership' if show_holdings else ''
            select = f"""SELECT w.*,m.name AS studio,s.name AS series_name{holding_column}
                FROM history.works w JOIN history.makers m ON m.id=w.maker LEFT JOIN history.series s ON s.id=w.series"""
            rows = [dict(row) for row in con.execute(
                f'{select} WHERE {scoped_query} ORDER BY w.key LIMIT :limit OFFSET :offset',
                {**bindings,'limit':PAGE+1,'offset':(page-1)*PAGE})]
            highlights = []
            if page == 1:
                with city.db.connect() as library:
                    local_codes = [row[0] for row in library.execute("""SELECT w.code FROM works w
                        JOIN work_images i ON i.code=w.code AND i.cache_key<>''
                        WHERE substr(w.release_date,1,4)=? GROUP BY w.code ORDER BY w.code LIMIT 96""", (str(year),))]
                keys = json.dumps(list({identity(code) for code in local_codes}))
                highlights = [dict(row) for row in con.execute(f"""{select}
                    WHERE w.key IN (SELECT value FROM json_each(:keys)) AND {scoped_query} ORDER BY w.key LIMIT 16""",
                    {**bindings,'keys':keys})]
            count = sum(holdings_counts.values()) if holdings_counts is not None else con.execute(
                f'SELECT COUNT(*) FROM history.works w WHERE {query}', bindings).fetchone()[0]
            features = {}
            if page == 1:
                visible = count if scoped_query == query else (holdings_counts or {}).get(membership, 0)
                prefix_rows = con.execute(f"""SELECT theater_prefix(w.code) AS prefix,COUNT(*) AS count
                    FROM history.works w WHERE {scoped_query} AND prefix GLOB '[A-Z]*'
                    AND prefix NOT GLOB '*[^A-Z]*' GROUP BY prefix ORDER BY count DESC,prefix LIMIT 3""", bindings)
                features = {'count':visible,'prefixes':[dict(row) for row in prefix_rows],'previous':None}
                if year is not None and visible:
                    if scope == 'all' and scoped_query == query:
                        previous = con.execute("""SELECT year,SUM(count) AS count FROM history.annual
                            WHERE year<:year GROUP BY year ORDER BY year DESC LIMIT 1""", bindings).fetchone()
                    else:
                        previous_scope = scoped_query.replace('w.year=:year', 'w.year<:year', 1)
                        previous = con.execute(f"""SELECT w.year,COUNT(*) AS count FROM history.works w
                            WHERE {previous_scope} GROUP BY w.year ORDER BY w.year DESC LIMIT 1""", bindings).fetchone()
                    if previous:
                        features['previous'] = dict(previous)
        if show_holdings and not spectrum:
            cover_availability(con, city, rows[:PAGE] + highlights)
    if spectrum:
        rows, highlights = result['items'], []
    candidates = {item['key']: item for item in (rows if spectrum else rows[:PAGE] + highlights)}
    local = {} if show_holdings else {identity(code): item for code,item in city.local_works(
        [item['code'] for item in candidates.values()] + (local_codes if page == 1 else [])).items()}
    credits = city.actors([item for item in candidates.values() if item['cid']])
    with city.db.connect() as library:
        for item in candidates.values():
            code = item['code']
            saved = {'code':confirmed[item['key']]} if show_holdings and item['key'] in confirmed else (
                None if show_holdings else local.get(item['key']))
            if item.get('membership') == 'unmatched':
                item['holding_reason'] = uncertain.get(item['key'], '缺少可比番号，或 R18 同番号记录存在冲突')
            item['actors'] = credits[item['cid']]
            if saved:
                code = saved['code']
                encoded = quote(code, safe='')
                item['detail'] = '/works/'+encoded
                if mode == 'library':
                    item.update(title=saved['title_zh'] or saved['title'] or item['title'],
                                title_original=saved['title_ja'] or item['title_original'])
                if images.local_file(code, 'cover') or images.previous_thumbnail(code):
                    item['cover'] = '/api/works/'+encoded+'/image?local_only=true'
                if mode == 'library' and not item['actors']:
                    item['actors'] = [dict(row) for row in library.execute("""SELECT a.id,
                        COALESCE(NULLIF(a.custom_name,''),a.name) AS name,'local' AS kind
                        FROM identity_works iw JOIN actors a ON a.id=iw.actor_id
                        WHERE iw.code=? AND a.deleted_at IS NULL LIMIT 24""", (code,))]
            if item.get('cover') and show_holdings:
                item['cover_state'] = 'local'
            if not item.get('cover') and item['cid'] and item.get('cover_state', 'cached') == 'cached':
                item['cover'] = '/api/studio/time-theater/cover?source=r18&cid='+quote(item['cid'], safe='')
    if spectrum:
        return result
    featured = sorted(candidates.values(), key=lambda item: (not bool(item.get('detail') and item.get('cover')), item['key']))[:5]
    return {'label': label, 'years': years, 'count': count, 'holdings': holdings_counts, 'features':features, 'makers': makers, 'actors': actors,
            'series': series, 'featured': featured if page == 1 else [],
            'items': [candidates[item['key']] for item in rows[:PAGE]], 'next': len(rows)>PAGE}


def install_routes(app):
    lock = Lock()

    def catalogs():
        city = app.state.chrono_city
        with lock:
            if not hasattr(city, 'theater_catalogs'):
                city.theater_catalogs = {mode: TheaterCatalog(city, mode) for mode in ('library', 'r18')}
        return city.theater_catalogs

    def catalog(source):
        return catalogs()[source] if source else app.state.chrono_city

    @app.get('/center/epoch/theater/database-health', include_in_schema=False)
    def database_health_page():
        return FileResponse(ROOT/'templates/database-health.html', headers={'Cache-Control':'no-store'})

    @app.get('/center/epoch/theater', include_in_schema=False)
    def theater_page():
        return FileResponse(ROOT/'templates/time-theater.html', headers={'Cache-Control':'no-store'})

    @app.get('/center/epoch/city', include_in_schema=False)
    def former_city():
        return RedirectResponse('/center/epoch/theater', status_code=302)

    api = APIRouter(prefix='/api/studio/time-theater', dependencies=[Depends(local_request)])

    @api.get('/sources')
    def theater_sources():
        return holdings(catalogs())

    @api.get('/compare')
    def theater_compare(year: int | None = Query(None, ge=1800, le=2100),
                        maker: str = Query('', max_length=120),
                        membership: str = Query('all', pattern=STATES),
                        page: int = Query(1, ge=1, le=150000)):
        return compare(catalogs(), year, maker, membership, page)

    @api.get('/overview')
    def theater_overview(source: str | None = Query(None, pattern=SOURCE)):
        return overview(catalog(source))

    @api.get('/exhibition')
    def theater_exhibition(year: int | None = Query(None, ge=1800, le=2100),
                           scope: str = Query('all', pattern='^(all|maker|actor|series)$'),
                           key: str = Query('', max_length=240), page: int = Query(1, ge=1, le=150000),
                           source: str | None = Query(None, pattern=SOURCE), membership: str = Query('all', pattern=STATES)):
        return exhibition(catalog(source), app.state.jobs.images, year, scope, key, page,
                          include_cast=False, include_holdings=source=='r18', membership=membership)

    @api.get('/spectrum')
    def theater_spectrum(year: int | None = Query(None, ge=1800, le=2100),
                         scope: str = Query('all', pattern='^(all|maker|actor|series)$'),
                         key: str = Query('', max_length=240), page: int = Query(1, ge=1, le=150000),
                         month: int | None = Query(None, ge=0, le=12),
                         membership: str = Query('all', pattern=STATES)):
        return exhibition(catalog('r18'), app.state.jobs.images, year, scope, key, page,
                          include_cast=False, include_holdings=True, membership=membership,
                          spectrum=True, month=month)

    @api.get('/record')
    def theater_record(cid: str = Query(min_length=1, max_length=120)):
        city = catalog('r18')
        _, path = city.source()
        with access(), readonly(path) as con:
            columns = select_columns(fields(con,'derived_video'),
                ('runtime_mins','comment_ja','comment_en','title_en','service_code'))
            row = con.execute(f'SELECT {columns} FROM derived_video WHERE content_id=? LIMIT 1', (cid,)).fetchone()
        if not row:
            raise StudioError('R18 资料不存在',404)
        return dict(row)

    @api.get('/cast')
    def theater_cast(year: int | None = Query(None, ge=1800, le=2100),
                     scope: str = Query('all', pattern='^(all|maker|actor|series)$'),
                     key: str = Query('', max_length=240), source: str | None = Query(None, pattern=SOURCE),
                     membership: str = Query('all', pattern=STATES)):
        return exhibition(catalog(source), app.state.jobs.images, year, scope, key, 1, cast_only=True,
                          include_holdings=source=='r18' and membership!='all',membership=membership)

    @api.get('/portrait/{kind}/{person}')
    def portrait(kind: str, person: int):
        mode, source = catalog('r18').source()
        if mode == 'r18' and kind in ('derived_actor', 'derived_actress'):
            with access(), readonly(source) as con:
                item = con.execute(f'SELECT image_url FROM {kind} WHERE id=?', (person,)).fetchone() if +                    {'id','image_url'} <= fields(con, kind) else None
            data = app.state.jobs.images.network_cached(item[0]) if item and item[0] else None
            if data and len(data) <= 15*1024*1024:
                try:
                    with Image.open(BytesIO(data)) as image:
                        if image.width*image.height <= 30_000_000 and image.format in {'JPEG','PNG','WEBP','GIF','AVIF'}:
                            mime = Image.MIME[image.format]
                            image.verify()
                            return Response(data, media_type=mime, headers={'Cache-Control':'private, max-age=3600'})
                except (OSError, SyntaxError, ValueError, KeyError, Image.DecompressionBombError):
                    pass
        raise StudioError('暂无已缓存的演员头像', 404)

    @api.get('/cover')
    def theater_cover(cid: str = Query(min_length=1, max_length=120), source: str | None = Query(None, pattern=SOURCE)):
        body, mime = catalog(source).cached_cover(cid, app.state.jobs.images)
        return Response(body, media_type=mime, headers={'Cache-Control':'private, max-age=3600'})

    app.include_router(api)


def cover_availability(con, city, items):
    """Resolve addresses in batch. Only the existing image endpoint reads bytes."""
    columns = [c for c in ('jacket_full_url', 'jacket_thumb_url') if c in fields(con, 'derived_video')]
    addresses = {}
    if columns:
        ids = json.dumps([item['cid'] for item in items if item.get('cid')])
        for row in con.execute('SELECT content_id,' + ','.join(columns) +
                               ' FROM derived_video WHERE content_id IN (SELECT value FROM json_each(?))', (ids,)):
            addresses[row[0]] = [url for url in tuple(row)[1:] if url and url.strip()]
    urls = {u for values in addresses.values() for u in values}
    cached, failed = set(), set()
    if urls:
        params = (json.dumps(list(urls)),)
        with readonly(city.db.path) as library:
            failed.update(row[0] for row in library.execute("""
                SELECT requested_url FROM work_images WHERE kind='cover' AND status='failed'
                AND requested_url IN (SELECT value FROM json_each(?))""", params))
        network = city.db.data_dir/'network'/'requests.sqlite3'
        if network.is_file() and not network.is_symlink():
            try:
                with readonly(network) as cache:
                    for url, status, validation in cache.execute("""
                        SELECT url,status,validation FROM responses
                        WHERE url IN (SELECT value FROM json_each(?))""", params):
                        if status == 200 and validation == 'decoded_image':
                            cached.add(url)
                        elif status >= 400:
                            failed.add(url)
            except sqlite3.Error:
                # An unavailable cache index cannot prove a download failed.
                cached.update(urls)
    for item in items:
        links = addresses.get(item['cid'], [])
        item['cover_state'] = ('no_url' if not links else 'cached' if cached.intersection(links)
                               else 'failed' if failed.intersection(links) else 'uncached')


SPECTRUM_PAGE = 240


def spectrum_page(con, query, bindings, status, month, page):
    month_sql = "CASE WHEN w.year IS NULL THEN 0 ELSE CAST(substr(w.released,6,2) AS INTEGER) END"
    months = dict(con.execute(f"""SELECT {month_sql} AS month,COUNT(*) FROM history.works w
        WHERE {query} GROUP BY month ORDER BY month""", bindings))
    if month is not None:
        query += f' AND ({month_sql})=:month'
    rows = con.execute(f"""WITH slice AS MATERIALIZED (
            SELECT w.rowid AS rid FROM history.works w WHERE {query}
            ORDER BY w.released,w.maker,w.key LIMIT :limit OFFSET :offset)
        SELECT w.*,m.name AS studio,s.name AS series_name,({status}) AS membership
        FROM slice JOIN history.works w ON w.rowid=slice.rid
        JOIN history.makers m ON m.id=w.maker LEFT JOIN history.series s ON s.id=w.series
        ORDER BY w.released,w.maker,w.key""",
        {**bindings, 'month':month, 'limit':SPECTRUM_PAGE, 'offset':(page-1)*SPECTRUM_PAGE})
    return {'months':months, 'items':[dict(row) for row in rows],
            'total':sum(months.values()) if month is None else months.get(month, 0),
            'size':SPECTRUM_PAGE}
