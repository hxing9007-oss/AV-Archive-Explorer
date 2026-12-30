"""Indexed, read-only queries against the user's own R18 offline database."""
import logging
import re
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from urllib.parse import quote
from .base import ActorCredit,SourceRecord,SourceError
from .identity import query_code
from ..language import match_key
from ..private_sources import read_r18
from ..studio_common import StudioError
from ..code_aliases import variants
from .sample_images import image_urls,local_gallery

CODE_KEY="upper(replace(replace(replace(COALESCE(dvd_id,''),'-',''),'_',''),' ',''))"
PICTURE_FIELDS=('jacket_full_url','jacket_thumb_url','gallery_full_first','gallery_full_last','gallery_thumb_first','gallery_thumb_last')
LOGGER=logging.getLogger('av.online')
_CATALOG_ROWS=OrderedDict()
_CATALOG_LOCK=Lock()


def catalog_row_ids(con,path,kind,identity,base):
    stamp=Path(path).stat()
    key=(str(path),kind,identity,stamp.st_ino,stamp.st_mtime_ns,stamp.st_size)
    with _CATALOG_LOCK:
        if key in _CATALOG_ROWS:
            _CATALOG_ROWS.move_to_end(key)
            return _CATALOG_ROWS[key]
    ids=tuple(row[0] for row in con.execute(
        'WITH chosen AS (SELECT MAX(w.rowid) AS rid'+base+
        ' GROUP BY w.dvd_id) SELECT w.rowid FROM derived_video w JOIN chosen c ON c.rid=w.rowid ORDER BY w.release_date DESC,w.rowid DESC',
        (int(identity),)))
    # Large one-off catalogues do not crowd out the pages currently in use.
    if len(ids)<=20000:
        with _CATALOG_LOCK:
            _CATALOG_ROWS[key]=ids
            _CATALOG_ROWS.move_to_end(key)
            while len(_CATALOG_ROWS)>16:_CATALOG_ROWS.popitem(last=False)
    return ids


def picture_rows(con,code):
    from ..sample_identity import display_identity,display_matches,image_cid
    normalized=query_code(code)
    keys=[re.sub(r'[-_\s]','',v.upper()) for v in variants(code)]
    identity=display_identity(normalized)
    cid_keys=[]
    if identity[0]=='commercial':
        prefix,number=identity[1:]
        forms=[prefix+str(number).zfill(width) for width in range(1,9)]
        keys.extend(forms)
        cid_keys=list(dict.fromkeys([*(v.lower() for v in forms),*forms]))
    keys=list(dict.fromkeys(keys))
    fields={r[1] for r in con.execute('PRAGMA table_info(derived_video)')}
    if not {'dvd_id','content_id'}<=fields:return []
    def rank(row):
        dvd=row['dvd_id'] or ''
        cid=row['content_id'] or ''
        exact=dvd.strip().upper()==normalized
        rental=bool(re.search(r'\dr$',cid,re.I))
        digital='service_code' in fields and row['service_code']=='digital'
        return (digital,not rental,exact,bool(dvd),row['record_rowid'])
    rows={};cid_only={}
    for expression,values in ((CODE_KEY+' COLLATE NOCASE',keys),('content_id',cid_keys)):
        if not values:continue
        for row in con.execute('SELECT rowid AS record_rowid,* FROM derived_video WHERE '+expression+
                              ' IN ('+','.join('?' for _ in values)+') LIMIT 30',values):
            dvd=row['dvd_id']
            if dvd:
                if not display_matches(normalized,query_code(dvd)):continue
            else:
                if expression=='content_id' and display_matches(normalized,row['content_id']):
                    cid_only[row['record_rowid']]=row
                continue
            rows[row['record_rowid']]=row
    # A standalone exact CID can be used only if it is unambiguous. When a
    # numbered edition exists, a blank-DVD candidate must be corroborated below.
    if not rows and len(cid_only)==1:return list(cid_only.values())
    rows=sorted(rows.values(),key=rank,reverse=True)
    if not {'title_ja','maker_id'}<=fields:return rows
    # Some offline digital rows declare no DVD ID. A numbered edition may
    # explicitly link to its digital CID through official gallery endpoints.
    known={row['content_id'] for row in rows}
    linked={}
    for row in rows:
        if not display_matches(code,row['dvd_id']) or not row['title_ja'] or not row['maker_id']:continue
        for field in PICTURE_FIELDS[2:]:
            cid=image_cid(image_url(row[field])) if field in fields else ''
            if not cid or cid in known or not display_matches(code,cid):continue
            for candidate in con.execute('SELECT rowid AS record_rowid,* FROM derived_video WHERE content_id=? LIMIT 8',(cid,)):
                if (not candidate['dvd_id'] and row['maker_id']==candidate['maker_id']
                        and row['title_ja'].strip()==(candidate['title_ja'] or '').strip()):
                    linked[candidate['record_rowid']]=candidate
    return sorted([*linked.values(),*rows],key=rank,reverse=True)


