"""Chinese display translations alongside untouched Japanese source metadata."""
from __future__ import annotations
import asyncio,json,re,threading,time
from .database import now
from .language import has_kana,local_genre,simplified
from .local_translation import translate_local
from .studio_common import dumps
from .translation_glossary import cache_key as glossary_key, instruction, matching

JAPANESE_HAN=re.compile('[専働勧読駅発楽営沢辺斎桜渋浜徳栄広沢]')
WORK_LABEL_FIELDS=('series','studio','publisher','director')
ACTOR_LABEL_FIELDS={'display_name':'actor_name','biography':'biography','occupation':'occupation','activities':'activities','notes':'note'}
# Phonetic display readings, never source identities or identity-match aliases.
NAME_READINGS={'ツ':'津','りり':'莉莉','あいか':'爱佳','あいり':'爱莉','ひより':'希约莉','トシキ':'托希基','つむぎ':'茨穆吉','あやみ':'阿亚米','みつは':'三叶','なのか':'菜乃花','なつ':'夏','みお':'澪','るい':'瑠衣','こころ':'心','みなみ':'南'}

def japanese(value):return bool(value and (re.search('[ぁ-ゖァ-ヺヽ-ヿ]',value) or JAPANESE_HAN.search(value)))

def chinese_form(value):
    return simplified(value.translate(str.maketrans({'沢':'泽','辺':'边','徳':'德','桜':'樱','広':'广','栄':'荣','斎':'斋','浜':'滨','専':'专','勧':'劝','読':'读','駅':'驿','発':'发','楽':'乐','営':'营','渋':'涩','・':'·'})))

def label(con,kind,original):
    original=original or ''
    if not original:return {'original':'','zh':'','ja':'','translated':False}
    row=con.execute('SELECT zh,ja FROM metadata_labels WHERE kind=? AND original=?',(kind,original)).fetchone()
    return label_payload(original,row)

def label_payload(original,row):
    if not original:return {'original':'','zh':'','ja':'','translated':False}
    return {'original':original,'zh':row['zh'] if row else simplified(original),'ja':(row['ja'] or original) if row else original,'translated':bool(row)}

def actor_label_lookup(con,actors):
    names={actor[field] for actor in actors for field in ACTOR_LABEL_FIELDS.keys() | {'name'} if actor.get(field)}
    translations={(row['kind'],row['original']):row for row in con.execute(
        'SELECT kind,original,zh,ja FROM metadata_labels WHERE original IN (SELECT value FROM json_each(?))',
        (json.dumps(sorted(names)),))}
    return lambda kind,original:label_payload(original,translations.get((kind,original)))

def actor_labels(con,actor,lookup=None):
    if lookup is None:lookup=lambda kind,original:label(con,kind,original)
    for field,kind in ACTOR_LABEL_FIELDS.items():
        if field in actor:actor[field+'_label']=lookup(kind,actor.get(field))
    name=actor.get('display_name_label') or lookup('actor_name',actor.get('name'))
    # A user-selected display name is literal, never replaced by a translation.
    actor['display_name_zh']=actor.get('custom_name') or name['zh']
    actor['display_name_ja']=actor.get('name_ja') or (actor.get('stage_name') or actor.get('source_name') or actor.get('name') if actor.get('custom_name') else name['ja'])
    if actor.get('custom_name'):
        actor['display_name_label']={'original':actor.get('stage_name') or actor.get('source_name') or actor.get('name',''),'zh':actor['custom_name'],'ja':actor['display_name_ja'],'translated':False}
    return actor

