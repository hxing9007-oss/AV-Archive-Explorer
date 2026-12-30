"""确认后的规范标签覆盖层；原站 source_terms 始终保留以便追溯。"""
from __future__ import annotations
import json,re,time,unicodedata
from uuid import uuid4
from .database import now
from .language import simplified
from .studio_common import StudioError,audit,bounded_text,digest,dumps,require_confirmation,sql_like

def canonical_tag(con,name):
    visited=set()
    for _ in range(30):
        if name in visited:raise StudioError('标签别名形成循环，未执行修改')
        visited.add(name);row=con.execute('SELECT canonical FROM tag_aliases WHERE alias=?',(name,)).fetchone()
        if not row:return name
        name=row[0]
    raise StudioError('标签别名链过长')

def apply_taxonomy(con,code):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tag_aliases'").fetchone():return
    rows=con.execute('SELECT kind,name,url FROM work_terms WHERE code=?',(code,)).fetchall()
    for row in rows:
        target=canonical_tag(con,row['name'])
        con.execute('INSERT OR IGNORE INTO managed_tags(name) VALUES(?)',(target,))
        if target!=row['name']:
            con.execute('DELETE FROM work_terms WHERE code=? AND kind=? AND name=?',(code,row['kind'],row['name']))
            con.execute('INSERT OR IGNORE INTO work_terms(code,kind,name,url) VALUES(?,?,?,?)',(code,row['kind'],target,row['url']))
    for row in con.execute('SELECT name FROM work_custom_tags WHERE code=?',(code,)).fetchall():
        target=canonical_tag(con,row[0]);con.execute('INSERT OR IGNORE INTO work_terms(code,kind,name) VALUES(?,\'category\',?)',(code,target))

