"""The S1 building shows only existing local identities with S1 credits."""
from collections import defaultdict
import json
from pathlib import Path
import re
import sqlite3

from .chrono_city import identity, readonly
from .city_atlas import s1_codes
from .city_interiors import portrait_url
from .private_sources import read_r18
from .studio_common import StudioError


def _check_offline(db, private, pending):
    # No catalogue rebuild, name search or new identity links. Check only the
    # exact S1 works already assigned to this local actor and cached city keys.
    index = db.data_dir / 'cache/chrono-city/history.sqlite3'
    if not pending or not private or not index.is_file():
        return set()
    confirmed = set()
    try:
        options = private.options()
        if not options or not options.get('revision'):
            return confirmed
        with readonly(index.resolve()) as history, read_r18(Path(options['database_path'])) as raw:
            for person, (names, codes) in pending.items():
                if not names:
                    continue
                keys = json.dumps([identity(code) for code in codes])
                cids = history.execute("""
                    SELECT cid FROM works WHERE key IN (SELECT value FROM json_each(?))
                    AND maker='3152' AND cid<>'' ORDER BY key LIMIT 12
                """, (keys,))
                for cid, in cids:
                    cast = raw.execute("""
                        SELECT a.name_kanji FROM derived_video_actress v
                        JOIN derived_actress a ON a.id=v.actress_id WHERE v.content_id=?
                    """, (cid,))
                    if any(names.intersection(part.strip() for part in re.split(r'[（）()]', name or ''))
                           for name, in cast):
                        confirmed.add(person)
                        break
    except (StudioError, sqlite3.Error, OSError, ValueError):
        # The room can still show locally documented actress credits offline.
        pass
    return confirmed


def portraits(db, private=None, after=0):
    codes = s1_codes(db)
    credits = defaultdict(list)
    pending = {}
    candidates = []
    with readonly(db.path.resolve()) as con:
        con.execute('BEGIN')
        for person, code in con.execute("""
                SELECT actor_id,code FROM identity_works
                WHERE code IN (SELECT value FROM json_each(?)) AND actor_id>?
                ORDER BY actor_id,code
        """, (json.dumps(codes), after)):
            credits[person].append(code)
        rows = con.execute("""
            SELECT a.id, COALESCE(NULLIF(fd.name,''), NULLIF(a.custom_name,''),
                   NULLIF(a.name_zh,''), NULLIF(ap.stage_name,''), a.name),
                   COALESCE(NULLIF(a.name_ja,''), NULLIF(ap.stage_name,''), a.name),
                   photo.avatar_key,
                   EXISTS (SELECT 1 FROM actor_identity_map v
                           JOIN metadata_actor_identities m ON m.actor_id=v.member_id
                           WHERE v.actor_id=a.id AND (
                               (m.source='r18local' AND m.external_id GLOB 'actress:[0-9]*')
                               OR (m.source='r18dev' AND m.external_id GLOB '[0-9]*')))
            FROM actors a
            LEFT JOIN actor_fusion_display fd ON fd.actor_id=a.id
            LEFT JOIN actor_profiles ap ON ap.actor_id=a.id
            JOIN actor_profiles photo ON photo.actor_id=COALESCE(fd.portrait_id,a.id)
            WHERE a.id IN (SELECT value FROM json_each(?)) AND a.deleted_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM actor_fusions f WHERE f.member_id=a.id)
            ORDER BY a.id
        """, (json.dumps(list(credits)),))
        for person, label, original, key, documented in rows:
            avatar = portrait_url(db, person, key)
            if not avatar:
                continue
            if not documented:
                names = {v.strip() for row in con.execute(
                    'SELECT name,name_ja,stage_name,alias FROM identity_names WHERE actor_id=?',
                    (person,)) for v in row if v and v.strip()}
                pending[person] = (names, credits[person])
            candidates.append({'id': person, 'name': label, 'original': original,
                               'count': len(credits[person]),
                               'avatar': avatar})
    confirmed = _check_offline(db, private, pending)
    items = [row for row in candidates if row['id'] not in pending or row['id'] in confirmed]
    return {'items': items[:19], 'next': items[18]['id'] if len(items) > 19 else None}