class BilingualLocalizer:
    def __init__(self,db,settings,summaries,catalog,backups,hub):
        self.db=db;self.settings=settings;self.summaries=summaries;self.catalog=catalog;self.backups=backups;self.hub=hub
        self.task_id='';self.active=False;self.failed=set();self.monitor_task=None;self.stop_event=asyncio.Event();self.start_lock=asyncio.Lock()
        self.state={'state':'idle','done':0,'total':0,'failed':0,'message':'新入库资料会自动补全中文并保留原文。','updated_at':''}
        self.status_cache=None;self.status_time=0
    def policy(self,values=None):
        with self.db.connect() as con:
            row=con.execute("SELECT value FROM studio_settings WHERE key='bilingual-policy'").fetchone()
            cfg={'enabled':False,'auto_new':True,**(json.loads(row[0]) if row else {})}
            if values is not None:
                cfg.update({k:bool(v) for k,v in values.items() if k in {'enabled','auto_new'}})
                con.execute("INSERT INTO studio_settings VALUES('bilingual-policy',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(dumps(cfg),))
            return cfg
    def configured(self):return self.policy()['enabled'] and self.settings.get().translation_provider=='ollama'
    @staticmethod
    def key(unit):return unit['kind']+'\0'+str(unit.get('code',''))+'\0'+unit['original']
    def plan(self):
        units=[];seen=set()
        def add(kind,original,**extra):
            if not original:return
            unit={'kind':kind,'original':original,**extra};key=self.key(unit)
            if key not in seen:seen.add(key);units.append(unit)
        with self.db.connect() as con:
            for row in con.execute('SELECT code,title,title_zh,title_ja,title_translation_status,title_source,series,studio,publisher,director,description,summary_zh FROM works'):
                raw=row['title'];zh=row['title_zh']
                if (japanese(raw) or japanese(zh)) and (not zh or japanese(zh)):
                    original=raw if japanese(raw) else zh
                    add('title',original,code=row['code'],ja=row['title_ja'] or original,source=raw)
                elif japanese(raw) and not row['title_ja']:
                    add('title_original',raw,code=row['code'],ja=raw,zh=zh,source=raw)
                for field in WORK_LABEL_FIELDS:
                    original=row[field]
                    if japanese(original):
                        current=label(con,field,original)
                        if not current['translated'] or japanese(current['zh']):add(field,original)
                # 简介由 Summaries 独立后台队列处理，避免与标题批次重复翻译。
            for row in con.execute('SELECT DISTINCT t.name,l.zh,l.status FROM work_terms t LEFT JOIN term_labels l ON l.original=t.name'):
                original=row['name'];local,complete=local_genre(original)
                if japanese(original) and (not row['zh'] or japanese(row['zh'])):add('genre',original,local=local if complete else '')
            for field in ('series','studio'):
                for row in con.execute('SELECT DISTINCT '+field+' AS original FROM work_sources'):
                    original=row['original'];current=label(con,field,original)
                    if japanese(original) and (not current['translated'] or japanese(current['zh'])):add(field,original)
            for row in con.execute("SELECT DISTINCT performers_json FROM works WHERE performers_json<>''"):
                for original in json.loads(row[0] or '[]'):
                    current=label(con,'actor_name',original)
                    if japanese(original) and (not current['translated'] or japanese(current['zh'])):add('actor_name',original)
            for row in con.execute("""SELECT COALESCE(NULLIF(a.custom_name,''),NULLIF(ap.stage_name,''),NULLIF(a.name_zh,''),a.name) AS display_name,ap.biography,ap.occupation,ap.activities,ap.notes
                FROM actors a LEFT JOIN actor_profiles ap ON ap.actor_id=a.id"""):
                for field,kind in ACTOR_LABEL_FIELDS.items():
                    original=row[field]
                    if japanese(original):
                        current=label(con,kind,original)
                        if not current['translated'] or japanese(current['zh']):add(kind,original)
        order={'actor_name':0,'genre':1,'director':2,'studio':2,'publisher':2,'series':2,'title_original':3,'title':4,'summary':5}
        return sorted(units,key=lambda unit:order.get(unit['kind'],2))
    def status(self):
        if time.monotonic()-self.status_time>5 or self.status_cache is None:
            units=self.plan();self.status_cache={'pending':len(units),'pending_by_kind':{kind:sum(u['kind']==kind for u in units) for kind in dict.fromkeys(u['kind'] for u in units)}};self.status_time=time.monotonic()
        return {**self.state,**self.status_cache,'task_id':self.task_id,'policy':self.policy(),'model':self.settings.get().translation_model,'originals_preserved':True}
    def start_monitor(self):self.monitor_task=asyncio.create_task(self.monitor())
    async def monitor(self):
        while not self.stop_event.is_set():
            try:
                await asyncio.wait_for(self.stop_event.wait(),timeout=15)
            except asyncio.TimeoutError:
                try:
                    if self.configured() and self.policy()['auto_new'] and not self.active:
                        units=await asyncio.to_thread(self.plan)
                        if any(self.key(u) not in self.failed for u in units):await self.start(False)
                except Exception:
                    self.state.update(state='failed',message='自动双语补全暂不可用，原文与已保存译文保留。')
    async def close(self):
        self.stop_event.set()
        if self.monitor_task:await self.monitor_task
    async def start(self,retry=True):
        async with self.start_lock:
            if self.active:return {'id':self.task_id,'state':'running'}
            if retry:self.failed.clear()
            self.active=True
            try:
                task=await self.hub.start('bilingual_sync',{});self.task_id=task['id'];return task
            except BaseException:self.active=False;raise
    def translate_batch(self,units):
        cfg=self.settings.get();results=[];remote=[]
        base='ollama:'+cfg.translation_url+':'+cfg.translation_model
        with self.db.connect() as con:
            names={r['original']:r['zh'] for r in con.execute("SELECT original,zh FROM metadata_labels WHERE kind='actor_name'") if not japanese(r['zh'])}
            for row in con.execute("SELECT name_ja,name_zh FROM actors WHERE name_ja<>'' AND name_zh<>''"):
                if not japanese(row['name_zh']):names[row['name_ja']]=row['name_zh']
        def replace_names(text):
            for original,zh in sorted(names.items(),key=lambda pair:len(pair[0]),reverse=True):
                if original!=zh:text=text.replace(original,zh)
            return text
        for unit in units:
            text=unit['original']
            if unit['kind']=='title_original':results.append((unit,unit.get('zh') or simplified(text),''));continue
            terms=matching(self.db,text,'zh',unit.get('code',''))
            unit={**unit,'glossary':terms,'cache_key':glossary_key(base,terms)}
            if unit['kind'] in {'actor_name','genre','studio','series','publisher','director'} and text in terms:
                results.append((unit,terms[text],''));continue
            if unit.get('local'):results.append((unit,unit['local'],''));continue
            cached=self.db.translation_cache(text,'zh',unit['cache_key'])
            if cached and not japanese(cached['translated']):results.append((unit,cached['translated'],''));continue
            remote.append(unit)
        if not remote:return results
        def one(unit):
            try:
                source=unit['original'] if unit['glossary'] else replace_names(unit['original']);pieces=[source[i:i+3000] for i in range(0,len(source),3000)]
                is_name=unit['kind'] in {'actor_name','director'}
                context='这是公开艺名或人名，请将假名部分译写为中文汉字，汉字姓名采用简体写法，不添加身份资料。' if is_name else '请译出全部日文，包括引用与拟声词，不直接照抄假名。'
                value=chinese_form('\n'.join(translate_local(text,'zh',cfg.translation_url,cfg.translation_model,cfg.translation_timeout,None,context+instruction(unit['glossary']),unit['kind'] not in {'title','summary'}) for text in pieces))
                if not unit['glossary']:value=replace_names(value)
                if is_name and japanese(value):
                    # Some translation models append the original reading. The
                    # UI already preserves that original beside the translation.
                    value=re.sub(r'[（(][^（）()]*[ぁ-ゖァ-ヺ][^（）()]*[）)]','',value).strip()
                    for fragment in dict.fromkeys(re.findall('[ぁ-ゖァ-ヺヽ-ヿー]+',value)):
                        translated=NAME_READINGS.get(fragment) or translate_local(fragment,'zh',cfg.translation_url,cfg.translation_model,cfg.translation_timeout,None,'这是人名中的假名片段，仅给出中文音译汉字，不保留假名，不解释含义。',False)
                        translated=chinese_form(translated)
                        if not japanese(translated):value=value.replace(fragment,translated)
                if not is_name and japanese(value):
                    fragments=list(dict.fromkeys(re.findall('[ぁ-ゖァ-ヺヽ-ヿー]+',value)))
                    for fragment in fragments[:16]:
                        reading=NAME_READINGS.get(fragment) if re.search('[一-鿿]'+re.escape(fragment),value) else None
                        translated=reading or translate_local(fragment,'zh',cfg.translation_url,cfg.translation_model,cfg.translation_timeout,None,'这是原文中尚未译出的日语片段，请完整译成中文；专名用中文译写，不附日文读音。',False)
                        translated=chinese_form(translated)
                        if not japanese(translated):value=value.replace(fragment,translated)
                if japanese(value):raise ValueError('译文仍包含日文，待重新核对')
                return unit,simplified(value),''
            except Exception as error:return unit,'',type(error).__name__+': '+str(error)[:160]
        if len(remote)==1 or any(u['glossary'] for u in remote) or sum(len(u['original']) for u in remote)>2200:return results+[one(u) for u in remote]
        try:
            block='\n\n'.join('[YK%04d] %s'%(i,u['original']) for i,u in enumerate(remote))
            value=translate_local(block,'zh',cfg.translation_url,cfg.translation_model,cfg.translation_timeout)
            markers=list(re.finditer(r'\[YK(\d{4})\]',value,re.I))
            if len(markers)!=len(remote) or [int(m[1]) for m in markers]!=list(range(len(remote))):raise ValueError('Batch markers changed')
            for i,(unit,marker) in enumerate(zip(remote,markers)):
                text=chinese_form(value[marker.end():markers[i+1].start() if i+1<len(markers) else len(value)].strip())
                results.append((unit,simplified(text),'') if text and not japanese(text) else one(unit))
        except Exception:results.extend(one(u) for u in remote)
        return results
    def prepare(self,payload):
        if not self.configured():return payload
        units=[]
        def add(kind,original,**extra):
            if japanese(original):units.append({'kind':kind,'original':original,**extra})
        add('title',payload.get('title',''),code=payload['code'],ja=payload.get('title',''),source=payload.get('title',''))
        for field in WORK_LABEL_FIELDS:add(field,payload.get(field,''))
        for original in dict.fromkeys([*payload.get('genres',[]),*payload.get('tags',[])]):
            text,complete=local_genre(original);add('genre',original,local=text if complete else '')
        for actor in payload.get('actors',[]):add('actor_name',actor.get('name',''))
        results=[]
        for index in range(0,len(units),4):results.extend(self.translate_batch(units[index:index+4]))
        return {**payload,'_bilingual_results':results}
    def save_prepared(self,con,payload):
        self.write_results(con,payload.get('_bilingual_results',[]))
    def save_batch(self,results):
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            return self.write_results(con,results)
    def write_results(self,con,results):
        changed=[];cfg=self.settings.get();stamp=now()
        for unit,zh,error in results:
                if error:continue
                kind=unit['kind'];original=unit['original']
                if kind in {'title','title_original'}:
                    code=unit['code'];value=zh if zh.upper().startswith(code.upper()) else code+' '+zh
                    current=con.execute('SELECT title_zh FROM works WHERE code=?',(code,)).fetchone()
                    if current and current['title_zh'] and not japanese(current['title_zh']):value=current['title_zh']
                    con.execute("UPDATE works SET title_zh=?,title_ja=CASE WHEN title_ja='' THEN ? ELSE title_ja END,title_source=title,title_translation_status=CASE WHEN title_translation_status='manual' THEN 'manual' ELSE 'complete' END,title_translation_error='' WHERE code=? AND title=?",(value,unit['ja'],code,unit['source']));changed.append(code)
                elif kind=='genre':
                    current=con.execute('SELECT zh FROM term_labels WHERE original=?',(original,)).fetchone()
                    if not current or not current['zh'] or japanese(current['zh']):con.execute("INSERT INTO term_labels VALUES(?,?,'complete') ON CONFLICT(original) DO UPDATE SET zh=excluded.zh,status='complete'",(original,zh))
                elif kind=='summary':con.execute("UPDATE works SET summary_original=CASE WHEN summary_original='' THEN description ELSE summary_original END,summary_zh=?,summary_language='ja',summary_status='translated',summary_updated_at=?,description=? WHERE code=? AND description=?",(zh,stamp,zh,unit['code'],original));changed.append(unit['code'])
                else:
                    current=con.execute('SELECT zh FROM metadata_labels WHERE kind=? AND original=?',(kind,original)).fetchone()
                    if not current or not current['zh'] or japanese(current['zh']):con.execute('INSERT INTO metadata_labels VALUES(?,?,?,?) ON CONFLICT(kind,original) DO UPDATE SET zh=excluded.zh,ja=excluded.ja',(kind,original,zh,original))
                key=unit.get('cache_key') or 'ollama:'+cfg.translation_url+':'+cfg.translation_model
                con.execute('INSERT INTO translation_cache VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING',(original,'zh',key,zh,'ja'))
        return changed
    async def run(self,ctx,args):
        self.active=True
        try:
            units=[u for u in await asyncio.to_thread(self.plan) if self.key(u) not in self.failed]
            self.state.update(state='running',total=len(units),done=0,failed=0,message='正在补全中文与日文对照…')
            if units:await asyncio.to_thread(self.backups.snapshot,'before-bilingual-sync')
            changed=[];failed=[]
            for index in range(0,len(units),4):
                await ctx.checkpoint();batch=units[index:index+4]
                results=await asyncio.to_thread(self.translate_batch,batch)
                await ctx.checkpoint();changed.extend(await asyncio.to_thread(self.save_batch,results))
                for unit,_,error in results:
                    if error:self.failed.add(self.key(unit));failed.append({'kind':unit['kind'],'code':unit.get('code',''),'error':error})
                done=min(index+len(batch),len(units));message=f'中文双语补全：{done} / {len(units)} 项，待重试 {len(failed)} 项'
                self.state.update(done=done,failed=len(failed),message=message,updated_at=now());ctx.progress(done,len(units),message)
                if len(failed)>=12 and len(failed)==done:break
            if changed:await asyncio.to_thread(self.catalog.refresh_text,list(dict.fromkeys(changed)))
            self.state.update(state='partial' if failed else 'completed',message='双语补全已完成。' if not failed else '部分资料未能可靠翻译，原文保留，可重新补全。',updated_at=now());self.status_time=0
            return {'translated':self.state['done']-len(failed),'failed':len(failed),'errors':failed[:30],'originals_preserved':True}
        except BaseException:
            self.failed.update(self.key(u) for u in locals().get('units',[]))
            self.state.update(state='failed',message='双语补全已停止，原文与已完成译文均已保留。');raise
        finally:self.active=False;self.status_time=0