class Taxonomy:
    def __init__(self,db,catalog):self.db=db;self.catalog=catalog;self.backup=None
    def list(self,q='',category='',page=1,size=40):
        with self.db.connect() as con:
            con.execute('INSERT OR IGNORE INTO managed_tags(name) SELECT DISTINCT name FROM work_terms')
            where='m.archived=0';args=[]
            if q:where+=' AND (m.name LIKE ? ESCAPE \'\\\' OR l.zh LIKE ? ESCAPE \'\\\' OR EXISTS(SELECT 1 FROM tag_aliases a WHERE a.canonical=m.name AND a.alias LIKE ? ESCAPE \'\\\'))';args.extend([sql_like(q)]*3)
            if category:where+=' AND m.category=?';args.append(category)
            total=con.execute('SELECT COUNT(*) FROM managed_tags m LEFT JOIN term_labels l ON l.original=m.name WHERE '+where,args).fetchone()[0]
            rows=[dict(r) for r in con.execute('''SELECT m.*,COALESCE(l.zh,m.name) AS label,(SELECT COUNT(DISTINCT code) FROM (SELECT code,name FROM work_terms UNION ALL SELECT code,name FROM work_custom_tags) WHERE name=m.name) AS count
                FROM managed_tags m LEFT JOIN term_labels l ON l.original=m.name WHERE '''+where+' ORDER BY count DESC,m.name LIMIT ? OFFSET ?',[*args,size,(page-1)*size])]
            for row in rows:row['aliases']=[r[0] for r in con.execute('SELECT alias FROM tag_aliases WHERE canonical=?',(row['name'],))]
            categories=[r[0] for r in con.execute('SELECT DISTINCT category FROM managed_tags WHERE archived=0 ORDER BY category')]
        return {'items':rows,'total':total,'page':page,'page_size':size,'categories':categories}
    def create(self,name,category='自定义',confirmed=False):
        require_confirmation(confirmed);name=bounded_text(name,150);category=bounded_text(category,80)
        if not name:raise StudioError('标签名称不能为空')
        with self.db.connect() as con:
            if con.execute('SELECT 1 FROM managed_tags WHERE name=?',(name,)).fetchone():raise StudioError('标签已存在，请选择现有标签',409)
            con.execute('INSERT INTO managed_tags(name,category,custom) VALUES(?,?,1)',(name,category or '自定义'))
            con.execute("INSERT OR IGNORE INTO term_labels VALUES(?,?,'manual')",(name,simplified(name)));audit(con,'tag.create',name,None,{'category':category})
        return {'name':name}
    def preview(self,operation,names,target='',category='',codes=None):
        if operation not in {'merge','category','assign','remove_custom','alias'}:raise StudioError('标签操作不在白名单中')
        names=list(dict.fromkeys(bounded_text(n,150) for n in names if n))
        if not names or len(names)>100:raise StudioError('请选择 1～100 个标签')
        target=bounded_text(target,150);category=bounded_text(category,80);codes=list(dict.fromkeys(codes or []))
        with self.db.connect() as con:
            if operation!='alias':
                for name in names:
                    if not con.execute('SELECT 1 FROM managed_tags WHERE name=?',(name,)).fetchone():raise StudioError('所选标签不存在：'+name)
            if operation in {'merge','alias'}:
                if not target:raise StudioError('请填写目标规范标签')
                target=canonical_tag(con,target)
                names=[name for name in names if name!=target]
                if not names:raise StudioError('请选择至少一个与目标不同的待合并标签')
                for name in names:
                    if canonical_tag(con,target)==name:raise StudioError('标签别名会形成循环')
            if operation=='category' and not category:raise StudioError('请填写分类名称')
            if operation in {'assign','remove_custom'}:
                if not codes or len(codes)>1000:raise StudioError('请选择 1～1000 部作品')
                canonical_codes=[]
                for code in codes:
                    row=con.execute('SELECT code FROM works WHERE code=? COLLATE NOCASE',(code,)).fetchone()
                    if not row:raise StudioError('作品不存在：'+code)
                    canonical_codes.append(row[0])
                codes=list(dict.fromkeys(canonical_codes))
            else:
                codes=[r[0] for r in con.execute('SELECT DISTINCT code FROM work_terms WHERE name IN('+','.join('?' for _ in names)+')',names)]
            snapshot=self.snapshot(con,names,codes)
        identity=uuid4().hex;payload={'operation':operation,'names':names,'target':target,'category':category,'codes':codes,
            'work_count':len(codes),'before_hash':digest(snapshot),'source_terms_preserved':True}
        with self.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'tag',operation,dumps(payload),time.time(),time.time()+1800))
        return {'id':identity,**payload}
    def snapshot(self,con,names,codes):
        tags=[dict(r) for name in names for r in con.execute('SELECT * FROM managed_tags WHERE name=?',(name,))]
        aliases=[dict(r) for name in names for r in con.execute('SELECT * FROM tag_aliases WHERE alias=?',(name,))]
        terms=[list(r) for code in codes for r in con.execute('SELECT code,kind,name,url FROM work_terms WHERE code=? ORDER BY kind,name',(code,))]
        custom=[list(r) for code in codes for r in con.execute('SELECT code,name FROM work_custom_tags WHERE code=? ORDER BY name',(code,))]
        return {'tags':tags,'aliases':aliases,'terms':terms,'custom':custom}
    def apply(self,preview_id,confirmed=False):
        require_confirmation(confirmed)
        with self.db.connect() as con:row=con.execute("SELECT * FROM review_previews WHERE id=? AND kind='tag'",(preview_id,)).fetchone()
        if not row:raise StudioError('标签预览不存在',404)
        if row['applied_at']:return {'already_applied':True}
        if row['expires_at']<time.time():raise StudioError('预览已过期，请重新查看影响范围',409)
        data=json.loads(row['payload']);names=data['names'];codes=data['codes'];target=data['target'];operation=data['operation']
        backup=self.backup('tag-'+operation) if self.backup else None
        with self.db.connect() as con:
            before=self.snapshot(con,names,codes)
            if digest(before)!=data['before_hash']:raise StudioError('标签或作品关系已发生变化，请重新预览',409)
            if operation in {'merge','alias'}:
                con.execute('INSERT OR IGNORE INTO managed_tags(name) VALUES(?)',(target,))
                con.execute("INSERT OR IGNORE INTO term_labels VALUES(?,?,'manual')",(target,simplified(target)))
                for name in names:
                    con.execute('INSERT INTO tag_aliases VALUES(?,?) ON CONFLICT(alias) DO UPDATE SET canonical=excluded.canonical',(name,target))
                    con.execute('UPDATE tag_aliases SET canonical=? WHERE canonical=? AND alias<>?',(target,name,target))
                    con.execute('UPDATE managed_tags SET archived=1 WHERE name=?',(name,))
                    con.execute('INSERT OR IGNORE INTO work_custom_tags SELECT code,? FROM work_custom_tags WHERE name=?',(target,name))
                    con.execute('DELETE FROM work_custom_tags WHERE name=?',(name,))
                for code in codes:apply_taxonomy(con,code)
            elif operation=='category':
                for name in names:con.execute('UPDATE managed_tags SET category=? WHERE name=?',(data['category'],name))
            elif operation=='assign':
                for code in codes:
                    for name in names:con.execute('INSERT OR IGNORE INTO work_custom_tags VALUES(?,?)',(code,canonical_tag(con,name)))
                    apply_taxonomy(con,code)
            elif operation=='remove_custom':
                for code in codes:
                    for name in names:
                        con.execute('DELETE FROM work_custom_tags WHERE code=? AND name=?',(code,name))
                        originals=[r[0] for r in con.execute('SELECT name FROM source_terms WHERE code=?',(code,))]
                        if not any(canonical_tag(con,original)==name for original in originals):con.execute('DELETE FROM work_terms WHERE code=? AND name=?',(code,name))
            con.execute('UPDATE review_previews SET applied_at=? WHERE id=?',(now(),preview_id));audit(con,'tag.'+operation,preview_id,before,data)
        self.catalog.refresh_text(codes);return {'applied':True,'work_count':len(codes),'backup':backup}
    def suggestions(self):
        with self.db.connect() as con:rows=con.execute('''SELECT m.name,COALESCE(l.zh,m.name) AS label FROM managed_tags m LEFT JOIN term_labels l ON l.original=m.name WHERE m.archived=0''').fetchall()
        groups={}
        for row in rows:
            key=re.sub(r'[\W_]+','',simplified(unicodedata.normalize('NFKC',row['label'])).casefold())
            if key:groups.setdefault(key,[]).append(row['name'])
        return [{'names':names,'canonical':names[0],'reason':'规范化名称或现有中文译名相同，仅为待确认建议'} for names in groups.values() if len(names)>1]
