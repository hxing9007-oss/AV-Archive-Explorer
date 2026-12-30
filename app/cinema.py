"""Cinema discovery and file-level history on top of the existing library."""
import json
import hashlib
import posixpath
from collections import Counter, defaultdict
from datetime import date as CalendarDate
from itertools import combinations
from math import log1p, sqrt
from unicodedata import normalize
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Literal

from .config import ROOT
from .cinema_mappings import install_mapping_routes
from . import actor_identity
from .database import now
from .openlist_video import CloudProgress, local_request
from .synopsis_text import clean, language
from .video import code_key


PLAYABLE = """SELECT code FROM openlist_videos
              UNION SELECT code FROM openlist_scan_files WHERE available=1 AND code IS NOT NULL"""
ACTOR_NAME = "COALESCE(fd.name,NULLIF(a.custom_name,''),NULLIF(p.stage_name,''),NULLIF(a.name_zh,''),a.name)"
ACTOR_VISIBLE = "COALESCE(a.deleted_at,'')='' AND NOT EXISTS(SELECT 1 FROM actor_fusions f WHERE f.member_id=a.id)"
ACTOR_PROFILES = """FROM actors a LEFT JOIN actor_profiles p ON p.actor_id=a.id
    LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id LEFT JOIN actor_profiles portrait ON portrait.actor_id=fd.portrait_id"""
ACTOR_AVATAR = "CASE WHEN fd.portrait_id IS NOT NULL THEN COALESCE(portrait.avatar_key,'') ELSE COALESCE(p.avatar_key,'') END"
ACTOR_FIELDS = f"""a.id, {ACTOR_NAME} AS name, ({ACTOR_AVATAR})<>'' AS has_avatar,
                   ({ACTOR_AVATAR}) AS avatar_revision,
                   COALESCE(t.total,0) AS playable_count"""
ACTOR_JOIN = f"""{ACTOR_PROFILES}
                LEFT JOIN (SELECT aw.actor_id, COUNT(*) AS total FROM identity_works aw
                           JOIN ({PLAYABLE}) v ON v.code=aw.code GROUP BY aw.actor_id) t ON t.actor_id=a.id"""
SHELF = 'cinema-actor-shelf'
UNIVERSE_LAYOUT = 'cinema-universe-layout-3'
Parking = Literal['edge','free']
Program = Literal['recent','unwatched','rated','random']
SERIES_WORKS = """SELECT code,series FROM works WHERE TRIM(series)<>''
                  UNION SELECT code,series FROM work_sources WHERE TRIM(series)<>''"""


class Shelf(BaseModel):
    actor_ids: list[int]


class UniverseCoordinates(BaseModel):
    x:float=Field(ge=-1_000_000,le=1_000_000)
    y:float=Field(ge=-1_000_000,le=1_000_000)
    z:float=Field(ge=-1_000_000,le=1_000_000)


class UniversePosition(UniverseCoordinates):
    id:int


class UniverseCenter(UniverseCoordinates):
    key:str=Field(max_length=80)
    count:int=Field(ge=1)
    radius:float=Field(gt=0,le=10000)


class UniverseLayout(BaseModel):
    key:str=Field(pattern=r'^[a-f0-9]{64}$')
    positions:list[UniversePosition]=Field(max_length=5000)
    centers:list[UniverseCenter]=Field(max_length=128)


class CinemaProgress(CloudProgress):
    completed: bool = False


def install_schema(db, backup):
    with db.maintenance_lock, db.connect() as con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cinema_playback'").fetchone():
            return
        backup('before-cinema-v1')
        con.execute("""CREATE TABLE IF NOT EXISTS cinema_playback (
            code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,
            binding TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            played_at TEXT NOT NULL,
            PRIMARY KEY(code,binding))""")


def like(value):
    return '%' + value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


def actor_matches(q):
    if not q:
        return '', []
    fields = ('n.name','n.name_zh','n.name_ja','n.custom_name','n.stage_name','n.alias')
    checks = ' OR '.join(f"{field} LIKE ? ESCAPE '\\'" for field in fields)
    return f" AND ({ACTOR_NAME} LIKE ? ESCAPE '\\' OR EXISTS(SELECT 1 FROM identity_names n WHERE n.actor_id=a.id AND ({checks})))", [like(q)] * 7


def saved_ids(con):
    return list(dict.fromkeys(actor_identity.primary(con,value) for value in stored_shelf(con)))


def stored_shelf(con):
    row = con.execute('SELECT value FROM studio_settings WHERE key=?', (SHELF,)).fetchone()
    return json.loads(row[0]) if row else []


def shelf_actors(con, actor_ids):
    actor_ids=list(dict.fromkeys(actor_identity.primary(con,value) for value in actor_ids))
    return [dict(row) for row in con.execute(
        f"""SELECT {ACTOR_FIELDS} {ACTOR_JOIN}
            JOIN json_each(?) selected ON selected.value=a.id
            WHERE {ACTOR_VISIBLE} ORDER BY CAST(selected.key AS INTEGER)""",
        (json.dumps(actor_ids),))]


