"""R18-backed regions and independent display overrides for the actor universe."""
from collections import Counter, defaultdict
from datetime import date
from unicodedata import category, name as unicode_name, normalize
from uuid import uuid4

from pydantic import BaseModel, Field
from typing import Literal

from .cinema_mappings import STORE_LOCK, clean_name, folded, paginate, read_prefix
from .manufacturer_analysis import ManufacturerAnalysis
from .studio_common import StudioError


def latin_name(*names):
    for name in names:
        name = normalize('NFKC', name or '').strip()
        letters = [char for char in name if char.isalpha()]
        if letters and all('LATIN' in unicode_name(char,'') for char in letters) and not any(category(char).startswith('C') for char in name):
            return name
    return ''


def maker_display(row):
    return latin_name(row['name_en'], row['name']) or f"Studio {row['id']}"


def activity_year(value):
    value = str(value or '').strip()
    try:
        year = int(value) if len(value) == 4 and value.isascii() and value.isdigit() else date.fromisoformat(value[:10]).year
    except ValueError:
        return None
    return year if 1800 <= year <= 2100 else None


class MakerLookup:
    def __init__(self, makers):
        self.by_name = defaultdict(set)
        prefixes = defaultdict(Counter)
        for mid, maker in makers.items():
            for name in (maker['name'], maker['name_en']):
                if name:
                    self.by_name[folded(name)].add(mid)
            for prefix, count in maker['prefixes']:
                prefixes[prefix][mid] += count
        self.by_prefix = {}
        self.exclusive_prefix = {}
        for prefix, counts in prefixes.items():
            mid, count = counts.most_common(1)[0]
            if count >= 2 and count * 5 >= sum(counts.values()) * 4:
                self.by_prefix[prefix] = mid
                if len(counts)==1:
                    self.exclusive_prefix[prefix] = mid

    def find(self, studio, prefix):
        exact = self.by_name.get(folded(studio), ())
        if len(exact) == 1:
            return next(iter(exact))
        if not studio:
            return self.by_prefix.get(prefix)
        # An unrecognized localized label can be matched by an exclusive R18 prefix.
        # A source name matching several known makers still needs verification.
        return self.exclusive_prefix.get(prefix) if not exact else None


class RegionChange(BaseModel):
    action: Literal['merge', 'move', 'separate', 'automatic', 'rename']
    ids: list[int] = Field(default_factory=list, max_length=100)
    target: int | None = None
    name: str = Field(default='', max_length=100)


