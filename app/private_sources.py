"""Private metadata configuration, kept outside the user's main SQLite database."""
from contextlib import contextmanager
import json
import sqlite3
from pathlib import Path
from threading import RLock
from .config import PROJECT_ROOT,within_project
from .studio_common import StudioError

REQUIRED={
    'derived_video':{'content_id','dvd_id','title_ja','title_en','release_date','runtime_mins','maker_id','label_id','series_id','jacket_full_url','jacket_thumb_url','comment_ja','comment_en','service_code'},
    'derived_actress':{'id','name_kanji','name_kana','name_romaji','image_url'},
    'derived_actor':{'id','name_kanji','name_kana'},
    'derived_category':{'id','name_ja','name_en'},
    'derived_video_actress':{'content_id','actress_id'},'derived_video_actor':{'content_id','actor_id'},
    'derived_video_category':{'content_id','category_id'},
    'derived_maker':{'id','name_ja','name_en'},'derived_label':{'id','name_ja','name_en'},'derived_series':{'id','name_ja','name_en'}}


@contextmanager
def read_r18(path):
    from .r18_storage import access
    with access():
        with _read_r18(path) as connection:yield connection


@contextmanager
def _read_r18(path):
    path=within_project(path)
    if not path.is_file():raise StudioError('私人数据源文件不存在，请检查数据库路径',404)
    con=None
    try:
        con=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=10)
        con.row_factory=sqlite3.Row;con.execute('PRAGMA query_only=ON');con.execute('PRAGMA trusted_schema=OFF')
        con.enable_load_extension(False)
        yield con
    except sqlite3.Error as error:raise StudioError('无法读取 R18 私人资料库：'+str(error),422) from None
    finally:
        if con is not None:con.close()


class PrivateSources:
    def __init__(self,db):self.db=db;self.path=db.data_dir/'private_sources.json';self.lock=RLock();self.cache={}

    def config(self):
        default={'name':'R18 私人资料库','enabled':False,'database_path':''}
        if not self.path.exists():return default
        try:
            value=json.loads(self.path.read_text('utf-8')).get('r18',{})
            if not isinstance(value,dict):raise ValueError()
            return {**default,**{k:value[k] for k in default if k in value}}
        except (OSError,ValueError,TypeError):raise StudioError('私人数据源配置无效，请检查 private_sources.json') from None

    def validate(self,value):
        raw=str(value.get('database_path','')).strip()
        if not raw:raise StudioError('请选择 R18 SQLite 资料库路径')
        try:path=within_project(raw if Path(raw).is_absolute() else PROJECT_ROOT/raw)
        except ValueError:raise StudioError('私人资料库必须位于当前项目目录内') from None
        if path.resolve()==self.db.path.resolve():raise StudioError('私人数据源不能指向当前正式数据库')
        if not path.is_file():raise StudioError('私人数据源文件不存在',404)
        stamp=(str(path),path.stat().st_mtime_ns,path.stat().st_size)
        with self.lock:
            if stamp in self.cache:return dict(self.cache[stamp])
        with read_r18(path) as con:
            tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table,fields in REQUIRED.items():
                if table not in tables:raise StudioError('不是兼容的 R18 私人资料库，缺少表：'+table,422)
                columns={r[1] for r in con.execute('PRAGMA table_info("'+table+'")')}
                if not fields.issubset(columns):raise StudioError('R18 数据源字段不完整：'+table,422)
            counts={label:con.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for label,table in [('works','derived_video'),('actresses','derived_actress'),('actors','derived_actor'),('categories','derived_category')]}
        result={'state':'available','database_path':str(path),'read_only':True,'size_bytes':path.stat().st_size,**counts}
        with self.lock:self.cache={stamp:result}
        return dict(result)

    def status(self):
        value=self.config()
        try:status=self.validate(value) if value.get('database_path') else {'state':'unconfigured','read_only':True}
        except StudioError as error:status={'state':'unavailable','message':str(error),'read_only':True}
        return {**value,**status}

    def save(self,name,database_path,enabled):
        value={'name':name.strip() or 'R18 私人资料库','database_path':database_path.strip(),'enabled':enabled}
        if value['database_path']:
            status=self.validate(value);value['database_path']=str(Path(status['database_path']).relative_to(PROJECT_ROOT))
        elif enabled:raise StudioError('启用私人数据源前请填写数据库路径')
        with self.lock:
            self.path.parent.mkdir(parents=True,exist_ok=True);temporary=self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps({'version':1,'r18':value},ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(self.path)
        return self.status()

    def options(self):
        value=self.config()
        if not value.get('enabled') or not value.get('database_path'):return None
        path=within_project(value['database_path'] if Path(value['database_path']).is_absolute() else PROJECT_ROOT/value['database_path'])
        return {'key':'r18local','name':value['name'],'base_url':'https://r18.dev','database_path':str(path),'enabled':True,
                'private':True,'read_only':True,'revision':(path.stat().st_mtime_ns,path.stat().st_size) if path.is_file() else None}
