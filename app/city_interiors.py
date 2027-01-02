"""Local-only exhibits. City membership is resolved by the same code as the map."""
from collections import Counter
from contextlib import contextmanager
import json
import re
from urllib.parse import quote

from .chrono_city import readonly, year_of
from .city_atlas import building_codes
from .database import code_prefix


PAGE_SIZE = 12
PORTRAIT_PAGE = 18


@contextmanager
def collection(db, maker, refresh=False):
    tenant, codes = building_codes(db, maker, refresh=refresh)
    with readonly(db.path.resolve()) as con:
        con.execute('BEGIN')
        yield con, tenant, json.dumps(codes, ensure_ascii=False)


def summary(db, maker):
    with collection(db, maker) as (con, tenant, codes):
        row = con.execute("""
            WITH selection AS (SELECT value AS code FROM json_each(?))
            SELECT (SELECT COUNT(*) FROM works JOIN selection USING(code)) AS works,
                   (SELECT COUNT(DISTINCT a.id) FROM identity_works iw
                    JOIN selection s ON s.code=iw.code JOIN actors a ON a.id=iw.actor_id
                    WHERE a.deleted_at IS NULL) AS actors
        """, (codes,)).fetchone()
        return {'id': tenant['id'], 'name': tenant['name'], **dict(row)}


def labels(con, names):
    return {row['original']: row['zh'] for row in con.execute("""
        SELECT original,zh FROM metadata_labels WHERE kind='series' AND zh<>''
        AND original IN (SELECT value FROM json_each(?))
    """, (json.dumps(list(names), ensure_ascii=False),))}


def inventory(db, maker, refresh=False):
    with collection(db, maker, refresh) as (con, tenant, codes):
        series, years, prefixes = Counter(), Counter(), Counter()
        for code, name, released in con.execute("""
                SELECT code, series, release_date FROM works
                WHERE code IN (SELECT value FROM json_each(?)) ORDER BY code
        """, (codes,)):
            series[name or ''] += 1
            years[year_of(released) or 0] += 1
            prefixes[code_prefix(code)] += 1
        translated = labels(con, series)
        return dict(id=tenant['id'], total=sum(years.values()),
                    years=sorted(years.items(), reverse=True), prefixes=prefixes.most_common(),
                    series=[dict(original=k, zh=translated.get(k,''), count=n)
                            for k, n in series.most_common()])


def matching_works(con, codes, *, q='', year=None, series=None, prefix='', actor=None, favorites=False):
    clauses = ['w.code IN (SELECT value FROM json_each(?))']
    args = [codes]
    if year is not None:
        con.create_function('city_year', 1, lambda date: year_of(date) or 0, deterministic=True)
        clauses.append('city_year(w.release_date)=?')
        args.append(year)
    if series is not None:
        clauses.append("COALESCE(w.series,'')=?")
        args.append(series)
    if prefix:
        con.create_function('city_prefix', 1, code_prefix, deterministic=True)
        clauses.append('city_prefix(w.code)=?')
        args.append(prefix)
    if actor is not None:
        clauses.append("""w.code IN (SELECT iw.code FROM identity_works iw
                        JOIN actors a ON a.id=iw.actor_id WHERE a.id=? AND a.deleted_at IS NULL)""")
        args.append(actor)
    if favorites:
        clauses.append('w.favorite=1')
    if q.strip():
        clauses.append("""(instr(lower(w.code),lower(?)) OR instr(lower(w.catalog_code),lower(?))
                       OR instr(lower(w.title),lower(?)) OR instr(lower(w.title_zh),lower(?))
                       OR instr(lower(w.title_ja),lower(?)))""")
        args.extend([q.strip()]*5)
    base = ' FROM works w WHERE ' + ' AND '.join(clauses)
    return base, args