def shelf_projection(con,actors,db):
    if not actors:
        return []
    from .cinema_mappings import read_prefix
    from .manufacturer_regions import MakerLookup, ManufacturerRegions, latin_name, maker_display
    from .studio_common import StudioError

    try:
        makers,_=ManufacturerRegions(db).snapshot()
    except (OSError,StudioError):
        makers={}
    lookup=MakerLookup(makers)
    ids=json.dumps([actor['id'] for actor in actors])
    rows=con.execute(f'''WITH ranked AS (
      SELECT iw.actor_id,w.code,w.studio,ROW_NUMBER() OVER(PARTITION BY iw.actor_id
        ORDER BY (w.large_cover_url<>'' OR w.cover_url<>'') DESC,(v.code IS NOT NULL) DESC,w.release_date DESC,w.code) AS rank
      FROM identity_works iw JOIN works w ON w.code=iw.code LEFT JOIN ({PLAYABLE}) v ON v.code=w.code
      WHERE iw.actor_id IN (SELECT value FROM json_each(?))
    ) SELECT actor_id,code,studio FROM ranked WHERE rank=1''',(ids,)).fetchall()
    missing=[actor for actor,code,studio in rows if not studio and lookup.find('',read_prefix(code)) is None]
    fallback={}
    if missing:
        fallback=dict(con.execute('''WITH ranked AS (
          SELECT iw.actor_id,w.studio,ROW_NUMBER() OVER(PARTITION BY iw.actor_id
            ORDER BY COUNT(*) DESC,MAX(w.release_date) DESC,w.studio) AS rank
          FROM identity_works iw JOIN works w ON w.code=iw.code
          WHERE iw.actor_id IN (SELECT value FROM json_each(?)) AND TRIM(w.studio)<>''
          GROUP BY iw.actor_id,w.studio
        ) SELECT actor_id,studio FROM ranked WHERE rank=1''',(json.dumps(missing),)))
    featured={}
    for actor,code,studio in rows:
        prefix=read_prefix(code)
        original=studio or fallback.get(actor,'')
        matched=lookup.find(original,prefix)
        display=maker_display(makers[matched]) if matched is not None else latin_name(original)
        if not display and original:
            display=f'Studio · {prefix}' if studio and prefix else 'Studio'
        featured[actor]={'code':code,'studio':studio,'studio_display':display,'studio_original':original}
    return [{**actor,'featured':featured.get(actor['id'])} for actor in actors]


def universe_pairs(entries):
    ranked=sorted(entries,key=lambda row:(row[1],row[0]))
    for index,(a,_) in enumerate(ranked):
        # Limit the neighborhood of extremely common prefixes and labels.
        nearby=ranked[index+1:] if len(ranked)<=160 else ranked[index+1:index+13]
        for b,_ in nearby:
            yield min(a,b),max(a,b)


def relationship_insights(con, db, left, right):
    """Explain the same fused work associations and maker lookup used by the layout."""
    from .cinema_mappings import read_prefix
    from .manufacturer_regions import MakerLookup, ManufacturerRegions, latin_name, maker_display
    from .studio_common import StudioError

    ids = [actor_identity.primary(con, actor) for actor in (left, right)]
    if ids[0] == ids[1]:
        raise HTTPException(422, '请选择两个不同的演员身份')
    args = tuple(ids)
    names = dict(con.execute(f"""SELECT a.id,{ACTOR_NAME} {ACTOR_PROFILES}
        WHERE a.id IN (?,?) AND {ACTOR_VISIBLE}""", args))
    if len(names) != 2:
        raise HTTPException(404, '其中一位演员已不在当前资料库')
    service = ManufacturerRegions(db)
    try:
        makers, overrides = service.snapshot()
        assignments, regions = service.groups(makers, overrides)
        warning = '' if makers else '当前没有可读取的 R18 厂商映射'
    except (OSError, StudioError):
        makers, assignments, regions = {}, {}, {}
        overrides = {'assignments':{}}
        warning = '当前无法读取 R18 厂商映射'
    lookup = MakerLookup(makers)
    totals = Counter()
    maker_counts, prefix_counts = defaultdict(Counter), defaultdict(Counter)
    names_by_maker, work_titles = {}, {}
    work_sets = defaultdict(set)
    unresolved = Counter()
    for actor, code, prefix, studio, title in con.execute("""SELECT iw.actor_id,iw.code,code_prefix(iw.code),w.studio,
        COALESCE(NULLIF(w.title_zh,''),w.title) FROM identity_works iw JOIN works w ON w.code=iw.code
        WHERE iw.actor_id IN (?,?) ORDER BY iw.code""", args):
        if code in work_sets[actor]:
            continue
        work_sets[actor].add(code)
        work_titles[code] = title
        totals[actor] += 1
        if prefix and prefix != '其他':
            prefix_counts[actor][prefix] += 1
        mid = lookup.find(studio or '', read_prefix(code))
        if mid is not None:
            manufacturer = str(mid)
            names_by_maker[manufacturer] = maker_display(makers[mid])
        elif (name := latin_name(studio)):
            manufacturer = 'local:'+name.casefold()
            names_by_maker.setdefault(manufacturer,name)
        else:
            unresolved[actor] += 1
            continue
        maker_counts[actor][manufacturer] += 1

    def shared(counts, labels):
        a,b = (counts[actor] for actor in ids)
        return [{'name':labels.get(key,key),'counts':[a[key],b[key]]}
                for key in sorted(a.keys() & b.keys(),key=lambda key:(-min(a[key],b[key]),key))]

    def profile(actor):
        result = []
        for key,count in maker_counts[actor].most_common():
            region = regions.get(assignments.get(int(key))) if key.isdecimal() else None
            result.append({'name':names_by_maker[key],'count':count,
                           'region':region['name'] if region else '',
                           'manual':key in overrides['assignments'] or bool(region and region['custom_name'])})
        return {'id':actor,'name':names[actor],'total':totals[actor],'unresolved':unresolved[actor],
                'makers':result,'prefixes':prefix_counts[actor].most_common()}

    codes = sorted(work_sets[ids[0]] & work_sets[ids[1]])
    return {'actors':[profile(actor) for actor in ids],'makers':shared(maker_counts,names_by_maker),
            'prefixes':shared(prefix_counts,{}),'shared_count':len(codes),
            'works':[{'code':code,'title':work_titles[code],'detail':'/works/'+quote(code,safe='')} for code in codes[:100]],
            'warning':warning}