class ManufacturerRegions(ManufacturerAnalysis):
    def __init__(self, db):
        super().__init__(db)
        self.overrides = db.data_dir / 'cinema_region_overrides.json'

    def snapshot(self):
        report = self.load(self.analysis, ('items',), reference=True) or {'items': {}}
        state = self.load(self.overrides, ('assignments', 'names')) or {
            'version': 1, 'assignments': {}, 'names': {},
        }
        state['small_maker_links']=report.get('small_maker_links',[])
        return {int(k): row for k, row in report['items'].items()}, state

    @staticmethod
    def groups(makers, state):
        assignments = {mid: f'm{mid}' for mid in makers}
        eligible = defaultdict(list)
        for mid, row in makers.items():
            if row['tier'] != 'small' or str(mid) in state['assignments']:
                continue
            labels = row.get('label_ids', [])
            if labels and labels[0][1] >= 2 and labels[0][1] * 2 > row['works']:
                eligible[labels[0][0]].append(mid)
        for label, members in eligible.items():
            if 2 <= len(members) <= 8:
                assignments.update(dict.fromkeys(members, f'l{label}'))
        # Keep existing label groups intact and only auto-join two independent small makers.
        for left,right,*_ in state.get('small_maker_links',[]):
            if all(mid in makers and makers[mid]['tier']=='small' and str(mid) not in state['assignments']
                   and assignments[mid]==f'm{mid}' for mid in (left,right)):
                assignments.update(dict.fromkeys((left,right),f'c{min(left,right)}-{max(left,right)}'))
        assignments.update({mid: state['assignments'][str(mid)] for mid in makers if str(mid) in state['assignments']})
        regions = defaultdict(list)
        for mid, key in assignments.items():
            regions[key].append(mid)
        metadata = {}
        for key, members in regions.items():
            ordered = sorted(members, key=lambda mid: (-makers[mid]['works'], mid))
            if len(ordered) == 1:
                default = maker_display(makers[ordered[0]])
            elif key.startswith('l'):
                labels = [set(name for name, _ in makers[mid]['labels']) for mid in ordered]
                shared = set.intersection(*labels)
                label = latin_name(*reversed(next(iter(shared)).split(' / '))) if len(shared)==1 else ''
                default = f'{label} Collective' if label else f'Indie Cluster {key[1:].upper()}'
            elif key.startswith('c'):
                default = f'Indie Collective {key[1:]}'
            else:
                default = f'Studio Alliance {key[1:7].upper()}'
            metadata[key] = {'id': key, 'name': state['names'].get(key) or default,
                             'custom_name': state['names'].get(key, ''),
                             'members': [{'id': mid, 'name': makers[mid]['name'], 'name_en': maker_display(makers[mid]),
                                          'tier': makers[mid]['tier']}
                                         for mid in ordered]}
        return assignments, metadata

    def list_regions(self, q, page):
        makers, state = self.snapshot()
        assignments, regions = self.groups(makers, state)
        token = folded(q)
        rows = []
        for mid, maker in makers.items():
            region = regions[assignments[mid]]
            if not token or any(token in folded(value) for value in
                                (maker['name'], maker['name_en'], region['name'], *[p for p, _ in maker['prefixes']])):
                rows.append({**maker, 'region': region, 'manual': str(mid) in state['assignments']})
        rows.sort(key=lambda row: (-row['works'], row['id']))
        return paginate(rows, page)

    def change_region(self, data):
        with STORE_LOCK:
            makers, state = self.snapshot()
            assignments, regions = self.groups(makers, state)
            ids = set(data.ids)
            if not ids or ids - makers.keys() or (data.target is not None and data.target not in makers):
                raise StudioError('所选厂商已变更，请刷新列表', 409)
            manual = state['assignments']
            if data.action == 'rename':
                if len(ids) != 1:
                    raise StudioError('请选择一个星域命名')
                key = assignments[next(iter(ids))]
                name = clean_name(data.name)
                if name:
                    state['names'][key] = name
                else:
                    state['names'].pop(key, None)
            elif data.action == 'automatic':
                for mid in ids:
                    manual.pop(str(mid), None)
            elif data.action == 'separate':
                manual.update({str(mid): f'm{mid}' for mid in ids})
            else:
                if data.action == 'move' and data.target is None:
                    raise StudioError('请选择目标星域')
                if data.action == 'merge' and len(ids) < 2:
                    raise StudioError('至少选择两家厂商')
                key = assignments[data.target] if data.action == 'move' else 'u' + uuid4().hex
                if data.action == 'move':
                    ids.update(member['id'] for member in regions[key]['members'])
                if data.action == 'merge' and (name := clean_name(data.name)):
                    state['names'][key] = name
                manual.update(dict.fromkeys(map(str, ids), key))
            self.save(self.overrides,{key:value for key,value in state.items() if key!='small_maker_links'})
        return {'saved': True}

    def layout_profiles(self, con, ids, affiliation=None, activity=None):
        makers, state = self.snapshot()
        if not makers and activity is None:
            return {}, {}
        assignments, regions = self.groups(makers, state)
        lookup = MakerLookup(makers)
        profiles, totals = defaultdict(Counter), Counter()
        grouped=defaultdict(Counter)
        years, regional_years = defaultdict(Counter), defaultdict(Counter)
        local_works = defaultdict(set)
        for actor, code, studio, released in con.execute('''SELECT iw.actor_id,iw.code,w.studio,w.release_date
                FROM identity_works iw JOIN works w ON w.code=iw.code'''):
            if actor not in ids:
                continue
            totals[actor] += 1
            year = activity_year(released) if activity is not None else None
            if year:
                years[actor][year] += 1
            prefix = read_prefix(code)
            mid = lookup.find(studio or '', prefix)
            if mid is not None:
                region = assignments[mid]
                grouped[actor][region]+=1
                local_works[region].add(code)
                if year:
                    regional_years[actor][region, year] += 1
                # Keep each prefix independently weighted within its parent region.
                profiles[actor][f'{region}/{prefix}'] += 1
            elif prefix:
                profiles[actor][prefix] += 1
        result = {actor: [(key, round(count / totals[actor], 5)) for key, count in
                          sorted(counts.items(), key=lambda row: (-row[1], row[0]))]
                  for actor, counts in profiles.items() if any('/' in key for key in counts)}
        active=Counter(region for counts in grouped.values() for region in counts)
        if activity is not None:
            for actor, counts in years.items():
                remaining = (sum(counts.values()) - 1) // 2
                for year, count in sorted(counts.items()):
                    if remaining < count:
                        activity[actor] = year
                        break
                    remaining -= count
        if affiliation is not None:
            for actor, total in totals.items():
                latest=max(years[actor],default=None)
                ranking=sorted(grouped[actor].items(),key=lambda row:(-row[1],-regional_years[actor][row[0],latest],row[0]))
                affiliation[actor]={'total':total,'unmatched':total-sum(grouped[actor].values()),
                                    'regions':[{'id':key,'count':count,'recent_count':regional_years[actor][key,latest]}
                                               for key,count in ranking],
                                    'primary':ranking[0][0] if ranking and ranking[0][1]*2>total else None}
        return result, {key: {**regions[key], 'local_actor_count':active[key], 'local_work_count':len(local_works[key])}
                        for key in sorted(active)}