def works(db, maker, *, q='', year=None, series=None, prefix='', actor=None,
          page=1, favorites=False):
    with collection(db, maker) as (con, tenant, codes):
        base, args = matching_works(con, codes, q=q, year=year, series=series, prefix=prefix,
                                    actor=actor, favorites=favorites)
        total = con.execute('SELECT COUNT(*)' + base, args).fetchone()[0]
        pages = max(1, (total+PAGE_SIZE-1)//PAGE_SIZE)
        page = min(page, pages)
        rows = con.execute("""
            SELECT w.code,w.catalog_code,w.title,w.title_zh,w.title_ja,w.series,
                   w.release_date,w.favorite
        """ + base + ' ORDER BY w.release_date DESC,w.code LIMIT ? OFFSET ?',
                           [*args, PAGE_SIZE, (page-1)*PAGE_SIZE]).fetchall()
        translated = labels(con, [r['series'] for r in rows if r['series']])
        items = []
        for row in rows:
            item = dict(row)
            item['series_zh'] = translated.get(item['series'], '')
            item['cover'] = '/api/works/' + quote(item['code'], safe='') + '/image?local_only=true'
            items.append(item)
        return dict(id=tenant['id'], items=items, total=total, page=page, pages=pages)


def portrait_url(db, person, key):
    if not re.fullmatch('[a-f0-9]{64}', key or ''):
        return ''
    if not (db.data_dir/'images'/(key+'.img')).is_file():
        return ''
    return f'/api/studio/actors/{person}/avatar?v={key}'


def actors(db, maker, *, q='', year=None, series=None, prefix='', page=1):
    # A filter selects a set of works before counting the credits. Identity
    # aliases only help find existing identities. They never join two people.
    with collection(db, maker) as (con, tenant, codes):
        selection, args = matching_works(con, codes, year=year, series=series, prefix=prefix)
        base = """
            WITH credits AS (
                SELECT iw.actor_id, COUNT(DISTINCT iw.code) AS count
                FROM identity_works iw
                WHERE iw.code IN (SELECT w.code """ + selection + """)
                GROUP BY iw.actor_id
            ), cast AS (
                SELECT a.id,c.count,
                       COALESCE(NULLIF(fd.name,''),NULLIF(a.custom_name,''),NULLIF(a.name_zh,''),
                                NULLIF(ap.stage_name,''),a.name) AS name,
                       COALESCE(NULLIF(a.name_ja,''),NULLIF(ap.stage_name,''),a.name) AS original,
                       photo.avatar_key
                FROM credits c JOIN actors a ON a.id=c.actor_id
                LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id
                LEFT JOIN actor_profiles ap ON ap.actor_id=a.id
                LEFT JOIN actor_profiles photo ON photo.actor_id=COALESCE(fd.portrait_id,a.id)
                WHERE a.deleted_at IS NULL
            ) SELECT * FROM cast
        """
        if q.strip():
            base += """
                WHERE instr(lower(name), lower(?)) OR id IN (
                    SELECT actor_id FROM identity_names
                    WHERE instr(lower(name),lower(?)) OR instr(lower(name_ja),lower(?))
                       OR instr(lower(name_zh),lower(?)) OR instr(lower(custom_name),lower(?))
                       OR instr(lower(stage_name),lower(?)) OR instr(lower(alias),lower(?))
                )
            """
            args.extend([q.strip()]*7)
        total = con.execute('SELECT COUNT(*) FROM ('+base+')', args).fetchone()[0]
        pages = max(1, (total+PORTRAIT_PAGE-1)//PORTRAIT_PAGE)
        page = min(page, pages)
        rows = con.execute(base+' ORDER BY count DESC,id LIMIT ? OFFSET ?',
                           [*args, PORTRAIT_PAGE, (page-1)*PORTRAIT_PAGE])
        items = []
        for row in rows:
            item = dict(row)
            item['avatar'] = portrait_url(db, item['id'], item.pop('avatar_key'))
            items.append(item)
        return dict(id=tenant['id'], items=items, total=total, page=page, pages=pages)