def image_url(value,portrait=False):
    value=(value or '').strip()
    if value.startswith(('https://','http://')):return value
    path=value.lstrip('/')
    if portrait and re.fullmatch(r'[A-Za-z0-9_.-]+',path):path='mono/actjpgs/'+path
    if not re.fullmatch(r'(?:digital|mono)/[A-Za-z0-9_./-]+',path) or '..' in path.split('/'):return ''
    return 'https://pics.dmm.co.jp/'+path+('' if re.search(r'\.(?:jpg|jpeg|png|webp)$',path,re.I) else '.jpg')


def actor_credit(row,kind):
    values=list(dict.fromkeys(row[k] for k in ('name_kanji','name_romaji','name_kana') if k in row.keys() and row[k]))
    if not values:return None
    return ActorCredit(name=values[0],aliases=values[1:],avatar_url=image_url(row['image_url'],True) if 'image_url' in row.keys() else '',
                       external_id=kind+':'+str(row['id']),source='r18local')


class R18Local:
    key='r18local';name='R18 私人资料库';capabilities={'code','title','actor','actor_works','actor_catalog'}
    def __init__(self,options,client=None):self.options=options;self.path=options['database_path'];self.base='https://r18.dev'

    def read(self):return read_r18(self.path)

    def record(self,con,row,wanted=None):
        code=query_code(wanted or row['dvd_id']);content=row['content_id'];actors=[]
        for kind,entity,link,field in [('actress','derived_actress','derived_video_actress','actress_id'),('actor','derived_actor','derived_video_actor','actor_id')]:
            for a in con.execute(f'SELECT DISTINCT a.* FROM {entity} a JOIN {link} l ON l.{field}=a.id WHERE l.content_id=? ORDER BY a.id',(content,)):
                credit=actor_credit(a,kind)
                if credit:actors.append(credit)
        genres=[]
        for g in con.execute('SELECT DISTINCT c.* FROM derived_category c JOIN derived_video_category l ON l.category_id=c.id WHERE l.content_id=?',(content,)):
            if g['name_ja'] or g['name_en']:genres.append(g['name_ja'] or g['name_en'])
        def label(table,field):
            value=con.execute('SELECT name_ja,name_en FROM '+table+' WHERE id=? LIMIT 1',(row[field],)).fetchone()
            return (value[0] or value[1] or '') if value else ''
        directors=[]
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='derived_director'").fetchone():
            directors=[r[0] or r[1] or '' for r in con.execute('SELECT DISTINCT d.name_kanji,d.name_romaji FROM derived_director d JOIN derived_video_director l ON l.director_id=d.id WHERE l.content_id=?',(content,))]
        full=image_url(row['jacket_full_url']);thumb=image_url(row['jacket_thumb_url'])
        cover=full or thumb
        samples=local_gallery(row)
        return SourceRecord(code=code,title=row['title_ja'] or row['title_en'] or '',release_date=row['release_date'] or '',duration=str(row['runtime_mins'] or ''),
            studio=label('derived_maker','maker_id'),publisher=label('derived_label','label_id'),series=label('derived_series','series_id'),
            director=' / '.join(n for n in directors if n),description=row['comment_ja'] or row['comment_en'] or '',cover_url=cover,large_cover_url=full or cover,
            title_en=row['title_en'] or '',description_en=row['comment_en'] or '',description_ja=row['comment_ja'] or '',actors=actors,genres=genres,sample_images=samples,source=self.key,source_url='private-r18://work/'+quote(content,safe=''),original_code=(row['dvd_id'] or '') if row['dvd_id']!=code else '').validated(code)

    def lookup(self,code):
        try:
            with self.read() as con:
                rows=picture_rows(con,code)
                if not rows:raise SourceError('not_found','私人资料库未找到可核对的番号或 CID')
                row=max(rows,key=lambda r:(bool(r['title_ja'] or r['title_en']),
                    not r['dvd_id'] or r['dvd_id'].replace('-','').upper()==code.replace('-','').upper(),
                    r['service_code']=='digital'))
                return self.record(con,row,code)
        except StudioError as error:raise SourceError('source_unavailable',str(error)) from None

    def lookup_samples(self,code):
        from ..sample_identity import local_records
        records=local_records(self.options,code)
        record=next((r for r in records if r['sample_urls']),None)
        if record:return SourceRecord(code=code,title=code,sample_images=record['sample_urls'],sample_identity=record,source=self.key,source_url='private-r18://work/'+quote(record['record_cid'],safe=''))
        if records:raise SourceError('no_samples','私人资料库已匹配作品，但该记录没有剧照字段数据')
        raise SourceError('number_unmapped','私人资料库没有可按番号核对的剧照记录；dvd_id 为空的 CID 记录需经公开作品资料交叉核对')

    def cover_candidates(self,code,diagnose=False):
        with self.read() as con:
            rows=picture_rows(con,code)
        urls=image_urls([image_url(row[key]) for key in ('jacket_full_url','jacket_thumb_url')
                           for row in rows if key in row.keys()])
        LOGGER.info('R18 local cover input=%s normalized=%s matches=%s url_count=%s state=%s',code,query_code(code),
                    [(r['dvd_id'],r['content_id'],tuple(bool(r[f]) if f in r.keys() else False
                        for f in PICTURE_FIELDS[:2])) for r in rows],len(urls),
                    'matched' if urls else 'no_cover' if rows else 'not_found')
        if diagnose and not rows:raise SourceError('not_found','R18 离线库没有可核对的番号或 CID')
        if diagnose and not urls:raise SourceError('no_cover','R18 离线库已匹配作品，但无有效封面 URL')
        return urls

    def actor_search(self,query,page=1):
        terms=list(dict.fromkeys([query.strip(),*self.options.get('_actor_names',[])]))[:10]
        terms=[t for t in terms if t]
        if not terms:raise SourceError('invalid_request','请输入演员姓名')
        patterns=['%'+t.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%' for t in terms]
        credits=[];total=0
        try:
            with self.read() as con:
                for kind,table,fields in [('actress','derived_actress',('name_kanji','name_romaji','name_kana')),('actor','derived_actor',('name_kanji','name_kana'))]:
                    where=' OR '.join(field+" LIKE ? ESCAPE '\\'" for field in fields for _ in patterns);args=patterns*len(fields)
                    exact=' OR '.join(field+' IN ('+','.join('?' for _ in terms)+')' for field in fields)
                    total+=con.execute('SELECT COUNT(*) FROM '+table+' WHERE '+where,args).fetchone()[0]
                    rows=con.execute('SELECT * FROM '+table+' WHERE '+where+' ORDER BY CASE WHEN '+exact+' THEN 0 ELSE 1 END,id LIMIT 20 OFFSET ?',args+terms*len(fields)+[(page-1)*20])
                    for row in rows:
                        credit=actor_credit(row,kind)
                        if credit:credits.append(credit)
            exact_keys={match_key(t) for t in terms}
            credits.sort(key=lambda a:not any(match_key(n) in exact_keys for n in [a.name,*a.aliases]))
            if not credits:raise SourceError('actor_not_found','私人资料库没有匹配的原始姓名或别名')
            return {'actors':credits[:20],'page':page,'total':total,'has_more':page*20<total}
        except StudioError as error:raise SourceError('source_unavailable',str(error)) from None

    def actor_by_id(self,external_id):
        match=re.fullmatch(r'(actress|actor):(\d+)',str(external_id))
        if not match:return None
        kind,identity=match.groups()
        with self.read() as con:
            row=con.execute('SELECT * FROM derived_'+kind+' WHERE id=?',(int(identity),)).fetchone()
            return actor_credit(row,kind) if row else None

    def actor_catalog(self,external_id,names,page=1,*,page_size=100):
        match=re.fullmatch(r'(actress|actor):(\d+)',str(external_id))
        if not match or not 1<=page<=1000 or not 1<=page_size<=300:raise SourceError('invalid_request','私人演员标识或页码无效')
        kind,identity=match.groups();table='derived_'+kind;link='derived_video_'+kind;field=kind+'_id'
        try:
            with self.read() as con:
                actor=con.execute('SELECT * FROM '+table+' WHERE id=?',(int(identity),)).fetchone()
                credit=actor_credit(actor,kind) if actor else None
                keys={match_key(n) for n in names if n}
                if not credit or not any(match_key(n) in keys for n in [credit.name,*credit.aliases]):raise SourceError('mismatch','私人资料库中的演员身份与本地姓名不一致')
                base=f' FROM derived_video w JOIN {link} l ON l.content_id=w.content_id WHERE l.{field}=? AND w.dvd_id IS NOT NULL AND w.dvd_id<>\'\''
                selected=catalog_row_ids(con,self.path,kind,identity,base)
                total=len(selected);page_ids=selected[(page-1)*page_size:page*page_size]
                rows=con.execute('SELECT * FROM derived_video WHERE rowid IN ('+','.join('?' for _ in page_ids)+') ORDER BY release_date DESC,rowid DESC',page_ids).fetchall() if page_ids else []
                genres={r['content_id']:[] for r in rows}
                if rows:
                    for tag in con.execute('SELECT DISTINCT l.content_id,c.name_ja,c.name_en FROM derived_video_category l JOIN derived_category c ON c.id=l.category_id WHERE l.content_id IN('+','.join('?' for _ in rows)+')',[r['content_id'] for r in rows]):
                        label=tag['name_ja'] or tag['name_en']
                        if label:genres[tag['content_id']].append(label)
                items=[{'dvd_id':r['dvd_id'],'content_id':r['content_id'],'title':r['title_ja'] or r['title_en'] or r['dvd_id'],'release_date':r['release_date'] or '', 'cover_url':image_url(r['jacket_full_url']) or image_url(r['jacket_thumb_url']),'genres':genres[r['content_id']]} for r in rows]
                return {'items':items,'total':total,'page':page,'has_more':page*page_size<total}
        except StudioError as error:raise SourceError('source_unavailable',str(error)) from None

    def catalog_detail(self,row):return self.lookup(row.get('dvd_id') or row.get('code') or '')

    def search(self,query,page=1,actor=None):
        if actor:
            result=self.actor_catalog(actor.external_id,[actor.name,*actor.aliases],page)
            return {**result,'records':[self.lookup(row['dvd_id']) for row in result['items']]}
        value='%'+query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        try:
            with self.read() as con:
                rows=con.execute("SELECT * FROM derived_video WHERE dvd_id IS NOT NULL AND (title_ja LIKE ? ESCAPE '\\' OR title_en LIKE ? ESCAPE '\\') ORDER BY rowid LIMIT 21 OFFSET ?",(value,value,(page-1)*20)).fetchall()
                records=[self.record(con,row) for row in rows[:20]]
                return {'records':records,'page':page,'has_more':len(rows)>20}
        except StudioError as error:raise SourceError('source_unavailable',str(error)) from None
