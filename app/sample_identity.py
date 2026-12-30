"""Evidence-based sample identity; manufacturer CID prefixes never become display IDs."""
import re,unicodedata
from urllib.parse import urlsplit
from .metasources.sample_images import local_gallery,local_galleries

def display_identity(value):
    text=unicodedata.normalize('NFKC',str(value or '')).upper().strip()
    text=re.sub(r'[‐‑‒–—−_\s]+','-',text)
    # Only these documented display families use numeric padding equivalence.
    ordinary=re.fullmatch(r'([A-Z]{2,10})-?(\d{1,8})',text)
    if ordinary:return ('commercial',ordinary[1],int(ordinary[2]))
    # Numeric maker/series prefixes and FC2/date identifiers retain their digits.
    return ('literal',text)

def display_matches(a,b):return bool(a and b and display_identity(a)==display_identity(b))

def image_cid(url):
    p=urlsplit(url)
    if p.hostname not in {'pics.dmm.co.jp','pics.dmm.com'}:return ''
    match=re.fullmatch(r'/(?:digital/(?:video|amateur)|mono/movie/adult)/([^/]+)/[^/]+',p.path)
    return match[1] if match else ''

def local_records(options,code):
    from .private_sources import read_r18
    from .metasources.r18local import picture_rows
    with read_r18(options['database_path']) as con:
        rows=picture_rows(con,code)
        return [{'input_code':code,'source':'r18local','record_id':r['record_rowid'],'record_code':r['dvd_id'] or code,'record_cid':r['content_id'],
                 'sample_urls':urls,**({'mapping_basis':'内容 ID 与标准化番号一致，已核对 R18 本地记录'} if not r['dvd_id'] else {})}
                for r in rows if not r['dvd_id'] or display_matches(code,r['dvd_id'])
                for urls in (local_galleries(r) or [[]])]

def evaluate(code,url,records):
    result={'input_code':code,'record_code':'','record_cid':'','image_cid':image_cid(url),'identity_status':'pending','identity_basis':'缺少已核对作品记录及其原始剧照列表'}
    for record in records:
        if url not in record.get('sample_urls',[]):continue
        result.update({k:record.get(k,'') for k in ('record_id','record_code','record_cid','source')})
        for field in ('database_code','mapping_basis'):
            if field in record:result[field]=record[field]
        if not display_matches(code,record.get('record_code')):
            return dict(result,identity_status='conflict',identity_basis='来源记录的作品番号与输入番号冲突')
        return dict(result,identity_status='verified',identity_basis='输入番号精确匹配来源作品记录；图片明确列于该记录原始剧照列表（CID 与图片目录允许由原记录映射）')
    # Without a record, a demonstrably different simple CID is a conflict, never a guessed match.
    cid=result['image_cid']
    if re.fullmatch(r'[A-Za-z]{2,10}\d+',cid) and not display_matches(code,cid):
        result.update(identity_status='conflict',identity_basis='官方图片目录明确指向不同作品，且无来源记录证明映射')
    return result


def corroborate_local(options,code,public_record):
    """Resolve missing dvd_id only by unique title + runtime + maker + cast evidence.

    The CID is read from the matching row, never synthesized from the display code.
    Different release dates across physical/digital services are retained, not rewritten.
    """
    from .private_sources import read_r18
    from .metasources.r18local import image_url
    if not display_matches(code,public_record.get('record_code')):return []
    fields=public_record.get('corroboration') or {};title=fields.get('title_ja','').strip()
    duration=re.fullmatch(r'\s*(\d+)\s*(?:分[钟鐘]?|minutes?|mins?)?\s*',str(fields.get('duration','')),re.I)
    studio=fields.get('studio','').strip();actors=set(fields.get('actors') or [])
    if not title or not duration or not studio or not actors:return []
    with read_r18(options['database_path']) as con:
        titles=list(dict.fromkeys([title,*fields.get('title_variants',[])]))[:10]
        rows=con.execute('SELECT rowid AS record_rowid,* FROM derived_video WHERE content_id IN (SELECT v.content_id FROM derived_video_actress v JOIN derived_actress a ON a.id=v.actress_id WHERE a.name_kanji IN ('+','.join('?' for _ in actors)+')) AND title_ja IN ('+','.join('?' for _ in titles)+') AND runtime_mins=? LIMIT 5',[*actors,*titles,int(duration[1])]).fetchall()
        if len(rows)>=5:return []
        matched=[]
        for r in rows:
            if r['dvd_id'] and not display_matches(code,r['dvd_id']):continue
            maker=con.execute('SELECT name_ja FROM derived_maker WHERE id=?',(r['maker_id'],)).fetchone()
            cast={a[0] for a in con.execute('SELECT a.name_kanji FROM derived_actress a JOIN derived_video_actress v ON v.actress_id=a.id WHERE v.content_id=?',(r['content_id'],))}
            if not maker or maker[0]!=studio or not actors.intersection(cast):continue
            matched.append({'input_code':code,'source':'r18local','record_id':r['record_rowid'],'database_code':r['dvd_id'],
                'record_code':code,'record_cid':r['content_id'],'sample_urls':local_gallery(r),
                'corroboration':{'source_url':public_record.get('record_id'),'title_ja':r['title_ja'],'duration':int(duration[1]),'studio':studio,'actors':sorted(actors.intersection(cast))},
                'mapping_basis':'已收录公开作品番号已核对；仅移除标题中的同号番号及已知演员尾注，与唯一 R18 记录的日文标题、时长、厂商、演员完全一致'})
        return matched if len(matched)==1 else []


def local_work_evidence(db,code):
    """Existing source metadata can corroborate a null-dvd_id row, without web requests."""
    import json
    with db.connect() as con:
        row=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
        if not row:return None
        w=dict(row)
        try:overrides=json.loads(w.get('metadata_overrides') or '{}')
        except ValueError:return None
        if any(k in overrides for k in ('title','title_ja','duration','studio','performers')):return None
        sources=con.execute('SELECT source,detail_url FROM work_sources WHERE code=?',(code,)).fetchall()
        url=next((s['detail_url'] for s in sources if str(s['detail_url']).startswith(('https://','http://'))),'')
        if not url:return None
        actors=[]
        try:actors.extend(json.loads(w.get('performers_json') or '[]'))
        except ValueError:return None
        for a in con.execute('SELECT a.name,a.name_ja,p.stage_name FROM actors a JOIN actor_works aw ON aw.actor_id=a.id LEFT JOIN actor_profiles p ON p.actor_id=a.id WHERE aw.code=?',(code,)):
            actors.extend(n for n in a if n)
        for a in con.execute('SELECT s.source_name FROM actor_sources s JOIN actor_works aw ON aw.actor_id=s.actor_id WHERE aw.code=?',(code,)):actors.append(a[0])
    actors=list(dict.fromkeys(n.strip() for n in actors if isinstance(n,str) and n.strip()))
    title=(w.get('title_ja') or '').strip()
    if not title or not actors:return None
    variants=[title]
    leading=re.match(r'^([A-Za-z]{2,10}[-_]?\d{2,8})\s*',title)
    if leading and display_matches(leading[1],code):variants.append(title[leading.end():].strip())
    for value in list(variants):
        for actor in sorted(actors,key=len,reverse=True):
            if value.endswith(' '+actor):variants.append(value[:-len(actor)].strip())
    return {'record_code':code,'record_id':url,'source':'local_public_metadata','corroboration':{
        'title_ja':variants[-1],'title_variants':list(dict.fromkeys(variants)),'duration':w.get('duration',''),'studio':w.get('studio',''),'actors':actors}}
