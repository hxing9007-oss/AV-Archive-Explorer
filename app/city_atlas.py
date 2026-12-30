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


def tenants(db):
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
                for i in range(0, len(rows), 400):
                    ids = [identity(r['code']) for r in rows[i:i+400]]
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
    for mid in sorted(list(counts)):
        group = representatives[key(labels[mid])]
        target = next((other for other in group if counts[other].keys() & counts[mid].keys()), None)
        if target is None:
            group.append(mid)
        else:
            counts[target].update(counts.pop(mid))
            actors[target].update(actors[mid])
            aliases[target].update(aliases[mid])
    items = []
    for mid, hist in counts.items():
        items.append(dict(id=mid, name=labels[mid], aliases=sorted(aliases[mid]), count=sum(hist.values()),
                          prefixes=dict(hist.most_common())))
    return sorted(items, key=lambda t: (-t['count'], t['id'])), actors, len(rows)-len(codes)


def atlas(db):
    with _lock:
        items, actors, skipped = tenants(db)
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
