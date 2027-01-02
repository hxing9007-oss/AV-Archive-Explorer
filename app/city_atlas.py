"""Local street tenants. Never open an original R18 database or write the library."""
from collections import Counter, defaultdict
import json
import os
import re
import sqlite3
from threading import Lock
from unicodedata import normalize
from uuid import uuid4

from .chrono_city import readonly, identity
from .database import code_prefix
from .manufacturer_regions import latin_name
from .studio_common import StudioError

_lock = Lock()


def key(value):
    return re.sub(r'[\W_]+', '', normalize('NFKC', value or '').casefold())


def entries(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding='utf-8-sig'))['items']


def _catalog(db):
    folder = db.data_dir
    names = defaultdict(set)
    labels = {}
    aliases = defaultdict(set)
    for mid, row in entries(folder / 'cinema_r18_analysis.json').items():
        for value in (row.get('name_en'), row.get('name')):
            if key(value):
                names[key(value)].add(mid)
        labels[mid] = latin_name(row.get('name_en'), row.get('name')) or 'Studio ' + mid
    manual = defaultdict(set)
    for row in entries(folder / 'cinema_manufacturers.json').values():
        name = row.get('maker_en') or row['maker']
        ids = names.get(key(name), ())
        mid = next(iter(ids)) if len(ids) == 1 else 'local:' + key(name)
        if latin_name(name):
            labels[mid] = name
        for item in row['prefixes']:
            manual[item['prefix'].upper()].add(mid)
    with readonly(db.path.resolve()) as con:
        con.execute('BEGIN')
        rows = con.execute('SELECT code,studio FROM works ORDER BY code').fetchall()
        cast = con.execute('SELECT code,actor_id FROM identity_works').fetchall()
    # Only inspect exact keys already in the derived history index.
    index = folder / 'cache/chrono-city/history.sqlite3'
    exact = {}
    if index.is_file():
        try:
            with readonly(index.resolve()) as con:
                missing = [identity(code) for code, studio in rows
                           if len(manual.get(code_prefix(code)) or names.get(key(studio), ())) != 1]
                for i in range(0, len(missing), 400):
                    ids = missing[i:i+400]
                    for k, mid, name in con.execute('SELECT w.key,w.maker,m.name FROM works w JOIN makers m ON m.id=w.maker '
                            'WHERE w.key IN (' + ','.join('?' for _ in ids) + ')', ids):
                        if mid.isdecimal() and int(mid)>0:
                            exact[k] = mid
                            labels.setdefault(mid, name)
        except sqlite3.Error as exc:
            raise StudioError('厂商索引正在更新或无法读取，请稍后重试', 503) from exc
    codes = {}
    counts = defaultdict(Counter)
    actors = defaultdict(set)
    for code, studio in rows:
        prefix = code_prefix(code)
        ids = manual[prefix] or names[key(studio)]
        mid = next(iter(ids)) if len(ids)==1 else exact.get(identity(code))
        if not mid and not ids and latin_name(studio) and key(studio) not in ('unknown','unknownstudio','none','na','other'):
            mid = 'local:' + key(studio)
            labels.setdefault(mid, latin_name(studio))
        if not mid:
            continue
        codes[code] = mid
        counts[mid][prefix] += 1
        if studio:
            aliases[mid].add(studio)
    for code, actor in cast:
        if code in codes:
            actors[codes[code]].add(actor)
    # Multiple catalog IDs sometimes represent one label. Require both
    # identical English spelling and a shared local series before coalescing.
    representatives = defaultdict(list)
    merged = {}
    for mid in sorted(list(counts)):
        group = representatives[key(labels[mid])]
        target = next((other for other in group if counts[other].keys() & counts[mid].keys()), None)
        if target is None:
            group.append(mid)
        else:
            merged[mid] = target
            counts[target].update(counts.pop(mid))
            actors[target].update(actors[mid])
            aliases[target].update(aliases[mid])
    items = []
    for mid, hist in counts.items():
        items.append(dict(id=mid, name=labels[mid], aliases=sorted(aliases[mid]), count=sum(hist.values()),
                          prefixes=dict(hist.most_common())))
    for code, mid in codes.items():
        if mid in merged:
            codes[code] = merged[mid]
    return sorted(items, key=lambda t: (-t['count'], t['id'])), actors, len(rows)-len(codes), codes


