"""Read-only membership evidence shared by the release stage and comparison."""
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from .chrono_city import ChronoCity, identity, readonly

STATES = '^(all|matched|missing|unmatched)$'


def source_cid(url):
    parsed = urlsplit(url or '')
    if parsed.scheme == 'private-r18' and parsed.netloc == 'work':
        return unquote(parsed.path.removeprefix('/'))
    return ''


@lru_cache(maxsize=4)
def _evidence(library_path, index_path, library_stamp, index_stamp):
    codes, cid_claims, links = defaultdict(set), defaultdict(set), defaultdict(set)
    with readonly(Path(library_path)) as library:
        for (code,) in library.execute('SELECT code FROM works'):
            codes[identity(code)].add(code)
        for code, url in library.execute("SELECT code,detail_url FROM work_sources WHERE source='r18local'"):
            cid = source_cid(url)
            if cid:
                cid_claims[cid].add(code)
                links[code].add(cid)
    confirmed, uncertain = {}, {}
    with readonly(Path(index_path)) as index:
        # Avoid thousands of small reads during the first personal CID cross-check.
        index.execute('PRAGMA mmap_size=1073741824')
        conflicts = {row[0] for row in index.execute(
            'SELECT key FROM holding_conflicts WHERE key IN (SELECT value FROM json_each(?))', (json.dumps(list(codes)),))}
        entries = defaultdict(list)
        for cid, key in index.execute('SELECT cid,key FROM works WHERE cid IN (SELECT value FROM json_each(?))',
                                      (json.dumps(list(cid_claims)),)):
            entries[cid].append(key)
        for cid, keys in entries.items():
            claims = cid_claims[cid]
            if len(keys) == len(claims) == 1 and len(links[next(iter(claims))]) == 1:
                confirmed[keys[0]] = next(iter(claims))
            else:
                uncertain.update({key: '来源 ID 存在多条关联' for key in keys})
        for key, claims in codes.items():
            if key in confirmed or key in uncertain:
                continue
            if len(claims) != 1:
                uncertain[key] = '个人库存在多个规范化后相同的番号'
                continue
            code = next(iter(claims))
            if links[code]:
                uncertain[key] = '已有 R18 来源 ID 与该记录不一致或未能定位'
                continue
            if re.fullmatch(r'[A-Z]+:[0-9]+', key) or re.fullmatch(r'[A-Z0-9]+(?:-[A-Z0-9]+)+', key):
                if key in conflicts:
                    uncertain[key] = 'R18 同番号记录的厂商或发行日期存在冲突'
                else:
                    confirmed[key] = code
    return confirmed, uncertain


def evidence(library, index):
    library = library.resolve()
    index = index.resolve()
    return _evidence(str(library), str(index), ChronoCity.revision('library', library),
                     ChronoCity.revision('index', index))


def membership_sql(schema, confirmed, uncertain):
    """Use indexed derived conflicts plus bound JSON sets from the much smaller personal library."""
    clause = f"""CASE
        WHEN w.key IN (SELECT value FROM json_each(:confirmed)) THEN 'matched'
        WHEN w.key IN (SELECT value FROM json_each(:uncertain))
          OR NOT (w.key GLOB '[A-Z]*:[0-9]*' OR (w.key GLOB '*-*' AND w.key NOT GLOB '*[^A-Z0-9-]*'))
          OR w.key IN (SELECT key FROM {schema}.holding_conflicts) THEN 'unmatched'
        ELSE 'missing' END"""
    return clause, {'confirmed': json.dumps(list(confirmed)), 'uncertain': json.dumps(list(uncertain))}
