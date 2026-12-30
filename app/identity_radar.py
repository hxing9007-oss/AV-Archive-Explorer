"""Read-only comparison of local actor records for the existing fusion dialog."""
import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from functools import lru_cache
from unicodedata import normalize
from urllib.parse import urlsplit

from .actor_identity import describe, primary
from .config import PROJECT_ROOT, within_project
from .private_sources import PrivateSources, read_r18
from .studio_common import StudioError


BIRTHDAY = re.compile(r'(\d{4})[年/.-](\d{1,2})[月/.-](\d{1,2})(?:日)?')
R18_IDS = {'r18local', 'r18dev', 'r18private', 'rl8local'}


def normalized(value):
    return ''.join(normalize('NFKC', value or '').casefold().split())


def birthday(value):
    match = BIRTHDAY.fullmatch(str(value).strip())
    if match:
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            pass
    return None


@lru_cache(maxsize=256)
def digest(path, modified, size):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def portrait_hash(directory, key, url):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{3,128}', key or ''):
        return None
    try:
        parsed = urlsplit(url or '')
        if parsed.hostname not in {'cdn.jsdelivr.net', 'raw.githubusercontent.com'} or not re.search(r'/gfriends(?:@[^/]+)?/',parsed.path.lower()):
            return None
        path = directory / (key + '.img')
        stamp = path.stat()
        if path.resolve().parent == directory.resolve() and 0 < stamp.st_size <= 8*1024*1024:
            return digest(path, stamp.st_mtime_ns, stamp.st_size)
    except (OSError, ValueError):
        return None
    return None


def r18_names(db, identities):
    keys = {(source, value) for source, value in identities if source in R18_IDS}
    if not keys:
        return set(), False
    try:
        config = PrivateSources(db).config()
        if not config['enabled'] or not config['database_path']:
            return set(), False
        path = within_project(PROJECT_ROOT / config['database_path'])
        if path == db.path.resolve():
            return set(), False
        names = set()
        with read_r18(path) as con:
            for _, value in keys:
                match = re.fullmatch(r'(actress|actor):(\d+)', value)
                if match is None:
                    continue
                kind, mid = match.groups()
                row = con.execute('SELECT * FROM derived_' + kind + ' WHERE id=?', (int(mid),)).fetchone()
                if row:
                    names.update(normalized(row[field]) for field in ('name_kanji','name_romaji','name_kana') if field in row.keys() and row[field])
        return names, True
    except (StudioError, OSError, ValueError):
        return set(), False


def candidates(db, actor_id):
    with db.connect() as con:
        root = primary(con, actor_id)
        original = describe(con, root)
        names, birthdays, identities, avatars, credits = (defaultdict(set) for _ in range(5))
        for row in con.execute('SELECT * FROM identity_names'):
            names[row[0]].update(normalized(value) for value in tuple(row)[1:] if value)
        # Public profile payloads sometimes contain an explicitly labelled birth date.
        for owner, source, external, payload in con.execute('''SELECT m.actor_id,s.adapter,i.external_id,i.payload
            FROM actor_identities i JOIN public_actor_sources s ON s.id=i.source_id
            JOIN actor_identity_map m ON m.member_id=i.actor_id
            UNION ALL SELECT m.actor_id,i.source,i.external_id,'{}' FROM metadata_actor_identities i
            JOIN actor_identity_map m ON m.member_id=i.actor_id'''):
            if external:
                identities[owner].add((source, external))
            try:
                profile = json.loads(payload)
                if isinstance(profile, dict):
                    for key in ('birthday','birth_date','birthdate','date_of_birth','生年月日'):
                        if value := birthday(profile.get(key, '')):
                            birthdays[owner].add(value)
            except (TypeError, ValueError):
                continue
        for owner, key, url in con.execute('''SELECT m.actor_id,p.avatar_key,p.avatar_url FROM actor_profiles p
            JOIN actor_identity_map m ON m.member_id=p.actor_id WHERE p.avatar_key<>'' AND p.avatar_url<>'' '''):
            avatars[owner].add((key, url))
        for owner, code in con.execute('SELECT actor_id,code FROM identity_works'):
            credits[owner].add(code)
        others = [dict(row) for row in con.execute('''SELECT a.id,COALESCE(f.name,NULLIF(a.custom_name,''),
            NULLIF(p.stage_name,''),NULLIF(a.name_zh,''),a.name) AS name FROM actors a
            JOIN actor_identity_map m ON m.member_id=a.id AND m.actor_id=a.id
            LEFT JOIN actor_profiles p ON p.actor_id=a.id LEFT JOIN actor_fusion_display f ON f.actor_id=a.id
            WHERE COALESCE(a.deleted_at,'')='' AND a.id<>?''', (root,))]
    aliases, checked_r18 = r18_names(db, identities[root])
    image_dir = db.data_dir / 'images'
    root_hashes = {value for key, url in avatars[root] if (value := portrait_hash(image_dir, key, url))}
    rows = []
    for other in others:
        oid = other['id']
        evidence, conflicts, score = [], [], 0
        if common := names[root] & names[oid]:
            evidence.append('艺名或别名相同：' + '、'.join(sorted(common)[:4]))
            score += 2
        if aliases & (names[oid] - names[root]):
            evidence.append('已绑定 R18 档案列出对方使用的艺名')
            score += 4
        if identities[root] & identities[oid]:
            evidence.append('来自同一来源的档案 ID 一致')
            score += 5
        elif ({src for src, _ in identities[root]} & {src for src, _ in identities[oid]}):
            conflicts.append('同一来源使用不同档案 ID')
        if birthdays[root] & birthdays[oid]:
            evidence.append('两处公开档案标注的生日一致')
            score += 2
        elif birthdays[root] and birthdays[oid]:
            conflicts.append('公开档案标注的生日不同')
        shared = credits[root] & credits[oid]
        if len(shared) >= 2 and len(shared)*2 >= min(len(credits[root]), len(credits[oid])):
            evidence.append(f'本地作品重复 {len(shared)} 部，共演也可能产生重合')
            score += 1
        if root_hashes and any(portrait_hash(image_dir,key,url) in root_hashes for key,url in avatars[oid]):
            evidence.append('Gfriends 头像文件内容相同')
            score += 1
        if score < 2:
            continue
        rows.append({**other,'evidence':evidence,'conflicts':conflicts,'score':score,
                     'confidence':'有冲突' if conflicts else '较强' if score>=5 else '待核对',
                     'work_count':len(credits[oid]),'shared_count':len(shared),
                     'combined_count':len(credits[root] | credits[oid])})
    rows.sort(key=lambda row: (bool(row['conflicts']), -row['score'], row['id']))
    return {'items':rows[:24], 'r18_checked':checked_r18, 'active_members':len(original['members'])}
