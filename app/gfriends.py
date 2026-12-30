"""Local, validated cache of the public Gfriends portrait index."""
from dataclasses import dataclass
import json
import os
import re
from threading import Lock
import time
from urllib.parse import quote
from uuid import uuid4

from .language import match_key
from .metadata import MetadataError, PublicFetcher
from .request_manager import REFRESH
from .studio_common import dumps


REPOSITORY = 'https://github.com/gfriends/gfriends'
RAW = 'https://raw.githubusercontent.com/gfriends/gfriends/master/'
CDN = 'https://cdn.jsdelivr.net/gh/xinxin8816/gfriends/'
INDEX_LIMIT = 24 * 1024 * 1024
IMAGE_SUFFIX = re.compile(r'\.(?:jpe?g|png|webp)$', re.I)
NUMBER_SUFFIX = re.compile(r'-[0-9]+$')
KANA = {code: code-0x60 for code in range(0x30A1,0x30F7)}


def portrait_key(name):
    return match_key(name).translate(KANA)


def name_of(filename):
    return NUMBER_SUFFIX.sub('', IMAGE_SUFFIX.sub('', filename).removeprefix('AI-Fix-'))


@dataclass(frozen=True)
class Portrait:
    folder: str
    filename: str
    timestamp: str

    @property
    def canonical(self):
        return portrait_key(name_of(self.filename))

    def url(self, origin):
        path = '/'.join(quote(part, safe='') for part in ('Content', self.folder, self.filename))
        return origin + path + ('?t=' + self.timestamp if self.timestamp else '')


def parse_index(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get('Content'), dict):
        raise ValueError('头像索引缺少 Content 对象')
    if not isinstance(data.get('Information'), dict):
        raise ValueError('头像索引缺少 Information 对象')
    by_name = {}
    unique = set()
    for folder, entries in reversed(list(data['Content'].items())):
        if not isinstance(entries, dict) or not folder or folder in {'.', '..'} or any(c in folder for c in '/\\\x00'):
            continue
        for alias, value in entries.items():
            if not isinstance(value, str) or not IMAGE_SUFFIX.search(alias):
                continue
            filename, _, query = value.partition('?')
            if not IMAGE_SUFFIX.search(filename) or any(c in filename for c in '/\\\x00'):
                continue
            key = portrait_key(name_of(alias))
            if not key:
                continue
            stamp = re.fullmatch(r't=([0-9]{1,15})', query)
            portrait = Portrait(folder, filename, stamp[1] if stamp else '')
            if portrait not in unique:
                unique.add(portrait)
            by_name.setdefault(key, []).append(portrait)
    if not by_name:
        raise ValueError('头像索引没有可用条目')
    return by_name, len(unique)


def match_portraits(index, names, owners, identity, limit=6):
    keys = list(dict.fromkeys(portrait_key(name) for name in names if name))
    allowed = {key for key in keys if owners.get(key) == {identity}}
    result = {}
    for key in keys:
        if key not in allowed:
            continue
        entries = [p for p in index.get(key, ())
                   if not owners.get(p.canonical, set()) - {identity}]
        # A weak alias can name different people in different parts of the index.
        if len({p.canonical for p in entries}) > 1:
            entries = [p for p in entries if p.canonical in allowed]
        for entry in entries:
            result.setdefault(entry, None)
    return list(result)[:limit]


class Gfriends:
    cache_seconds = 86400
    retry_seconds = 600

    def __init__(self, db, settings, fetch=None):
        self.db = db
        self.settings = settings
        self.fetch = fetch or self._fetch
        self.path = db.data_dir / 'network' / 'gfriends-filetree.json'
        self.lock = Lock()
        self.parsed = None

    def _fetch(self, url, limit):
        client = PublicFetcher(proxy=self.settings.get().proxy,
                               proxy_hosts=('raw.githubusercontent.com', 'cdn.jsdelivr.net'), timeout=15)
        client.allowed(url)
        return client.fetch(url, limit)

    def status(self, **changes):
        with self.db.connect() as con:
            if changes:
                con.execute('BEGIN IMMEDIATE')
            row = con.execute("SELECT value FROM studio_settings WHERE key='gfriends-portraits'").fetchone()
            state = {'enabled': True, 'state': 'unchecked', 'message': '尚未检测',
                     'checked_at': 0, 'cached_at': 0, 'count': 0, **(json.loads(row[0]) if row else {})}
            if changes:
                state.update(changes)
                con.execute("""INSERT INTO studio_settings VALUES('gfriends-portraits',?)
                    ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (dumps(state),))
        return {**state, 'name': 'Gfriends', 'url': REPOSITORY}

    def _cached(self):
        try:
            file = self.path.stat()
            if file.st_size > INDEX_LIMIT:
                return None
            if self.parsed is None or self.parsed[0] != file.st_mtime_ns:
                index, _ = parse_index(self.path.read_bytes())
                self.parsed = (file.st_mtime_ns, index)
            return self.parsed[1]
        except (OSError, ValueError):
            return None

    def index(self, refresh=False):
        with self.lock:
            state = self.status()
            if not state['enabled'] and not refresh:
                return {}
            cached = self._cached()
            age = time.time() - state['cached_at']
            recently_failed = (state['state'] in {'unavailable', 'cached'} and
                               time.time() - state['checked_at'] < self.retry_seconds)
            if not refresh and (cached and age < self.cache_seconds or recently_failed):
                return cached or {}
            problem = ''
            for origin in (RAW, CDN):
                try:
                    token = REFRESH.set(bool(refresh or cached))
                    try:
                        body, _, _ = self.fetch(origin + 'Filetree.json', INDEX_LIMIT)
                    finally:
                        REFRESH.reset(token)
                    index, count = parse_index(body)
                    self._save(body, index)
                    stamp = int(time.time())
                    self.status(state='available', message='头像索引已验证', count=count,
                                checked_at=stamp, cached_at=stamp)
                    return index
                except (MetadataError, ValueError, OSError) as error:
                    problem = str(error)
                    if getattr(error, 'status', 0) in {401, 403, 429} or getattr(error, 'kind', '') in {'cooldown', 'cancelled'}:
                        break
            self.status(state='cached' if cached else 'unavailable', checked_at=int(time.time()),
                        message=problem or '暂时无法读取头像索引')
            return cached or {}

    def _save(self, body, index):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + '.' + uuid4().hex + '.tmp')
        try:
            temp.write_bytes(body)
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)
        self.parsed = (self.path.stat().st_mtime_ns, index)

    def photo(self, portrait):
        for origin in (RAW, CDN):
            url = portrait.url(origin)
            try:
                return url, self.fetch(url, 8 * 1024 * 1024)
            except MetadataError as error:
                if origin == CDN or (error.status not in {404, 502, 503, 504} or
                                     getattr(error, 'kind', '') == 'cooldown'):
                    raise
