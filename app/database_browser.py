"""Bounded, read-only inspection of the two configured metadata databases."""
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
import json,sqlite3,time
from .config import within_project
from .studio_common import StudioError

LIBRARY_TABLES={
 'works':('作品',('code','title','release_date','studio')),
 'actors':('演员',('id','name','name_ja')),
 'work_terms':('分类与标签',('code','kind','name')),
 'actor_works':('演员与作品关联',('actor_id','code')),
 'work_sources':('作品来源',('code','source','title','release_date')),
 'actor_profiles':('演员档案',('actor_id','stage_name','occupation','followed','rating')),
 'work_preferences':('个人记录',('code','watch_state','rating','notes')),
}
R18_LABELS={'derived_video':'作品','derived_actress':'女演员','derived_actor':'其他演员','derived_category':'分类',
 'derived_maker':'制作商','derived_label':'发行商','derived_series':'系列','derived_director':'导演',
 'derived_site':'来源站点','derived_author':'作者','derived_video_actress':'作品与女演员关联',
 'derived_video_actor':'作品与演员关联','derived_video_category':'作品与分类关联',
 'derived_video_author':'作品与作者关联','derived_video_director':'作品与导演关联',
 'machine_translation':'原始翻译记录','source_dmm_histrion':'来源演员资料',
 'source_dmm_trailer':'来源预览记录','source_dmm_video_histrion':'来源作品演员关联'}

def quote(value):return '"'+value.replace('"','""')+'"'

