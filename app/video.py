"""Local, user-supplied video index. No private cloud API or login credentials."""
from __future__ import annotations

import csv
import hashlib
import io
import ipaddress
import json
from pathlib import Path
import re
import socket
import unicodedata
from urllib.parse import urljoin, urlsplit

from curl_cffi import CurlOpt, requests

from .database import now

VIDEO_EXTENSIONS = {'.mp4', '.m4v', '.mkv', '.avi', '.ts', '.m2ts', '.mov', '.wmv', '.webm', '.flv', '.mpg', '.mpeg', '.m3u8'}
STATUSES = {'unverified', 'page_reachable', 'media_ready', 'playable', 'login_required', 'expired', 'unavailable', 'playback_failed'}


def init_video_schema(con):
    con.executescript('''
        CREATE TABLE IF NOT EXISTS video_files (
            id INTEGER PRIMARY KEY, identity TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, file_id TEXT NOT NULL DEFAULT '', code TEXT NOT NULL DEFAULT '',
            official_url TEXT NOT NULL DEFAULT '', media_url TEXT NOT NULL DEFAULT '',
            media_type TEXT NOT NULL DEFAULT 'auto', user_id TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL DEFAULT 0, provenance TEXT NOT NULL DEFAULT 'manual',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            verification_status TEXT NOT NULL DEFAULT 'unverified',
            verification_message TEXT NOT NULL DEFAULT '', verified_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_video_code ON video_files(code);
        CREATE TABLE IF NOT EXISTS work_video_links (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,
            video_id INTEGER NOT NULL REFERENCES video_files(id) ON DELETE CASCADE,
            binding_method TEXT NOT NULL, associated_at TEXT NOT NULL,
            UNIQUE(code, video_id)
        );
        CREATE INDEX IF NOT EXISTS idx_video_links_code ON work_video_links(code);
    ''')


def codes_in_name(name):
    text = unicodedata.normalize('NFKC', str(name)).upper()
    text = re.sub(r'FC2[\s_-]*(?:PPV[\s_-]*)?(\d{5,8})', r'FC2-PPV-\1', text)
    found = re.findall(r'(?<![A-Z0-9])(?:FC2-PPV-\d{5,8}|[A-Z]{2,10}[\s_-]*\d{2,7})(?!\d)', text)
    result = []
    for value in found:
        if value.startswith('FC2-PPV-'): code = value
        else:
            match = re.fullmatch(r'([A-Z]{2,10})[\s_-]*(\d{2,7})', value)
            if match[1] in {'H', 'X', 'HD', 'HEVC', 'H264', 'H265', 'AVC', 'FPS'}: continue
            code = match[1]+'-'+match[2]
        if code not in result: result.append(code)
    return result


def code_key(code):
    return re.sub(r'[^A-Z0-9]', '', unicodedata.normalize('NFKC', str(code)).upper())


def checked_url(value, official=False):
    value = str(value or '').strip()
    if not value: return ''
    if len(value) > 8192 or any(ord(c) < 32 for c in value) or '\\' in value:
        raise ValueError('链接格式无效')
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as error: raise ValueError('链接端口或主机格式无效') from error
    if parts.scheme not in {'https', 'http'} or not parts.hostname or parts.username or parts.password:
        raise ValueError('仅支持不含用户名密码的 HTTP/HTTPS 链接')
    return value


def clean_record(item):
    if not isinstance(item, dict): raise ValueError('每条文件记录必须是对象')
    def field(*keys): return next((str(item[key]).strip() for key in keys if item.get(key) is not None and str(item[key]).strip()), '')
    name = field('name', 'filename', 'file_name', '文件名称', '文件名')
    if not name or len(name) > 1000 or any(ord(c)<32 for c in name): raise ValueError('请填写有效的视频文件名（最长 1000 字符）')
    if Path(name).suffix.lower() not in VIDEO_EXTENSIONS: raise ValueError('不支持此文件扩展名，请填写真实视频文件名')
    official = checked_url(field('official_url', 'url', 'file_link', 'share_url', '云盘链接'), True)
    media = checked_url(field('media_url', 'stream_url', '媒体直链'))
    media_type = field('media_type') or 'auto'
    if media_type not in {'auto','mp4','hls','webm'}: raise ValueError('媒体类型无效')
    file_id, user_id = field('file_id', 'id', '文件ID'), field('user_id')
    for value in (file_id,user_id):
        if value and not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',value): raise ValueError('文件 ID 或用户 ID 格式无效')
    extracted = codes_in_name(name)
    code = field('code', '番号').upper() or (extracted[0] if len(extracted)==1 else '')
    if code and not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{1,79}',code): raise ValueError('番号格式无效')
    try: size = max(0,int(item.get('size',0) or 0))
    except (ValueError,TypeError): raise ValueError('文件大小须为字节整数')
    if size > 2**63-1: raise ValueError('文件大小超出范围')
    return dict(name=name,file_id=file_id,user_id=user_id,code=code,official_url=official,media_url=media,
                media_type=media_type,size=size)