def universe_edges(con, ids, prefix_weights=None, *, affiliation=None, region_links=None):
    """Keep exact co-credits, prefix affinities and cross-prefix label evidence distinct."""
    profiles, casts, distribution = defaultdict(Counter), defaultdict(list), Counter()
    labels=defaultdict(lambda:defaultdict(Counter))
    totals=Counter()
    for actor,code,prefix,studio,publisher in con.execute(
        """SELECT iw.actor_id,iw.code,code_prefix(iw.code),w.studio,w.publisher
           FROM identity_works iw JOIN works w ON w.code=iw.code"""
    ):
        if actor not in ids:
            continue
        casts[code].append(actor)
        totals[actor]+=1
        if prefix and prefix != '其他':
            profiles[actor][prefix]+=1
            maker,label=(''.join(normalize('NFKC',value or '').casefold().split()) for value in (studio,publisher))
            # A shared named label is stronger evidence than a shared studio alone.
            if len(maker)>1 and len(label)>1 and maker!=label:
                labels[maker,label][actor][prefix]+=1
    for counts in profiles.values():
        distribution.update(counts.keys())
    details=defaultdict(list)
    vectors={};weights={}
    rarity={prefix:1/(1+log1p(8*count/max(1,len(ids)))) for prefix,count in distribution.items()}
    for actor, counts in profiles.items():
        total=sum(counts.values())
        weights[actor]={prefix:(count/total)*rarity[prefix] for prefix,count in counts.items()}
        vector={prefix:sqrt(value) for prefix,value in weights[actor].items()}
        norm=sqrt(sum(value*value for value in vector.values()))
        vectors[actor]={prefix:value/norm for prefix,value in vector.items()}
        if prefix_weights is not None:
            prefix_weights[actor]=[(p,round(w,5)) for p,w in sorted(weights[actor].items(),key=lambda item:(-item[1],item[0]))[:16]]
        for prefix,value in vectors[actor].items():details[prefix].append((actor,value))
    candidates={pair for entries in details.values() for pair in universe_pairs(entries)}
    family={}
    for actors in labels.values():
        portions=[(actor,count/totals[actor]) for actor,prefixes in actors.items()
                  if (count:=sum(prefixes.values()))>=2]
        rarity_factor=1/(1+log1p(8*len(portions)/max(1,len(ids))))
        shares=dict(portions)
        for a,b in universe_pairs(portions):
            if actors[a].keys()==actors[b].keys():
                continue
            overlap=sqrt(shares[a]*shares[b])
            if overlap>=.12:
                score=.45+.40*sqrt(overlap)*rarity_factor
                family[a,b]=max(family.get((a,b),0),score)
    shared=Counter(pair for cast in casts.values() for pair in combinations(sorted(cast),2))
    if affiliation and region_links is not None:
        region_links.extend(region_coacting(affiliation,shared))
    rankings=defaultdict(list)
    affinities=defaultdict(list)
    for a,b in candidates | shared.keys() | family.keys():
        left,right=vectors.get(a,{}),vectors.get(b,{})
        if len(left)>len(right):left,right=right,left
        shared_prefix=left.keys() & right.keys()
        cosine=min(1,sum(left[p]*right[p] for p in shared_prefix))
        weighted_overlap=sum(min(weights[a][p],weights[b][p]) for p in shared_prefix)
        overlap=weighted_overlap/max(sum(weights.get(a,{}).values()),sum(weights.get(b,{}).values()),1e-9)
        jaccard=len(shared_prefix)/max(1,len(left.keys()|right.keys()))
        similarity=.60*cosine+.30*overlap+.10*jaccard
        common=shared[a,b]
        prefix_strength=max((
            .50+.43*sqrt(min(profiles[a][p]/totals[a],profiles[b][p]/totals[b]))*rarity[p]
            for p in shared_prefix if min(profiles[a][p],profiles[b][p])>=2
        ),default=0)
        label_strength=family.get((a,b),0)
        if not common and similarity<.27 and not max(prefix_strength,label_strength):
            continue
        # A single real shared work outweighs perfect prefix similarity.
        link={'a':a,'b':b,'shared':common,'similarity':round(similarity,3),
              'prefix_affinity':round(prefix_strength,3),'label_affinity':round(label_strength,3)}
        if common or similarity>=.27:
            order=(-bool(common),-common,-similarity,a,b)
            rankings[a].append((order,link))
            rankings[b].append((order,link))
        if not common:
            for kind,strength in [('prefix',prefix_strength),('label',label_strength)]:
                if strength:
                    affinities[a,kind].append((-strength,a,b,link))
                    affinities[b,kind].append((-strength,a,b,link))
    kept={}
    for rows in rankings.values():
        for _,link in sorted(rows,key=lambda item:item[0])[:4]:
            kept[link['a'],link['b']]=link
    for rows in affinities.values():
        for _,a,b,link in sorted(rows)[:2]:
            kept[a,b]=link
    return [kept[key] for key in sorted(kept)]


def region_coacting(affiliation, co_credits):
    home={}
    for actor, profile in affiliation.items():
        leading=next(iter(profile['regions']),None)
        if leading and leading['count']>=2 and leading['count']*5>=profile['total']*3:
            home[actor]=leading['id']
    pairs=Counter()
    for (a,b),count in co_credits.items():
        left,right=home.get(a),home.get(b)
        if left and right and left!=right:
            pairs[tuple(sorted((left,right)))]+=count
    return [{'a':a,'b':b,'shared':count} for (a,b),count in sorted(pairs.items())]


def available_state(con, codes):
    if not codes:
        return {}
    rows = con.execute("""WITH ids AS (SELECT value FROM json_each(?)),
        sources AS (
            SELECT v.code,v.binding,v.position,v.duration,0 AS priority FROM openlist_videos v JOIN ids ON ids.value=v.code
            UNION ALL
            SELECT f.code,f.id,f.position,f.duration,f.rowid+1 FROM openlist_scan_files f JOIN ids ON ids.value=f.code
            WHERE f.available=1 AND NOT EXISTS(SELECT 1 FROM openlist_videos v WHERE v.code=f.code AND v.path=f.path)
        ), preferred AS (
            SELECT v.*, (COALESCE(h.completed,0) AND v.position=0) AS completed,
                   ROW_NUMBER() OVER(PARTITION BY v.code ORDER BY h.played_at DESC,v.priority,v.binding) AS rank
            FROM sources v LEFT JOIN cinema_playback h ON h.code=v.code AND h.binding=v.binding
        ) SELECT code,binding,position,duration,completed FROM preferred WHERE rank=1""", (json.dumps(codes),))
    return {row['code']:dict(row) for row in rows}