def tenants(db):
    return _catalog(db)[:3]


def s1_tenant(items):
    # The offline catalogue's ID wins over spelling and over mutable lot numbers.
    for item in items:
        if item['id'] == '3152':
            return item
    matches = [t for t in items if key(t['name']) in {'s1', 's1no1style'}]
    return matches[0] if len(matches) == 1 else None


def _membership_stamp(db):
    index = db.data_dir/'cache/chrono-city/history.sqlite3'
    files = [db.path, index, db.data_dir/'cinema_r18_analysis.json',
             db.data_dir/'cinema_manufacturers.json']
    files.extend(path.with_name(path.name+'-wal') for path in (db.path,index))
    stamp = []
    for path in files:
        try:
            info = path.stat()
            stamp.append((info.st_ino, info.st_size, info.st_mtime_ns))
        except FileNotFoundError:
            stamp.append(None)
    return (str(db.path), str(db.data_dir), getattr(db, 'epoch', 0), *stamp)


def _membership(db, *, refresh=False):
    # Only retain the small local code -> maker projection. No covers, portraits
    # or private source rows are cached. Never stamp a concurrent update as fresh.
    stamp = _membership_stamp(db)
    cache = getattr(db, '_city_membership', None)
    if not refresh and cache and stamp == cache[0]:
        return cache[1], cache[2]
    items, _, _, codes = _catalog(db)
    if stamp == _membership_stamp(db):
        db._city_membership = (stamp, items, codes)
    return items, codes


def building_codes(db, maker, *, refresh=False):
    with _lock:
        items, codes = _membership(db, refresh=refresh)
    tenant = next((item for item in items if item['id'] == maker), None)
    if tenant is None:
        raise StudioError('该厂商已不在时城，请返回城市刷新地图', 404)
    return tenant, [code for code, mid in codes.items() if mid == maker]


def s1_codes(db):
    with _lock:
        items, codes = _membership(db)
    tenant = s1_tenant(items)
    return [code for code, mid in codes.items() if tenant and mid == tenant['id']]


def atlas(db):
    with _lock:
        stamp = _membership_stamp(db)
        items, actors, skipped, codes = _catalog(db)
        if stamp == _membership_stamp(db):
            db._city_membership = (stamp, [dict(t) for t in items], codes)
        s1 = s1_tenant(items)
        if s1:
            s1['interior'] = 's1'
        file = db.data_dir / 'chrono-city-lots-v1.json'
        slots = json.loads(file.read_text('utf-8')) if file.exists() else {}
        if not isinstance(slots, dict) or any(type(n)!=int or n<0 for n in slots.values()) or len(set(slots.values()))!=len(slots):
            raise StudioError('时城地块记录异常，已停止分配以保护原坐标', 409)
        changed = False
        start = max(slots.values(), default=-1)+1
        # Adjacent lots share the strongest cast and prefix links within a size band.
        pending = [t for t in items if t['id'] not in slots]
        for i in range(0, len(pending), 8):
            band = pending[i:i+8]
            previous = None
            while band:
                def affinity(row):
                    left, right = previous['id'], row['id']
                    return (len(actors[left] & actors[right]) +
                            2*len(previous['prefixes'].keys() & row['prefixes'].keys()))
                chosen = max(band, key=affinity) if previous and start>=5 else band[0]
                slots[chosen['id']] = start
                start += 1
                changed = True
                band.remove(chosen)
                previous = chosen
        if changed:
            temp = file.with_suffix('.'+uuid4().hex+'.tmp')
            try:
                temp.write_text(json.dumps(slots, ensure_ascii=False), encoding='utf8')
                os.replace(temp, file)
            finally:
                temp.unlink(missing_ok=True)
        for item in items:
            item['slot'] = slots[item['id']]
        return dict(items=items, unmatched=skipped)