class LinkVerifier:
    """Bounded, credential-free probes. DNS is pinned and private addresses/redirects refused."""
    def fetch(self, url):
        from .metadata import PublicFetcher,MetadataError
        url=checked_url(url);fetcher=PublicFetcher(timeout=8);fetcher.probe=True
        host=urlsplit(url).hostname
        try:address=ipaddress.ip_address(host)
        except ValueError:address=None
        if host in {'localhost','localhost.localdomain'} or address and not address.is_global:raise ValueError('验证不访问本机、内网或保留地址')
        observed={'status':200}
        def status(target,code,headers):observed['status']=code
        fetcher.observe_response=status
        try:
            raw,headers,_=fetcher.fetch(url,512,request_headers={'Range':'bytes=0-511'})
            return observed['status'],{k.lower():v for k,v in headers.items()},raw
        except MetadataError as caught:
            if caught.status in {401,403,404,410,429}:return caught.status,{},b''
            raise

    def check(self, record):
        media=bool(record['media_url']); url=record['media_url'] or record['official_url']
        if not url: return {'status':'unverified','message':'仅有文件名，尚未填写官方链接或合法媒体直链'}
        try: status,headers,body=self.fetch(url)
        except Exception:
            return {'status':'unavailable','message':'无法安全连接或验证此链接；请在官方页面核对并重新绑定'}
        if status in {401,403}: return {'status':'login_required','message':'需要登录、链接签名已失效或平台拒绝访问；请到官方页面确认'}
        if status in {404,410}: return {'status':'expired','message':'链接已失效或文件不存在，请修改关联'}
        if status>=400: return {'status':'unavailable','message':f'链接返回 HTTP {status}'}
        if not media: return {'status':'page_reachable','message':'官方页面可连接；登录、提取码和文件权限仍需在官方页面确认'}
        kind=headers.get('content-type','').split(';')[0].lower()
        stripped=body.lstrip()
        if b'<html' in body.lower() or stripped.startswith(b'<!DOCTYPE') or kind in {'text/html','application/json'}:
            return {'status':'unavailable','message':'此地址返回网页或接口数据，不是可播放媒体'}
        hls=stripped.startswith(b'#EXTM3U')
        mp4=len(body)>=8 and body[4:8]==b'ftyp'
        webm=body.startswith(b'\x1a\x45\xdf\xa3')
        if not (hls or mp4 or webm): return {'status':'unavailable','message':'未检测到支持的 MP4、WebM 或 HLS 媒体内容'}
        message='媒体头可读取；实际播放、编码和跨域仍以播放器结果为准'
        if mp4 and status!=206 and headers.get('accept-ranges','').lower()!='bytes': message+='；服务器未确认 Range，拖动进度可能受限'
        if hls and not headers.get('access-control-allow-origin'): message+='；HLS 未声明 CORS，跨域播放可能失败'
        return {'status':'media_ready','message':message,'media_type':'hls' if hls else 'mp4' if mp4 else 'webm'}