def cinema_cast(con, codes):
    cast=defaultdict(list)
    for row in con.execute(f"""SELECT iw.code,a.id,{ACTOR_NAME} AS name,({ACTOR_AVATAR})<>'' AS has_avatar,
                        ({ACTOR_AVATAR}) AS avatar_revision {ACTOR_PROFILES}
                        JOIN identity_works iw ON iw.actor_id=a.id
                        WHERE {ACTOR_VISIBLE} AND iw.code IN (SELECT value FROM json_each(?)) ORDER BY a.id""",
                           (json.dumps(codes),)):
        item=dict(row)
        cast[item.pop('code')].append(item)
    return cast


def screening_items(con, rows):
    items=[dict(row) for row in rows]
    videos=available_state(con,[item['code'] for item in items])
    for item in items:
        item['video']=videos.get(item['code'])
        item['preference']={'favorite':bool(item.pop('favorite')),'rating':item.pop('rating')}
    return items


def time_capsule_items(con, today):
    ordinal = today.toordinal()
    offsets = {CalendarDate.fromordinal(day).strftime('%m-%d'): abs(day-ordinal)
               for day in range(max(1, ordinal-3), min(CalendarDate.max.toordinal(), ordinal+3)+1)}
    rows = con.execute(f"""WITH nearby AS (SELECT key,value FROM json_each(?)),
        candidates AS (
            SELECT w.code,w.title,w.title_zh,w.title_ja,substr(w.release_date,1,10) AS release_date,
                   w.studio,COALESCE(NULLIF(TRIM(w.publisher),''),w.studio) AS label,
                   w.favorite,p.rating,n.value AS distance,
                   (p.watch_state='watched' OR COALESCE(p.watched_at,'')<>'' OR EXISTS(
                       SELECT 1 FROM cinema_playback h WHERE h.code=w.code AND h.completed=1)) AS watched,
                   EXISTS(SELECT 1 FROM work_images i WHERE i.code=w.code AND i.kind IN ('cover','large')
                       AND i.status='complete' AND i.cache_key<>'') AS has_cached_cover,
                   CASE WHEN n.value=0 THEN 'exact_day' WHEN n.value IS NOT NULL THEN 'nearby_day'
                        ELSE 'same_month' END AS match_kind
            FROM works w LEFT JOIN nearby n ON n.key=substr(w.release_date,6,5)
            LEFT JOIN work_preferences p ON p.code=w.code
            WHERE length(w.release_date)>=10 AND substr(w.release_date,1,4) BETWEEN '0001' AND ?
              AND date(substr(w.release_date,1,10),'+0 days')=substr(w.release_date,1,10)
              AND (n.value IS NOT NULL OR substr(w.release_date,6,2)=?)
        ), preferred_actors AS (
            SELECT value AS id FROM json_each(?)
            UNION SELECT m.actor_id FROM actor_identity_map m
                  JOIN actor_profiles p ON p.actor_id=m.member_id WHERE p.followed=1
        ), ranked AS (
        SELECT c.*,COUNT(*) OVER(PARTITION BY c.match_kind) AS match_count,
        ROW_NUMBER() OVER(PARTITION BY c.match_kind
          ORDER BY c.distance,
            EXISTS(SELECT 1 FROM identity_works iw JOIN actors a ON a.id=iw.actor_id
                JOIN preferred_actors pa ON pa.id=a.id WHERE iw.code=c.code AND {ACTOR_VISIBLE}) DESC,
            (c.favorite=1 OR COALESCE(c.rating,0)>=8) DESC,c.favorite DESC,
            CASE WHEN c.rating>=8 THEN c.rating ELSE 0 END DESC,
            EXISTS(SELECT 1 FROM ({PLAYABLE}) v WHERE v.code=c.code) DESC,
            c.has_cached_cover DESC,
            c.release_date DESC,c.code) AS rank
        FROM candidates c)
        SELECT * FROM ranked WHERE rank<=CASE match_kind WHEN 'exact_day' THEN 48 WHEN 'nearby_day' THEN 6 ELSE 12 END
        ORDER BY CASE match_kind WHEN 'exact_day' THEN 0 WHEN 'nearby_day' THEN 1 ELSE 2 END,rank""",
        (json.dumps(offsets), f'{today.year-1:04}', f'{today.month:02}', json.dumps(saved_ids(con)))).fetchall()
    if not rows:
        return {'items': [], 'exact': [], 'history': [], 'exact_count': 0, 'history_count': 0}
    items = screening_items(con, rows)
    codes = [item['code'] for item in items]
    encoded = json.dumps(codes)
    cast = cinema_cast(con, codes)
    summaries = {row['code']: row for row in con.execute("""SELECT code,summary_zh,summary_ja,summary_original,description
        FROM works WHERE code IN (SELECT value FROM json_each(?))""", (encoded,))}
    samples = defaultdict(list)
    for row in con.execute("""WITH previews AS (
            SELECT code,position,width,height,sha256,ROW_NUMBER() OVER(PARTITION BY code ORDER BY position) AS rank
            FROM work_samples WHERE state='complete' AND cache_name<>''
              AND code IN (SELECT value FROM json_each(?)))
        SELECT * FROM previews WHERE rank<=3 ORDER BY code,position""", (encoded,)):
        path = '/api/library/works/' + quote(row['code'], safe='') + '/samples/' + str(row['position'])
        samples[row['code']].append({'index': row['position'], 'width': row['width'], 'height': row['height'],
                                     'image_url': path + '?local_only=true&v=' + row['sha256'][:12]})
    exact, history = [], []
    counts = {}
    for item in items:
        item.pop('distance')
        item.pop('rank')
        counts[item['match_kind']] = item.pop('match_count')
        item['watched'] = bool(item['watched'])
        item['has_cached_cover'] = bool(item['has_cached_cover'])
        item['years_ago'] = today.year - int(item['release_date'][:4])
        item['playable'] = item['video'] is not None
        item['actors'] = cast[item['code']]
        item['cover_url'] = '/api/works/' + quote(item['code'], safe='') + '/image?local_only=true'
        source = summaries[item['code']]
        raw = clean(source['summary_original'] or source['description'])
        lang = language(raw) if raw else ''
        for key, kind in (('summary_zh','zh'), ('summary_ja','ja')):
            excerpt = ' '.join(clean(source[key] or (raw if lang == kind else '')).split())
            item[key] = excerpt[:220].rstrip()+'…' if len(excerpt)>220 else excerpt
        item['samples'] = samples[item['code']]
        if item['match_kind']=='exact_day':
            exact.append(item)
        else:
            history.append(item)
    primary = exact or history
    legacy = [item for item in primary[:6] if item['match_kind']==primary[0]['match_kind']]
    return {'items': legacy, 'exact': exact, 'history': history,
            'exact_count': counts.get('exact_day',0),
            'history_count': counts.get('nearby_day',0)+counts.get('same_month',0)}


