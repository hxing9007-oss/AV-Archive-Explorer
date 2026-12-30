"""Read-only R18 manufacturer measurements kept separate from user data."""
from collections import Counter, defaultdict
from datetime import datetime,timezone
from itertools import combinations
import json
from threading import Lock

from .cinema_mappings import CinemaMappings,folded,paginate,read_prefix,source_stamp
from .private_sources import read_r18
from .studio_common import StudioError


LOCK=Lock()


def percentile(values,percent):
    return values[int((len(values)-1)*percent)] if values else 0


def small_maker_links(con,makers):
    """Compare actual R18 performer IDs, keeping actor and actress ID spaces separate."""
    ids=[int(key) for key,row in makers.items() if row['tier']=='small']
    if not ids:
        return []
    performers=defaultdict(set)
    casts=defaultdict(set)
    for table,column in (('derived_video_actress','actress_id'),('derived_video_actor','actor_id')):
        rows=con.execute(f'''SELECT DISTINCT v.maker_id,c.{column} FROM json_each(?) j
            CROSS JOIN derived_video v ON v.maker_id=j.value
            CROSS JOIN {table} c ON c.content_id=v.content_id WHERE c.{column} IS NOT NULL''',(json.dumps(ids),))
        for mid,identity in rows:
            key=(column,identity)
            performers[key].add(mid)
            casts[mid].add(key)
    shared=Counter(pair for homes in performers.values() if 2<=len(homes)<=12 for pair in combinations(sorted(homes),2))
    links=[]
    for (left,right),count in shared.items():
        score=count/len(casts[left]|casts[right])
        if count>=2 and score>=.55:
            links.append([left,right,count,round(score,5)])
    return sorted(links,key=lambda row:(-row[3],-row[2],row[0],row[1]))


class ManufacturerAnalysis(CinemaMappings):
    def __init__(self,db):
        super().__init__(db)
        self.analysis=db.data_dir/'cinema_r18_analysis.json'

    def refresh_analysis(self):
        if not LOCK.acquire(blocking=False):
            raise StudioError('正在分析本地 R18',409)
        try:
            path=self.source()
            if not path:raise StudioError('未配置可用的 R18 私人资料库',404)
            with read_r18(path) as con:
                revision=source_stamp(path)
                makers={r[0]:{'id':r[0],'name':r[1] or r[2],'name_en':r[2] or '',
                               'prefixes':Counter(),'prefix_decades':defaultdict(Counter),
                               'labels':Counter(),'label_ids':Counter(),'actors':0,'works':0}
                        for r in con.execute('SELECT id,name_ja,name_en FROM derived_maker')
                        if r[1] or r[2]}
                labels={r[0]:' / '.join(dict.fromkeys(value for value in (r[1],r[2]) if value))
                        for r in con.execute('SELECT id,name_ja,name_en FROM derived_label')}
                unknown=0
                date_column='release_date' if any(col[1]=='release_date' for col in con.execute('PRAGMA table_info(derived_video)')) else 'NULL AS release_date'
                for maker,code,label,date in con.execute(f"""
                    SELECT maker_id,work_id,MIN(label_id),MIN(NULLIF(release_date,'')) FROM (
                      SELECT maker_id,label_id,{date_column},COALESCE(NULLIF(UPPER(TRIM(dvd_id)),''),content_id) AS work_id
                      FROM derived_video NOT INDEXED
                    ) WHERE work_id<>'' GROUP BY maker_id,work_id
                """):
                    if maker not in makers:
                        unknown+=1;continue
                    item=makers[maker];item['works']+=1
                    if prefix:=read_prefix(code):
                        item['prefixes'][prefix]+=1
                        if date and str(date)[:4].isdecimal():item['prefix_decades'][prefix][str(date)[:3]]+=1
                    if name:=labels.get(label):
                        item['labels'][name]+=1
                        item['label_ids'][label]+=1
                for table,field in (('derived_video_actress','actress_id'),('derived_video_actor','actor_id')):
                    for maker,count in con.execute(f'''SELECT v.maker_id,COUNT(DISTINCT a.{field})
                        FROM derived_video v JOIN {table} a ON a.content_id=v.content_id
                        WHERE v.maker_id IS NOT NULL GROUP BY v.maker_id'''):
                        if maker in makers:makers[maker]['actors']+=count
                if revision!=source_stamp(path):
                    raise StudioError('分析期间 R18 已更新，请重新识别',409)
            measured=sorted(item['works'] for item in makers.values() if item['works'])
            medium=percentile(measured,.60)
            large=percentile(measured,.90)
            items={}
            for item in makers.values():
                count=item['works']
                if not count:continue
                tier='large' if count>=large else 'medium' if count>=medium else 'small'
                items[str(item['id'])]={**item,'tier':tier,'prefixes':item['prefixes'].most_common(),
                                        'labels':item['labels'].most_common(),'label_ids':item['label_ids'].most_common()}
            with read_r18(path) as con:
                links=small_maker_links(con,items)
                if revision!=source_stamp(path):
                    raise StudioError('分析期间 R18 已更新，请重新识别',409)
            self.save(self.analysis,{'version':1,'items':items,'source':revision,'unclassified_works':unknown,'small_maker_links':links,
                                     'thresholds':{'medium':medium,'large':large},
                                     'scanned_at':datetime.now(timezone.utc).isoformat()})
            return {'manufacturers':len(items),'unclassified_works':unknown}
        finally:
            LOCK.release()

    def report(self,q,page):
        state=self.load(self.analysis,('items',),reference=True) or {'items':{}}
        token=folded(q)
        rows=[item for item in state['items'].values() if not token or
              any(token in folded(value) for value in (item['name'],item['name_en'],*(p[0] for p in item['prefixes']),*(p[0] for p in item['labels'])))]
        rows.sort(key=lambda item:(-item['works'],item['id']))
        return {**paginate(rows,page),'scanned_at':state.get('scanned_at'),'thresholds':state.get('thresholds'),
                'unclassified_works':state.get('unclassified_works',0)}