class VideoLibrary:
    def __init__(self, db, verifier=None):
        self.db=db; self.verifier=verifier or LinkVerifier()

    @staticmethod
    def public(row):
        result=dict(row); result['has_media']=bool(result.pop('media_url','')) or bool(result.get('local_path')); result.pop('identity',None)
        result['native_target']=False
        result.pop('user_id',None)
        result['source_kind']='retired' if result.get('source_id') else 'local' if result.get('local_path') else 'manual'
        return result

    def require_work(self,code):
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM works WHERE code=? COLLATE NOCASE',(code,)).fetchone()
            if not row: raise LookupError('作品不存在')
            work=dict(row)
            work['actors']=[dict(actor) for actor in con.execute('''SELECT a.id,COALESCE(NULLIF(a.custom_name,''),NULLIF(a.name_zh,''),a.name) AS name,
                a.name_ja FROM actors a JOIN actor_works aw ON a.id=aw.actor_id WHERE aw.code=?''',(row['code'],))]
            work['genres']=[item[0] for item in con.execute('SELECT COALESCE(l.zh,t.name) FROM work_terms t LEFT JOIN term_labels l ON t.name=l.original WHERE t.code=?',(row['code'],))]
            work['series_label']=self.db.metadata_label(con,'series',row['series']) if row['series'] else None
            work['studio_label']=self.db.metadata_label(con,'studio',row['studio']) if row['studio'] else None
            return work

    def file(self,video_id):
        with self.db.connect() as con:
            row=con.execute('SELECT * FROM video_files WHERE id=?',(video_id,)).fetchone()
            if not row: raise LookupError('视频记录不存在')
            return dict(row)

    def save_file(self,raw,video_id=None,provenance='manual',con=None):
        record=clean_record(raw)
        identity=hashlib.sha256((record['official_url']+'\n'+record['file_id']+'\n'+record['name']).encode()).hexdigest()
        if con is None:
            with self.db.connect() as connection: return self.save_file(raw,video_id,provenance,connection)
        if video_id:
            old=con.execute('SELECT id FROM video_files WHERE id=?',(video_id,)).fetchone()
            if not old: raise LookupError('视频记录不存在')
            record.update(identity=identity,updated_at=now())
            con.execute('UPDATE video_files SET '+','.join(key+'=?' for key in record)+",verification_status='unverified',verification_message='',verified_at=NULL WHERE id=?",[*record.values(),video_id])
        else:
            con.execute('''INSERT INTO video_files(identity,name,file_id,user_id,code,official_url,media_url,media_type,size,provenance,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(identity) DO NOTHING''',
                (identity,record['name'],record['file_id'],record['user_id'],record['code'],record['official_url'],record['media_url'],record['media_type'],record['size'],provenance,now(),now()))
            video_id=con.execute('SELECT id FROM video_files WHERE identity=?',(identity,)).fetchone()[0]
        return video_id

    def import_list(self,text,format):
        text=text.lstrip('\ufeff')
        try:
            rows=json.loads(text) if format=='json' else list(csv.DictReader(io.StringIO(text)))
            if isinstance(rows,dict): rows=rows.get('files')
            if not isinstance(rows,list) or not rows: raise ValueError('清单须为非空 JSON 数组或带表头的 CSV')
            if len(rows)>10000: raise ValueError('每次最多导入 10000 条')
            # Validate all rows first: a bad row must not cause a partial import.
            for index,row in enumerate(rows,1):
                try: clean_record(row)
                except ValueError as error: raise ValueError(f'第 {index} 条：{error}') from error
        except (json.JSONDecodeError,csv.Error): raise ValueError('无法解析文件清单，请检查 JSON/CSV 格式')
        with self.db.connect() as con:
            before=con.execute('SELECT COUNT(*) FROM video_files').fetchone()[0]
            ids=[self.save_file(row,provenance='import',con=con) for row in rows]
            added=con.execute('SELECT COUNT(*) FROM video_files').fetchone()[0]-before
        return {'imported':len(ids),'added':added,'existing':len(ids)-added,'message':'清单已导入；候选不会自动绑定，请到作品中确认文件'}

    def candidates(self,code):
        self.require_work(code); target=code_key(code); result=[]
        with self.db.connect() as con:
            for row in con.execute('SELECT * FROM video_files'):
                keys=codes_in_name(row['name']); matches=[value for value in keys if code_key(value)==target]
                declared=code_key(row['code'])==target
                if not matches and not declared: continue
                conflicting=bool(row['code']) and bool(keys) and not any(code_key(value)==code_key(row['code']) for value in keys)
                ambiguous=len(keys)>1 or conflicting
                score=65 if ambiguous else 100 if row['name'].rsplit('.',1)[0].upper()==code.upper() else 96 if matches else 85
                item=self.public(row);item.update(score=score,ambiguous=ambiguous,
                    reason='文件名含多个番号或与清单番号冲突，请核对' if ambiguous else '文件名番号精确匹配' if matches else '清单声明的番号匹配；请核对文件')
                result.append(item)
        return sorted(result,key=lambda item:(-item['score'],item['name'].casefold(),item['id']))

    def bindings(self,code):
        self.require_work(code)
        with self.db.connect() as con:
            return [self.public(row) for row in con.execute('''SELECT v.*,l.id AS link_id,l.binding_method,l.associated_at
                FROM work_video_links l JOIN video_files v ON v.id=l.video_id WHERE l.code=? COLLATE NOCASE ORDER BY l.id''',(code,))]

    def bind(self,code,video_id,replace=False,method='manual'):
        code=self.require_work(code)['code'];self.file(video_id)
        with self.db.connect() as con:
            if replace: con.execute('DELETE FROM work_video_links WHERE code=?',(code,))
            con.execute('''INSERT INTO work_video_links(code,video_id,binding_method,associated_at) VALUES(?,?,?,?)
                ON CONFLICT(code,video_id) DO NOTHING''',(code,video_id,method,now()))
        return self.bindings(code)

    def linked_file(self,code,link_id):
        code=self.require_work(code)['code']
        with self.db.connect() as con:
            row=con.execute('''SELECT v.* FROM video_files v JOIN work_video_links l ON l.video_id=v.id
                WHERE l.id=? AND l.code=?''',(link_id,code)).fetchone()
            if not row: raise LookupError('关联不存在或已经解除')
            return dict(row)

    def verify(self,video_id):
        record=self.file(video_id); result=self.verifier.check(record)
        self.report(video_id,result['status'],result['message'])
        return result

    def report(self,video_id,status,message=''):
        self.file(video_id)
        if status not in STATUSES: raise ValueError('验证状态无效')
        with self.db.connect() as con:
            con.execute('UPDATE video_files SET verification_status=?,verification_message=?,verified_at=? WHERE id=?',
                        (status,message[:600],now(),video_id))

    def status(self):
        with self.db.connect() as con:
            count=con.execute('SELECT COUNT(*) FROM video_files WHERE source_id IS NULL').fetchone()[0]
            linked=con.execute('SELECT COUNT(DISTINCT code) FROM work_video_links').fetchone()[0]
        return {'mode':'local','api_connected':False,'file_count':count,'linked_works':linked,'native_detected':False}
