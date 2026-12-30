"""Independent catalogue of manufacturer and prefix associations for the universe settings."""
import hashlib
import json
import os
import re
from functools import lru_cache
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock, RLock
from unicodedata import normalize
from uuid import uuid4

from fastapi import HTTPException, Query
from pydantic import BaseModel, Field

from .config import PROJECT_ROOT, within_project
from .private_sources import PrivateSources, read_r18
from .studio_common import StudioError


DVD_SEPARATED = re.compile(r'([0-9A-Z]+(?:[-_][0-9A-Z]+)*?)[-_][0-9]+(?:[-_][A-Z0-9]+)*', re.ASCII)
DVD_COMPACT = re.compile(r'([0-9A-Z_-]*[A-Z])[0-9]+(?:[-_][A-Z][A-Z0-9]*)*', re.ASCII)
PREFIX = re.compile(r'[0-9A-Z]+(?:-[0-9A-Z]+)*', re.ASCII)
STORE_LOCK = RLock()
SCAN_LOCK = Lock()


@lru_cache(maxsize=3)
def read_candidate_file(path,modified_ns,size):
    return json.loads(path.read_text(encoding='utf-8'))


def folded(value):
    return ''.join(normalize('NFKC', value).casefold().split())


def read_prefix(code):
    if not code:
        return ''
    code = normalize('NFKC', code).strip().upper()
    match = DVD_SEPARATED.fullmatch(code) or DVD_COMPACT.fullmatch(code)
    return clean_prefix(match[1]) if match else ''


def clean_prefix(value):
    value = normalize('NFKC', value).strip().upper().strip('-').replace('_', '-')
    if not value or len(value)>32 or not PREFIX.fullmatch(value) or not re.search('[A-Z]',value):
        return ''
    return value


class PrefixInput(BaseModel):
    prefix: str = Field(max_length=64)
    label: str = Field(default='', max_length=160)
    label_en: str = Field(default='', max_length=160)

    def association(self):
        prefix=clean_prefix(self.prefix)
        if not prefix:
            raise StudioError('番号前缀须包含英文字母，可使用数字和连字符')
        return {'prefix':prefix,'label':clean_name(self.label),'label_en':clean_name(self.label_en)}


class ManufacturerInput(BaseModel):
    maker: str = Field(max_length=160)
    maker_en: str = Field(default='', max_length=160)
    prefixes: list[PrefixInput] = Field(default_factory=list)

    def fields(self):
        maker=clean_name(self.maker)
        if not maker:
            raise StudioError('请填写厂商名称')
        return {'maker':maker,'maker_en':clean_name(self.maker_en),
                'prefixes':unique_prefixes(item.association() for item in self.prefixes)}


def clean_name(value):
    value=value.strip()
    if any(ord(char)<32 for char in value):
        raise StudioError('名称中不能含换行或控制字符')
    return value


def unique_prefixes(associations):
    return list({(row['prefix'],folded(row['label']),folded(row['label_en'])):row for row in associations}.values())


def contains(row,query,keys):
    return any(query in folded(row[key]) for key in keys)


def paginate(rows,page):
    return {'items':rows[(page-1)*30:page*30],'total':len(rows)}


def source_stamp(path):
    stat=path.stat()
    return [str(path), stat.st_mtime_ns, stat.st_size]


def scan_r18(path):
    with read_r18(path) as con:
        stamp=source_stamp(path)
        makers={row[0]: (row[1] or row[2], row[2] or '')
                for row in con.execute('SELECT id,name_ja,name_en FROM derived_maker') if row[1] or row[2]}
        labels={row[0]: (row[1] or row[2], row[2] or '')
                for row in con.execute('SELECT id,name_ja,name_en FROM derived_label') if row[1] or row[2]}
        counts=Counter()
        for code,maker,label in con.execute(
            "SELECT dvd_id,maker_id,label_id FROM derived_video WHERE dvd_id<>'' AND maker_id IS NOT NULL"
        ):
            if maker in makers and (prefix:=read_prefix(code)):
                counts[maker,label if label in labels else None,prefix]+=1
        if stamp!=source_stamp(path):
            raise StudioError('扫描期间 R18 数据库已变更，请重新识别',409)
    rows={}
    for (maker,label,prefix),count in counts.items():
        identity='r18-'+hashlib.sha256(f'{maker}/{label}/{prefix}'.encode()).hexdigest()[:32]
        name,maker_en=makers[maker]
        label_name,label_en=labels.get(label,('',''))
        rows[identity]={'maker':name,'maker_en':maker_en,'label':label_name,'label_en':label_en,
                        'prefix':prefix,'count':count}
    return stamp,rows


