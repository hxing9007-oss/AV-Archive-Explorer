"""Verified DMM full-size counterpart, preserving the existing image on any failure.

Filename normalization follows Javinizer's NormalizeDMMScreenshotURL:
https://github.com/javinizer/javinizer-go/blob/main/internal/imageutil/screenshot.go
Only a declared sample's same product and same sample number are considered.
"""
import hashlib,json,re,time
from urllib.parse import urlsplit,urlunsplit
from uuid import uuid4
from .metasources.identity import same_code
from .sample_validation import validate,static_preview
from .metasources.budget_context import CANCEL


def full_size_url(url,code,identity=None):
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in {'pics.dmm.co.jp','pics.dmm.com'} or p.query or p.fragment:return ''
    match=re.fullmatch(r'(/digital/(?:video|amateur)/([^/]+)/)([^/]+)-(\d+)\.(jpg|jpeg|png|webp)',p.path,re.I)
    if not match or match[2]!=match[3]:return ''
    if not same_code(match[2],code) and not (identity and identity.get('identity_status')=='verified' and identity.get('image_cid')==match[2]):return ''
    return urlunsplit((p.scheme,p.netloc,match[1]+match[3]+'jp-'+match[4]+'.'+match[5],p.query,''))


def upgrade(store,row,fallback,locked=False):
    try:d=json.loads(row.get('diagnostics_json') or '{}')
    except ValueError:d={}
    url=full_size_url(row['url'],row['code'],d)
    if not url or row['width']>=480 and row['height']>=300 or not store.settings.get().download_images:return fallback
    if time.time()-float(d.get('quality_checked_at') or 0)<86400:return fallback
    cancelled=CANCEL.get() or store.cancel
    acquired=False;token=CANCEL.set(cancelled)
    check={'url':url,'checked_at':time.time()};d['quality_checked_at']=check['checked_at']
    try:
        if not locked:
            while not store.downloads.acquire(timeout=.2):
                if cancelled.is_set():return fallback
            acquired=True
        if cancelled.is_set():return fallback
        raw,headers,_=store.http().get(url,15*1024*1024,headers={'Referer':'https://www.dmm.co.jp/','Accept':'image/*'})
        diag={'source':row['source'],'url':row['url'],'downloaded_url':url,'http_status':200,'content_type':headers.get('Content-Type') or headers.get('content-type',''),
              'match_evidence':'同作品、同剧照序号的官方原图地址'}
        for key in ('identity_record','input_code','record_id','record_code','record_cid','image_cid','identity_status','identity_basis'):
            if key in d:diag[key]=d[key]
        mime,w,h,pixels=validate(raw,diag,True);check.update(width=w,height=h,download_bytes=len(raw))
        if cancelled.is_set():return fallback
        if w*h<=row['width']*row['height'] or min(w,h)<min(row['width'],row['height']):
            check['message']='候选原图未比现有图片清晰，已保留原缓存';return fallback
        raw,converted=static_preview(raw,diag['actual_format']);mime=converted or mime
        digest=hashlib.sha256(raw).hexdigest();path=fallback[0]
        with store.db.maintenance_lock,store.db.connect() as con:
            current=con.execute('SELECT sha256 FROM work_samples WHERE code=? AND position=?',(row['code'],row['position'])).fetchone()
            if not current or current[0]!=row['sha256']:return fallback
            duplicate=con.execute("SELECT 1 FROM work_samples WHERE code=? AND position<>? AND pixel_hash=? AND state='complete'",(row['code'],row['position'],pixels)).fetchone()
            if duplicate:check['message']='候选原图与其他剧照重复，已保留原缓存';return fallback
            if not path.resolve().is_relative_to(store.root.resolve()):return fallback
            tmp=path.with_name(uuid4().hex+'.part')
            try:tmp.write_bytes(raw);tmp.replace(path)
            finally:tmp.unlink(missing_ok=True)
            diag.update(quality_checked_at=check['checked_at'],quality_upgrade={'from':[row['width'],row['height']],'to':[w,h]},reason='已验证并更新为官方高清原图')
            con.execute("UPDATE work_samples SET mime=?,width=?,height=?,byte_size=?,sha256=?,pixel_hash=?,quality=?,diagnostics_json=?,error='',failure_kind='' WHERE code=? AND position=?",(mime,w,h,len(raw),digest,pixels,diag['quality'],json.dumps(diag,ensure_ascii=False),row['code'],row['position']))
        return path,mime
    except Exception as error:
        check['message']=str(error)[:250];return fallback
    finally:
        if 'message' in check and not cancelled.is_set():
            d['quality_check']=check
            with store.db.connect() as con:con.execute('UPDATE work_samples SET diagnostics_json=? WHERE code=? AND position=? AND sha256=?',(json.dumps(d,ensure_ascii=False),row['code'],row['position'],row['sha256']))
        CANCEL.reset(token)
        if acquired:store.downloads.release()