class DatabaseBrowser:
 def __init__(self,db,private_sources):
  self.db=db;self.private_sources=private_sources;self.cache={};self.lock=RLock()

 def target(self,identity):
  if identity=='library':path=self.db.path;name='我的资料库'
  elif identity=='r18':
   config=self.private_sources.config();raw=config.get('database_path','')
   if not raw:raise StudioError('尚未配置 R18 私人数据库，请在“私人数据源”中设置。',404)
   try:path=within_project(raw)
   except ValueError:raise StudioError('R18 数据库路径不在当前项目目录内。',422) from None
   if path.resolve()==self.db.path.resolve():raise StudioError('R18 数据库不能指向正式资料库。',422)
   name='R18 私人数据库'
  else:raise StudioError('数据库不存在。',404)
  path=Path(path).resolve()
  if not path.is_file():raise StudioError('数据库文件不存在，请检查私人数据源设置。',404)
  return path,name

 @contextmanager
 def read(self,path,search=False):
  from .r18_storage import access
  from contextlib import nullcontext
  with access() if Path(path).resolve()!=self.db.path.resolve() else nullcontext():
   with self._read(path,search) as con:yield con

 @contextmanager
 def _read(self,path,search):
  con=None;deadline=time.monotonic()+3
  try:
   con=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1,cached_statements=16)
   con.row_factory=sqlite3.Row;con.enable_load_extension(False)
   con.execute('PRAGMA query_only=ON');con.execute('PRAGMA trusted_schema=OFF');con.execute('PRAGMA cache_size=-1024');con.execute('PRAGMA mmap_size=0')
   con.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
   yield con
  except sqlite3.OperationalError as error:
   if 'interrupt' in str(error).lower():
    message='此次查询超过时间限制，请缩短查询词，或换用完整番号。' if search else '本地数据库读取暂时超时，请重试。'
    raise StudioError(message,408) from None
   if 'locked' in str(error).lower():raise StudioError('数据库正在处理其他操作，请稍后再试。',409) from None
   raise StudioError('数据库暂时无法浏览，原有资料未修改。',422) from None
  except sqlite3.DatabaseError:raise StudioError('数据库格式不兼容或文件不可读。',422) from None
  finally:
   if con is not None:con.close()

 @staticmethod
 def allowed(identity,con):
  names={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  approved=LIBRARY_TABLES if identity=='library' else R18_LABELS
  return {name:approved[name][0] if identity=='library' else approved[name] for name in approved if name in names}

 def catalog(self,identity,statistics=True):
  path,name=self.target(identity);stat=path.stat();wal=Path(str(path)+'-wal')
  try:wal_stat=wal.stat()
  except FileNotFoundError:wal_stat=None
  stamp=(str(path),stat.st_mtime_ns,stat.st_size,wal_stat.st_mtime_ns if wal_stat else 0,wal_stat.st_size if wal_stat else 0)
  key=(identity,statistics)
  with self.lock:
   saved=self.cache.get(key)
   if saved and saved[0]==stamp and saved[1]>time.monotonic():return saved[2]
  with self.read(path) as con:
   tables=self.allowed(identity,con);counts={}
   if statistics and identity=='r18' and con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='__preview_schema'").fetchone():
    for imported_table,imported_count in con.execute('SELECT table_name,row_count FROM __preview_schema'):
     try:value=int(imported_count)
     except (ValueError,TypeError):continue
     if value>=0:counts[imported_table]=value
   rows=[]
   for table,label in tables.items():
    columns=[{'name':r['name'],'type':r['type'] or 'TEXT','primary_key':bool(r['pk'])} for r in con.execute('PRAGMA table_info('+quote(table)+')')]
    # Counts are calculated for the small personal library. Imported R18 counts
    # come from its own manifest; missing counts are queried only on request.
    count=con.execute('SELECT COUNT(*) FROM '+quote(table)).fetchone()[0] if statistics and identity=='library' else counts.get(table)
    rows.append({'name':table,'label':label,'count':count,'columns':columns})
   totals={r['name']:r['count'] for r in rows}
   if statistics and identity=='r18':
    for table in ('derived_video','derived_actress','derived_category'):
     if table in tables and totals.get(table) is None:totals[table]=con.execute('SELECT COUNT(*) FROM '+quote(table)).fetchone()[0]
    for item in rows:
     if item['name'] in totals:item['count']=totals[item['name']]
   if not statistics:summary=[]
   elif identity=='library':
    summary=[{'label':'作品','count':totals.get('works',0)},{'label':'演员','count':totals.get('actors',0)},
     {'label':'分类标签','count':con.execute("SELECT COUNT(DISTINCT name) FROM work_terms WHERE kind IN ('category','genre')").fetchone()[0] if 'work_terms' in tables else 0}]
   else:summary=[{'label':'原始作品记录','count':totals.get('derived_video')},{'label':'女演员','count':totals.get('derived_actress')},{'label':'分类','count':totals.get('derived_category')}]
  result={'id':identity,'name':name,'path':str(path),'bytes':stat.st_size,'modified_at':stat.st_mtime,'statistics':summary,'tables':rows,'read_only':True,'page_size':20}
  with self.lock:self.cache[key]=(stamp,time.monotonic()+30,result)
  return result

 def overview(self,identity=None,statistics=True):
  items=[]
  for database in (identity,) if identity else ('library','r18'):
   try:items.append({'available':True,**self.catalog(database,statistics)})
   except StudioError as error:items.append({'id':database,'name':'我的资料库' if database=='library' else 'R18 私人数据库','available':False,'message':str(error),'read_only':True})
  return {'items':items}

 def table(self,identity,con,table):
  if table not in self.allowed(identity,con):raise StudioError('该数据表不可浏览。',404)
  columns=[r['name'] for r in con.execute('PRAGMA table_info('+quote(table)+')')]
  return columns

 @staticmethod
 def expressions(columns,limit):
  return ','.join('CASE WHEN typeof('+quote(c)+")='blob' THEN '[二进制 · '||length("+quote(c)+")||' 字节]' ELSE substr("+quote(c)+',1,'+str(limit)+') END AS '+quote(c) for c in columns)

 def browse(self,identity,table,cursor=0,q='',size=20):
  path,_=self.target(identity);q=q.strip();size=max(1,min(size,50))
  if cursor<0:raise StudioError('分页位置无效。',422)
  with self.read(path,search=bool(q)) as con:
   columns=self.table(identity,con,table)
   preferred=LIBRARY_TABLES[table][1] if identity=='library' else ('dvd_id','title_ja','title_en','release_date','runtime_mins') if table=='derived_video' else ('id','name_kanji','name_romaji','name_ja','name_en','content_id','actress_id','actor_id','category_id')
   shown=[c for c in preferred if c in columns][:5] or columns[:5]
   where=['rowid>?'];args=[cursor];mode=''
   if q:
    code_column='code' if 'code' in columns else 'dvd_id' if 'dvd_id' in columns else None
    if code_column:
     import re
     from .metasources.identity import query_code
     if not re.fullmatch(r'[A-Za-z0-9 _-]{1,50}',q):raise StudioError('作品表请按番号或番号前缀查询，演员资料请切换到演员表。',422)
     if identity=='r18' and code_column=='dvd_id':
      from .metasources.r18local import CODE_KEY
      import unicodedata
      value=re.sub(r'[-_\s]','',unicodedata.normalize('NFKC',q).upper());col=CODE_KEY+' COLLATE NOCASE'
     else:
      try:value=query_code(q)
      except ValueError:value=q.upper().strip().replace('_','-')
      col=quote(code_column)
     where.append('('+col+'>=? AND '+col+'<?)');args.extend([value,value+'\uffff']);mode='番号前缀'
    else:
     fields=[c for c in columns if c.startswith('name') or c in {'custom_name','stage_name','code','content_id'}]
     if not fields:raise StudioError('此关联表暂不支持文字检索，请直接翻页浏览。',422)
     pattern='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
     where.append('('+' OR '.join(quote(c)+" LIKE ? ESCAPE '\\'" for c in fields)+')');args.extend([pattern]*len(fields));mode='姓名或名称'
   sql='SELECT rowid AS __browser_rowid,'+self.expressions(shown,240)+' FROM '+quote(table)+' WHERE '+' AND '.join(where)+' ORDER BY rowid LIMIT ?'
   rows=con.execute(sql,[*args,size+1]).fetchall();more=len(rows)>size;rows=rows[:size]
   result=[{'row_id':r['__browser_rowid'],'values':{c:r[c] for c in shown}} for r in rows]
  return {'database':identity,'table':table,'columns':shown,'items':result,'page_size':size,'has_more':more,'next_cursor':result[-1]['row_id'] if more else None,'query_mode':mode,'read_only':True}

 def record(self,identity,table,row_id):
  path,_=self.target(identity)
  with self.read(path) as con:
   columns=self.table(identity,con,table)
   row=con.execute('SELECT '+self.expressions(columns,4001)+' FROM '+quote(table)+' WHERE rowid=?',(row_id,)).fetchone()
   if row is None:raise StudioError('这条记录不存在，可能已被删除。',404)
   fields=[]
   for name in columns:
    value=row[name];truncated=isinstance(value,str) and len(value)>4000
    fields.append({'name':name,'value':value[:4000] if truncated else value,'truncated':truncated})
  return {'database':identity,'table':table,'row_id':row_id,'fields':fields,'read_only':True}