class CinemaMappings:
    def __init__(self,db):
        self.legacy=db.data_dir/'cinema_manufacturer_mappings.json'
        self.official=db.data_dir/'cinema_manufacturers.json'
        self.reference=db.data_dir/'cinema_r18_manufacturer_candidates.json'
        self.private=PrivateSources(db)

    def source(self):
        raw=self.private.config()['database_path']
        if not raw:
            return None
        try:
            path=within_project(PROJECT_ROOT / raw)
        except ValueError:
            raise StudioError('R18 数据库必须位于项目目录内') from None
        if path==self.private.db.path.resolve():
            raise StudioError('R18 资料库不能指向正式数据库')
        return path if path.is_file() else None

    @staticmethod
    def load(path,required,*,reference=False):
        try:
            if reference:
                stat=path.stat()
                state=read_candidate_file(path,stat.st_mtime_ns,stat.st_size).copy()
            else:state=json.loads(path.read_text(encoding='utf-8'))
            if state['version']!=1 or not all(isinstance(state[key],dict) for key in required):
                raise ValueError()
            return state
        except FileNotFoundError:
            return None
        except (OSError,ValueError,TypeError,KeyError):
            raise StudioError('无法读取厂商映射文件，现有资料已保留',422) from None

    @staticmethod
    def save(path,state):
        temporary=None
        try:
            with NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,
                                    prefix='cinema-mappings-',suffix='.tmp',delete=False) as stream:
                temporary=Path(stream.name)
                json.dump(state,stream,ensure_ascii=False,separators=(',',':'))
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(path)
        except OSError:
            raise StudioError('保存厂商映射失败，现有资料已保留',500) from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def manufacturers(self):
        state=self.load(self.official,('items',))
        if state is not None:
            return state
        legacy=self.load(self.legacy,('manual',)) or {'manual':{}}
        grouped={}
        for identity,row in legacy['manual'].items():
            key=folded(row['maker'])
            if key not in grouped:
                grouped[key]={'id':identity,'maker':row['maker'],'maker_en':row['maker_en'],'prefixes':[]}
            manufacturer=grouped[key]
            manufacturer['maker_en']=manufacturer['maker_en'] or row['maker_en']
            manufacturer['prefixes'].append({field:row[field] for field in ('prefix','label','label_en')})
        for row in grouped.values():
            row['prefixes']=unique_prefixes(row['prefixes'])
        state={'version':1,'items':{row['id']:row for row in grouped.values()}}
        self.save(self.official,state)
        return state

    def candidates(self):
        state=self.load(self.reference,('auto','overrides'),reference=True)
        if state is not None:
            return state
        legacy=self.load(self.legacy,('auto','overrides'),reference=True) or {'auto':{},'overrides':{}}
        state={key:legacy.get(key) for key in ('auto','overrides','stamp','scanned_at')}
        state['version']=1
        self.save(self.reference,state)
        return state

    def list(self,q,page):
        with STORE_LOCK:
            rows=list(self.manufacturers()['items'].values())
        query=folded(q)
        rows=[row for row in rows if not query or contains(row,query,('maker','maker_en'))
              or any(contains(link,query,('prefix','label','label_en')) for link in row['prefixes'])]
        rows.sort(key=lambda row:folded(row['maker']))
        return paginate(rows,page)

    def list_candidates(self,q,page):
        with STORE_LOCK:
            state=self.candidates()
        path=self.source()
        stamp=source_stamp(path) if path else None
        query=folded(q)
        rows=[]
        for identity in state['auto'].keys() | state['overrides'].keys():
            automatic=state['auto'].get(identity,{})
            row=state['overrides'].get(identity,automatic)
            if row is None or query and not contains(row,query,('maker','maker_en','label','label_en','prefix')):
                continue
            rows.append({**row,'id':identity,'corrected':identity in state['overrides'],'count':automatic.get('count')})
        rows.sort(key=lambda row:(folded(row['maker']),folded(row['label']),row['prefix'],row['id']))
        return {**paginate(rows,page),'source_available':bool(path),
                'needs_scan':bool(stamp and stamp!=state['stamp']),'scanned_at':state['scanned_at']}

    def refresh(self):
        if not SCAN_LOCK.acquire(blocking=False):
            raise StudioError('正在识别 R18 厂商与番号，请稍后查看',409)
        try:
            path=self.source()
            if path is None:
                raise StudioError('请先在系统设置中配置可用的 R18 私人资料库',404)
            stamp,rows=scan_r18(path)
            with STORE_LOCK:
                state=self.candidates()
                state.update(auto=rows,stamp=stamp,scanned_at=datetime.now(timezone.utc).isoformat())
                self.save(self.reference,state)
            return {'identified':len(rows)}
        finally:
            SCAN_LOCK.release()

    def write(self,data,identity=None):
        fields=data.fields()
        with STORE_LOCK:
            state=self.manufacturers()
            existing=state['items']
            if identity and identity not in existing:
                raise StudioError('厂商已经不存在，请刷新列表',404)
            if any(folded(row['maker'])==folded(fields['maker']) for key,row in existing.items() if key!=identity):
                raise StudioError('正式列表中已有同名厂商',409)
            identity=identity or uuid4().hex
            item={'id':identity,**fields}
            existing[identity]=item
            self.save(self.official,state)
        return item

    def delete(self,identity):
        with STORE_LOCK:
            state=self.manufacturers()
            if identity not in state['items']:
                raise StudioError('厂商已经不存在，请刷新列表',404)
            del state['items'][identity]
            self.save(self.official,state)
        return {'deleted':True}