def install_routes(app):
    api = APIRouter(prefix='/api/studio/cinema', dependencies=[Depends(local_request)])
    install_mapping_routes(api,app)

    @app.get('/center/cinema', include_in_schema=False)
    def cinema_page():
        return FileResponse(ROOT/'templates/cinema.html', headers={'Cache-Control':'no-store'})

    @app.get('/center/epoch', include_in_schema=False)
    def epoch_page():
        return FileResponse(ROOT/'templates/epoch.html', headers={'Cache-Control':'no-store'})

    @app.get('/center/epoch/sky', include_in_schema=False)
    def sky_page():
        return FileResponse(ROOT/'templates/epoch-sky.html', headers={'Cache-Control':'no-store'})

    @api.get('/actors')
    def performer_grid(q:str=Query('',max_length=100), kind:Literal['all','playable','empty']='all',
                       sort:Literal['name','playable','recent']='name', page:int=Query(1,ge=1,le=100000),
                       outside_shelf:bool=False,year:str=Query('',pattern=r'^(?:\d{4})?$'),
                       min_works:str=Query('',pattern=r'^\d{0,6}$'),
                       favorite:Literal['','yes','no']='',watched:Literal['','yes','no']='',
                       region:str=Query('',max_length=80),maker:str=Query('',max_length=160),
                       page_size:int=Query(30,ge=1,le=5000)):
        match, params = actor_matches(q.strip())
        availability = {'all':'', 'playable':' AND t.total>0', 'empty':' AND COALESCE(t.total,0)=0'}[kind]
        order = {'name':'name COLLATE NOCASE,a.id', 'playable':'playable_count DESC,name COLLATE NOCASE,a.id',
                 'recent':'a.created_at DESC,a.id DESC'}[sort]
        where = ' WHERE '+ACTOR_VISIBLE+availability+match
        with app.state.db.connect() as con:
            if year:
                where+=' AND EXISTS(SELECT 1 FROM identity_works iw JOIN works w ON w.code=iw.code WHERE iw.actor_id=a.id AND substr(w.release_date,1,4)=?)'
                params=[*params,year]
            if min_works:
                where+=' AND (SELECT COUNT(*) FROM identity_works iw WHERE iw.actor_id=a.id)>=?'
                params=[*params,int(min_works)]
            if favorite:where+=' AND COALESCE(p.favorite,0)='+('1' if favorite=='yes' else '0')
            if watched:
                where+=' AND '+('NOT ' if watched=='no' else '')+'''EXISTS(SELECT 1 FROM identity_works iw
                    LEFT JOIN work_preferences p ON p.code=iw.code WHERE iw.actor_id=a.id
                    AND (p.watch_state='watched' OR COALESCE(p.watched_at,'')<>'' OR EXISTS(
                    SELECT 1 FROM cinema_playback h WHERE h.code=iw.code AND h.completed=1)))'''
            if maker:
                where+=' AND EXISTS(SELECT 1 FROM identity_works iw JOIN works w ON w.code=iw.code WHERE iw.actor_id=a.id AND TRIM(w.studio)=? COLLATE NOCASE)'
                params=[*params,maker.strip()]
            if region:
                from .manufacturer_regions import ManufacturerRegions
                from .studio_common import StudioError
                ids={row[0] for row in con.execute(f'SELECT a.id {ACTOR_JOIN}{where}',params)}
                try:profiles,_=ManufacturerRegions(app.state.db).layout_profiles(con,ids)
                except StudioError as error:raise HTTPException(error.status,str(error)) from None
                selected=[actor for actor,weights in profiles.items() if any(key.startswith(region+'/') for key,_ in weights)]
                where+=' AND a.id IN (SELECT value FROM json_each(?))'
                params=[*params,json.dumps(selected)]
            if outside_shelf:
                excluded = saved_ids(con)
                if excluded:
                    where += " AND a.id NOT IN (" + ",".join("?" for _ in excluded) + ")"
                    params = [*params, *excluded]
            total = con.execute('SELECT COUNT(*) '+ACTOR_JOIN+where, params).fetchone()[0]
            if outside_shelf:
                page = min(page, max(1, (total + page_size-1) // page_size))
            rows = con.execute(f'SELECT {ACTOR_FIELDS} {ACTOR_JOIN}{where} ORDER BY {order} LIMIT ? OFFSET ?',
                               [*params,page_size,(page-1)*page_size])
            return {'items':[dict(row) for row in rows], 'page':page, 'page_size':page_size,'total':total}

    @api.get('/shelf')
    def get_shelf():
        with app.state.db.connect() as con:
            return shelf_projection(con,shelf_actors(con,saved_ids(con)),app.state.db)

    @api.put('/shelf')
    def put_shelf(data:Shelf):
        requested = list(dict.fromkeys(data.actor_ids))
        with app.state.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            rows = shelf_actors(con, requested)
            previous=defaultdict(list)
            for value in stored_shelf(con):previous[actor_identity.primary(con,value)].append(value)
            stored=[value for row in rows for value in previous.get(row['id'],[row['id']])]
            con.execute("""INSERT INTO studio_settings(key,value) VALUES(?,?)
                           ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                        (SHELF,json.dumps(stored)))
            return shelf_projection(con,rows,app.state.db)

    @api.get('/actors/{actor_id}/recommendations')
    def recommended_actors(actor_id:int):
        with app.state.db.connect() as con:
            root=actor_identity.primary(con,actor_id)
            ids={row[0] for row in con.execute(f'SELECT a.id FROM actors a WHERE {ACTOR_VISIBLE}')}
            if root not in ids:raise HTTPException(404,'演员不存在')
            edges=[edge for edge in universe_edges(con,ids) if root in (edge['a'],edge['b'])]
            def peer(edge):return edge['b'] if edge['a']==root else edge['a']
            tastes={row[0]:row[1] for row in con.execute("""SELECT iw.actor_id,
                SUM(w.favorite)+COALESCE(AVG(p.rating),0)/2 FROM identity_works iw
                JOIN works w ON w.code=iw.code LEFT JOIN work_preferences p ON p.code=w.code
                WHERE iw.actor_id IN (SELECT value FROM json_each(?)) GROUP BY iw.actor_id""",
                (json.dumps([peer(edge) for edge in edges]),))}
            edges.sort(key=lambda edge:(-edge['shared'], -bool(edge['label_affinity']),
                                         -tastes.get(peer(edge),0),-edge['label_affinity'],
                                         -max(edge['prefix_affinity'],edge['similarity']),peer(edge)))
            evidence={edge['b'] if edge['a']==root else edge['a']:edge for edge in edges[:16]}
            rows=shelf_actors(con,list(evidence))
            for actor in rows:
                edge=evidence[actor['id']]
                actor['reason']=(f"共演 {edge['shared']} 部" if edge['shared'] else
                                 '有共同厂牌记录' if edge['label_affinity'] else '作品番号分布相近')
            return {'items':rows}

    @api.get('/shelf/preset')
    def shelf_preset(theme:Literal['frequent','recent','region','rated']='frequent',region:str=Query('',max_length=80),
                     curation:bool=False):
        with app.state.db.connect() as con:
            if theme=='region':
                from .manufacturer_regions import ManufacturerRegions
                from .studio_common import StudioError

                ids={row[0] for row in con.execute(f'SELECT a.id FROM actors a WHERE {ACTOR_VISIBLE}')}
                try:profiles,regions=ManufacturerRegions(app.state.db).layout_profiles(con,ids)
                except StudioError as error:raise HTTPException(error.status,str(error)) from None
                shares=defaultdict(Counter)
                for actor,weights in profiles.items():
                    for key,weight in weights:
                        if '/' in key:shares[key.split('/',1)[0]][actor]+=weight
                options=sorted(regions.values(),key=lambda item:(-len(shares[item['id']]),item['name'],item['id']))
                selected=region or (options[0]['id'] if options else '')
                ranking=[actor for actor,_ in sorted(shares[selected].items(),key=lambda pair:(-pair[1],pair[0]))]
                if curation:
                    entries=shelf_actors(con,ranking)
                    ranking_index={actor:index for index,actor in enumerate(ranking)}
                    entries=sorted(entries,key=lambda row:(-bool(row['playable_count']),ranking_index[row['id']]))[:8]
                else:entries=shelf_actors(con,ranking[:8])
                return {'actors':entries,'regions':options,'region':selected}
            ordering={
                'frequent':('SUM(seen.is_played) DESC, SUM(w.favorite) DESC, MAX(seen.played_at) DESC',
                            'SUM(seen.is_played)>0 OR SUM(w.favorite)>0'),
                'recent':('MAX(w.first_seen_at) DESC, COUNT(*) DESC','COUNT(*)>0'),
                'rated':('AVG(p.rating) DESC, COUNT(p.rating) DESC','COUNT(p.rating)>0'),
            }
            order,eligible=ordering[theme]
            rows=con.execute(f'''WITH seen AS (
                    SELECT code,1 AS is_played,MAX(played_at) AS played_at FROM cinema_playback GROUP BY code
                ) SELECT a.id FROM actors a JOIN identity_works iw ON iw.actor_id=a.id
                  JOIN works w ON w.code=iw.code LEFT JOIN work_preferences p ON p.code=w.code
                  LEFT JOIN seen ON seen.code=w.code WHERE {ACTOR_VISIBLE}
                  GROUP BY a.id HAVING {eligible} ORDER BY {order}, a.id LIMIT 8''')
            ranking=[row[0] for row in rows]
            return {'actors':shelf_actors(con,ranking),'regions':[],'region':''}

    @api.get('/actors/{actor_id}/timeline')
    def timeline(actor_id:int):
        result = app.state.actor_center.timeline(actor_id)
        codes=[item['code'] for item in result['items']]
        with app.state.db.connect() as con:
            history = available_state(con,codes)
            cast = cinema_cast(con,codes)
            root = actor_identity.primary(con,actor_id)
            preferences={row['code']:dict(row) for row in con.execute('''SELECT w.code,w.favorite,p.rating,p.watch_state,p.watched_at
                FROM works w LEFT JOIN work_preferences p ON p.code=w.code
                WHERE w.code IN (SELECT value FROM json_each(?))''',(json.dumps(codes),))}
        for item in result['items']:
            item['video'] = history.get(item['code'])
            item['preference']=preferences.get(item['code'],{})
            item['coactors']=[actor for actor in cast[item['code']] if actor['id']!=root]
        return result

    @api.get('/universe')
    def universe(parking:Parking='edge'):
        from .manufacturer_regions import ManufacturerRegions
        from .studio_common import StudioError

        # The distant view needs only the actor directory, with no work details or covers.
        with app.state.db.connect() as con:
            favorites = set(saved_ids(con))
            rows = con.execute(f"""SELECT a.id,{ACTOR_NAME} AS name,({ACTOR_AVATAR})<>'' AS has_avatar,({ACTOR_AVATAR}) AS avatar_revision,
                (SELECT COUNT(*) FROM identity_works aw WHERE aw.actor_id=a.id) AS work_count,
                COALESCE(p.favorite,0) AS favorite,COALESCE(t.total,0) AS playable_count
                {ACTOR_JOIN} WHERE {ACTOR_VISIBLE} ORDER BY a.id""")
            actors=[{**dict(row),'shelf':row['id'] in favorites} for row in rows]
            names=defaultdict(set)
            for row in con.execute('SELECT * FROM identity_names'):
                names[row['actor_id']].update(value for value in tuple(row)[1:] if value)
            for actor in actors:actor['aliases']=sorted(names[actor['id']]-{actor['name']})
            prefix_weights={}
            ids={row['id'] for row in actors}
            affiliation,activity={},{}
            try:
                regional,regions=ManufacturerRegions(app.state.db).layout_profiles(con,ids,affiliation,activity)
                region_warning=''
            except (StudioError,OSError):
                regional,regions={},{}
                region_warning='厂商星域暂时无法读取，已使用番号布局'
            region_edges=[]
            edges=universe_edges(con,ids,prefix_weights,affiliation=affiliation,region_links=region_edges)
            for actor in actors:
                actor['prefix_weights']=prefix_weights.get(actor['id'],[])
                if actor['id'] in regional:actor['layout_weights']=regional[actor['id']]
                actor['affiliation']=affiliation.get(actor['id']) or {'total':actor['work_count'],'unmatched':actor['work_count'],'regions':[],'primary':None}
                actor['active_year']=activity.get(actor['id'])
            signature=[5,parking,sorted(prefix_weights.items()),[row['id'] for row in actors],edges,
                       sorted(regional.items()),sorted(affiliation.items()),sorted(activity.items()),region_edges,
                       [(key,row['local_actor_count'],row['local_work_count']) for key,row in sorted(regions.items())]]
            key=hashlib.sha256(json.dumps(signature,
                                          sort_keys=True,separators=(',',':')).encode()).hexdigest()
            storage_key=UNIVERSE_LAYOUT if parking=='edge' else UNIVERSE_LAYOUT+'-free'
            previous=con.execute('SELECT value FROM studio_settings WHERE key=?',(storage_key,)).fetchone()
            return {'actors':actors,'edges':edges,'layout_key':key,'layout':json.loads(previous[0]) if previous else None,
                    'regions':regions,'region_edges':region_edges,'region_warning':region_warning}

    @api.put('/universe/layout')
    def save_universe_layout(layout:UniverseLayout,parking:Parking='edge'):
        if len({p.id for p in layout.positions})!=len(layout.positions):
            raise HTTPException(422,'布局包含重复演员')
        with app.state.db.connect() as con:
            con.execute('INSERT INTO studio_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                        (UNIVERSE_LAYOUT if parking=='edge' else UNIVERSE_LAYOUT+'-free',layout.model_dump_json()))
        return {'saved':True}

    @api.get('/universe/{actor_id}/relations')
    def universe_relations(actor_id:int):
        with app.state.db.connect() as con:
            actor_id=actor_identity.primary(con,actor_id)
            if not con.execute("SELECT 1 FROM actors WHERE id=? AND COALESCE(deleted_at,'')=''", (actor_id,)).fetchone():
                raise HTTPException(404,'演员不存在')
            rows = con.execute(f"""SELECT own.code,a.id,{ACTOR_NAME} AS name {ACTOR_PROFILES}
                JOIN identity_works other ON other.actor_id=a.id
                JOIN identity_works own ON other.code=own.code
                WHERE own.actor_id=? AND other.actor_id<>own.actor_id AND COALESCE(a.deleted_at,'')=''
                ORDER BY own.code,a.id""", (actor_id,))
            shared = {}
            for row in rows:
                shared.setdefault(row['code'], []).append({'id':row['id'],'name':row['name']})
            return {'shared':[{'code':code,'actors':actors} for code,actors in shared.items()]}

    @api.get('/universe/insights')
    def universe_insights(left: int = Query(ge=1), right: int = Query(ge=1)):
        with app.state.db.connect() as con:
            return relationship_insights(con, app.state.db, left, right)

    @api.get('/search')
    def search(q:str=Query('',max_length=100)):
        q = q.strip()
        if not q:
            return {'actors':[], 'works':[], 'regions':[], 'series':[]}
        match, params = actor_matches(q)
        key = code_key(q)
        expression = "UPPER(REPLACE(REPLACE(REPLACE(w.code,'-',''),'_',''),' ',''))"
        with app.state.db.connect() as con:
            actors = [dict(row) for row in con.execute(
                f"SELECT {ACTOR_FIELDS} {ACTOR_JOIN} WHERE {ACTOR_VISIBLE} {match} ORDER BY name LIMIT 12",params)]
            works = [dict(row) for row in con.execute(
                f"""SELECT w.code,COALESCE(NULLIF(w.title_zh,''),w.title) AS title,
                           v.code IS NOT NULL AS playable
                    FROM works w LEFT JOIN ({PLAYABLE}) v ON v.code=w.code
                    WHERE {expression} LIKE ? ORDER BY {expression}<>?, w.code LIMIT 16""", (key+'%',key))] if key else []
            for work in works:
                work['actors'] = [dict(row) for row in con.execute(
                    f"""SELECT a.id,{ACTOR_NAME} AS name {ACTOR_PROFILES}
                        JOIN identity_works aw ON a.id=aw.actor_id WHERE aw.code=? AND {ACTOR_VISIBLE}
                        ORDER BY a.id""", (work['code'],))]
            from .manufacturer_regions import ManufacturerRegions
            from .studio_common import StudioError
            token=normalize('NFKC',q).casefold()
            regions=[]
            try:
                manager=ManufacturerRegions(app.state.db)
                makers,state=manager.snapshot()
                _,groups=manager.groups(makers,state)
                matching={key for key,region in groups.items() if any(token in normalize('NFKC',name).casefold()
                          for name in [region['name'],*[value for row in region['members'] for value in (row['name'],row['name_en'])]])}
                if matching:
                    ids={row[0] for row in con.execute(f'SELECT a.id FROM actors a WHERE {ACTOR_VISIBLE}')}
                    _,active=manager.layout_profiles(con,ids)
                    regions=[{'id':key,'name':active[key]['name']} for key in sorted(matching&active.keys(),
                             key=lambda key:(-active[key]['local_actor_count'],active[key]['name'],key))[:8]]
            except (StudioError,OSError):
                pass
            term=like(q)
            series=[dict(row) for row in con.execute(f"""SELECT s.series AS value,
                     COALESCE(NULLIF(l.zh,''),s.series) AS label,COUNT(*) AS count
                     FROM ({SERIES_WORKS}) s LEFT JOIN metadata_labels l ON l.kind='series' AND l.original=s.series
                     WHERE s.series LIKE ? ESCAPE '\\' OR l.zh LIKE ? ESCAPE '\\' OR l.ja LIKE ? ESCAPE '\\'
                     GROUP BY s.series ORDER BY s.series<>?,count DESC,s.series LIMIT 10""",(term,term,term,q))]
            return {'actors':actors,'works':works,'regions':regions,'series':series}

    @app.get('/api/cinema/time-capsule', dependencies=[Depends(local_request)])
    @api.get('/time-capsule')
    def time_capsule(date: str | None = Query(None, pattern=r'^\d{4}-\d{2}-\d{2}$')):
        try:
            today = CalendarDate.fromisoformat(date) if date is not None else CalendarDate.today()
        except ValueError:
            raise HTTPException(422, '日期必须为有效的 YYYY-MM-DD') from None
        with app.state.db.connect() as con:
            con.execute('BEGIN')
            return {'date': today.isoformat(), **time_capsule_items(con, today)}

    @api.get('/screenings')
    def screenings(theme:Program='recent'):
        eligibility,order={
            'recent':('1','w.first_seen_at DESC,w.code'),
            'unwatched':("""COALESCE(p.watch_state,'') NOT IN ('watched','watching') AND NOT EXISTS(
                SELECT 1 FROM cinema_playback h WHERE h.code=w.code AND h.completed=1)""",
                "(p.watch_state='want') DESC,w.favorite DESC,p.rating DESC,w.first_seen_at DESC,w.code"),
            'rated':('p.rating>=8','p.rating DESC,w.favorite DESC,w.first_seen_at DESC,w.code'),
            'random':('1','RANDOM()'),
        }[theme]
        with app.state.db.connect() as con:
            rows=con.execute(f"""SELECT w.code,COALESCE(NULLIF(w.title_zh,''),w.title) AS title,w.favorite,p.rating
                FROM ({PLAYABLE}) v JOIN works w ON w.code=v.code LEFT JOIN work_preferences p ON p.code=w.code
                WHERE {eligibility} ORDER BY {order} LIMIT 24""")
            return {'items':screening_items(con,rows)}

    @api.get('/series')
    def series_screening(series:str=Query(min_length=1,max_length=300)):
        with app.state.db.connect() as con:
            rows=con.execute(f"""SELECT w.code,COALESCE(NULLIF(w.title_zh,''),w.title) AS title,w.favorite,p.rating
                FROM ({SERIES_WORKS}) s JOIN works w ON w.code=s.code LEFT JOIN work_preferences p ON p.code=w.code
                WHERE s.series=? ORDER BY w.release_date DESC,w.code LIMIT 80""",(series,))
            return {'items':screening_items(con,rows)}

    @api.get('/works/{code}/sources')
    def sources(code:str):
        identity = app.state.catalog.require_code(code)
        sources = app.state.openlist_video.videos(identity)
        with app.state.db.connect() as con:
            history = {row['binding']:dict(row) for row in con.execute(
                'SELECT binding,completed,played_at FROM cinema_playback WHERE code=?', (identity,))}
            sizes = {row[0]:row[1] for row in con.execute(
                'SELECT id,size FROM openlist_scan_files WHERE code=? AND available=1',(identity,))}
        choices = [{'binding':row['binding'],'name':posixpath.basename(row['path']),
                    'position':row['position'],'duration':row['duration'],'size':sizes.get(row['binding']),
                    'completed':row['position']==0 and bool(history.get(row['binding'],{}).get('completed'))}
                   for row in sources]
        preferred = max(choices,key=lambda row:history.get(row['binding'],{}).get('played_at',''),default=None)
        return {'items':choices,'preferred':preferred['binding'] if preferred else None}

    @api.post('/works/{code}/progress')
    def progress(code:str,data:CinemaProgress):
        identity = app.state.catalog.require_code(code)
        position = 0 if data.completed else min(data.position,data.duration)
        with app.state.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            updated = con.execute('UPDATE openlist_videos SET position=?,duration=? WHERE code=? AND binding=?',
                                  (position,data.duration,identity,data.binding))
            if not updated.rowcount:
                updated = con.execute('UPDATE openlist_scan_files SET position=?,duration=? WHERE code=? AND id=? AND available=1',
                                      (position,data.duration,identity,data.binding))
            if not updated.rowcount:
                raise HTTPException(409,'视频关联已更改，旧进度未保存')
            con.execute("""INSERT INTO cinema_playback VALUES(?,?,?,?)
                           ON CONFLICT(code,binding) DO UPDATE SET completed=excluded.completed,played_at=excluded.played_at""",
                        (identity,data.binding,int(data.completed),now()))
        return {'binding':data.binding,'position':position,'duration':data.duration,'completed':data.completed}

    app.include_router(api)