def install_mapping_routes(api,app):
    from .manufacturer_regions import ManufacturerRegions, RegionChange

    def run(method,*args):
        if method in {'report','refresh_analysis'}:
            from .manufacturer_analysis import ManufacturerAnalysis
            settings=ManufacturerAnalysis(app.state.db)
        elif method in {'list_regions','change_region'}:
            settings=ManufacturerRegions(app.state.db)
        else:settings=CinemaMappings(app.state.db)
        try:
            return getattr(settings,method)(*args)
        except StudioError as error:
            raise HTTPException(error.status,str(error)) from None
        except OSError:
            raise HTTPException(409,'本地资料文件暂时无法访问，请稍后再试') from None

    @api.get('/layout-settings/mappings')
    def list_mappings(q:str=Query('',max_length=160),page:int=Query(1,ge=1,le=100000)):
        return run('list',q,page)

    @api.get('/layout-settings/mappings/candidates')
    def list_candidates(q:str=Query('',max_length=160),page:int=Query(1,ge=1,le=100000)):
        return run('list_candidates',q,page)

    @api.post('/layout-settings/mappings/refresh')
    def refresh_mappings():
        return run('refresh')

    @api.get('/layout-settings/manufacturers')
    def manufacturers(q:str=Query('',max_length=160),page:int=Query(1,ge=1,le=100000)):
        return run('report',q,page)

    @api.post('/layout-settings/manufacturers/refresh')
    def analyze_manufacturers():
        return run('refresh_analysis')

    @api.get('/layout-settings/regions')
    def list_regions(q:str=Query('',max_length=160),page:int=Query(1,ge=1,le=100000)):
        return run('list_regions',q,page)

    @api.post('/layout-settings/regions')
    def change_region(data:RegionChange):
        return run('change_region',data)

    @api.post('/layout-settings/mappings')
    def create_mapping(data:ManufacturerInput):
        return run('write',data)

    @api.put('/layout-settings/mappings/{identity}')
    def update_mapping(identity:str,data:ManufacturerInput):
        return run('write',data,identity)

    @api.delete('/layout-settings/mappings/{identity}')
    def delete_mapping(identity:str):
        return run('delete',identity)
