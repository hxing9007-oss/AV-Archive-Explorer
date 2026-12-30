"""原文优先的简介获取、双语缓存与可去重后台翻译。"""
import asyncio,hashlib,json,logging,re,time,threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from .synopsis_text import clean,language,invalid_reason,strip_store_notices
from .database import now
from .studio_common import StudioError,dumps
from .local_translation import DEFAULT_MODEL,translate_local
from .metasources.budget_context import CANCEL
from .metasources.base import SourceError

log=logging.getLogger('av.summaries')
EXTRA={'summary_ja':"TEXT NOT NULL DEFAULT ''",'summary_source':"TEXT NOT NULL DEFAULT ''",'summary_source_url':"TEXT NOT NULL DEFAULT ''",
       'summary_model':"TEXT NOT NULL DEFAULT ''",'summary_error':"TEXT NOT NULL DEFAULT ''",'summary_checked_at':"TEXT NOT NULL DEFAULT ''",'summary_ja_machine':'INTEGER NOT NULL DEFAULT 0','summary_fingerprint':"TEXT NOT NULL DEFAULT ''"}
FIELDS=('description','summary_original','summary_zh','summary_language','summary_status','summary_updated_at',*EXTRA)
SUMMARY_TEXT_FIELDS=('description','summary_original','summary_ja','summary_zh')

def install(db,backup):
    with db.connect() as con:columns={r[1] for r in con.execute('PRAGMA table_info(works)')}
    if set(EXTRA)<=columns:return
    backup('before-bilingual-summaries-v2')
    with db.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        for key,definition in EXTRA.items():
            if key not in columns:con.execute('ALTER TABLE works ADD COLUMN '+key+' '+definition)
        con.execute("UPDATE works SET summary_ja=summary_original WHERE summary_language='ja' AND summary_ja=''")

class Summaries:
    defaults={'enabled':True,'endpoint':'http://127.0.0.1:11434','model':DEFAULT_MODEL,'timeout':90,'max_sources':8,'source_timeout':45,'generate_japanese':True}
    def __init__(self,db,settings,transport=None):
        self.db=db;self.settings=settings;self.transport=transport;self.lock=threading.Lock();self.offline_until=0
        self.manager=None;self.jobs={};self.jobs_lock=threading.Lock();self.closed=False
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='summaries');self.monitor=None
        self.model_check=None
    def config(self,values=None):
        with self.db.connect() as con:
            row=con.execute("SELECT value FROM studio_settings WHERE key='summary-translation'").fetchone();cfg={**self.defaults,**(json.loads(row[0]) if row else {})}
            if values is not None:
                cfg.update({k:v for k,v in values.items() if k in self.defaults});p=urlsplit(cfg['endpoint'])
                if p.scheme!='http' or p.hostname not in {'127.0.0.1','localhost','::1'} or p.username or p.password or p.path not in {'','/'} or p.query or p.fragment:raise StudioError('简介翻译仅使用本机 HTTP 服务地址')
                if not 3<=int(cfg['timeout'])<=90 or not cfg['model'].strip():raise StudioError('模型名称或超时设置无效')
                if not 1<=int(cfg['max_sources'])<=16 or not 5<=int(cfg['source_timeout'])<=120:raise StudioError('简介来源查询上限或总超时无效')
                cfg['endpoint']=cfg['endpoint'].rstrip('/');con.execute("INSERT OR REPLACE INTO studio_settings VALUES('summary-translation',?)",(dumps(cfg),));self.offline_until=0
        return cfg
    def prepare(self,payload,force=False,translate=True):
        raw=clean(payload.get('summary_original') or payload.get('description'));lang=language(raw)
        invalid=invalid_reason(raw,payload.get('title',''),payload.get('code',''))
        if invalid and raw:
            log.info('summary rejected code=%s reason=%s',payload.get('code',''),invalid);raw='';lang='und'
        for record in payload.get('records',[]):
            if clean(record.get('description'))==raw and raw:
                payload={**payload,'description_ja':record.get('description_ja',''),'description_zh':record.get('description_zh',''),
                         'summary_source':record.get('source',''),'summary_source_url':record.get('source_url','')};break
        if clean(payload.get('description_ja'))==raw and raw:lang='ja'
        elif clean(payload.get('description_zh'))==raw and raw:lang='zh'
        ja=clean(payload.get('summary_ja') or payload.get('description_ja') or (raw if lang=='ja' else ''))
        zh=clean(payload.get('summary_zh') or payload.get('description_zh') or (raw if lang=='zh' else ''))
        if not raw:ja='';zh=''
        result={k:payload.get(k,'') for k in EXTRA};result['summary_ja_machine']=int(bool(payload.get('summary_ja_machine')))
        result.update(summary_original=raw,summary_ja=ja,summary_zh=zh,summary_language=lang,summary_status='empty' if not raw else 'original',summary_updated_at=now())
        if not raw:return {**payload,**result,'description':''}
        cfg=self.config();cfg['glossary']=self.glossary(raw,payload.get('code',''));key=self.cache_key(cfg,'zh');fingerprint=hashlib.sha256((raw+'\0'+key).encode()).hexdigest()
        if zh and not force and (not payload.get('summary_model') or not payload.get('summary_fingerprint') or payload['summary_fingerprint']==fingerprint):return {**payload,**result,'summary_status':'translated' if lang!='zh' else 'original','description':zh}
        cached=None if force else self.db.translation_cache(raw,'zh',key)
        cached_text=strip_store_notices(cached['translated']) if cached else ''
        if cached_text:return {**payload,**result,'summary_zh':cached_text,'summary_model':cfg['model'],'summary_fingerprint':fingerprint,'summary_status':'translated','description':cached_text}
        if not translate:return {**payload,**result,'summary_status':'pending' if lang in {'ja','en'} else 'original','description':zh or raw}
        if lang not in {'ja','en'} or not cfg['enabled']:return {**payload,**result,'description':zh or raw}
        try:
            with self.lock:
                if not force and time.monotonic()<self.offline_until:raise ValueError('本机翻译服务暂不可用')
                self.verify_model(cfg)
                parts=[]
                for i in range(0,len(raw),3500):
                    self.check_cancelled()
                    parts.append(translate_local(raw[i:i+3500],'zh',cfg['endpoint'],cfg['model'],cfg['timeout'],self.transport,
                        context='忠实保留原文语义，不补写剧情，不添加说明；无法可靠翻译的专名保留原文。现有名称对照：'+dumps(cfg['glossary'])))
                self.check_cancelled();translated=strip_store_notices('\n'.join(parts))
                if not translated or len(translated)>40000:raise ValueError('未返回有效中文译文')
                self.validate_translation(raw,translated,'zh')
                self.db.save_translation_cache(raw,'zh',key,translated,lang)
                result.update(summary_zh=translated,summary_model=cfg['model'],summary_fingerprint=fingerprint,summary_status='translated',summary_error='')
                return {**payload,**result,'description':translated}
        except Exception as error:
            if getattr(error,'kind','')=='cancelled':raise
            log.warning('summary translation model=%s failed=%s',cfg['model'],error)
            self.offline_until=time.monotonic()+60;result.update(summary_status='failed',summary_error=str(error)[:500])
            return {**payload,**result,'description':zh or raw}
    @staticmethod
    def cache_key(cfg,target):
        return 'summary:v3:'+hashlib.sha256(dumps({'endpoint':cfg['endpoint'],'model':cfg['model'],'target':target,'prompt':'faithful-v3','options':'hy-mt2-0.7-0.6-20','glossary':cfg.get('glossary',{})}).encode()).hexdigest()
    def verify_model(self,cfg):
        if self.transport is not None:return
        key=(cfg['endpoint'],cfg['model'])
        if self.model_check and self.model_check[0]==key and time.monotonic()-self.model_check[1]<60:return
        from .local_translation import ensure_local_service
        import httpx
        ensure_local_service(cfg['endpoint'])
        with httpx.Client(trust_env=False,timeout=3) as client:
            response=client.get(cfg['endpoint']+'/api/tags');response.raise_for_status()
        names={m.get('name') for m in response.json().get('models',[])}
        if cfg['model'] not in names:raise ValueError('本机尚未安装配置的翻译模型：'+cfg['model']+'；原文保留，不自动下载或切换模型')
        self.model_check=(key,time.monotonic())
    @staticmethod
    def check_cancelled():
        if CANCEL.get() is not None and CANCEL.get().is_set():raise SourceError('cancelled','简介任务已取消；已获取的原文保留')
    @staticmethod
    def validate_translation(raw,text,target):
        if re.search(r'^(?:抱歉.{0,40}(?:无法|不能)|我(?:无法|不能)(?:协助|帮助|提供)|以下是(?:翻译|译文)|I(?:\s+am|\s*\x27m)?\s+sorry|I cannot|申し訳.{0,40}(?:でき|翻訳))',text,re.I|re.S):raise ValueError('模型返回拒绝或说明文字，未保存为译文')
        minimum=.08 if language(raw)=='en' and target=='zh' else .12
        if len(raw)>100 and len(text)<max(20,len(raw)*minimum):raise ValueError('模型输出明显不完整，未保存为译文')
        for code in re.findall(r'\b[A-Z]{2,10}-\d{2,8}\b',raw,re.I):
            if code.casefold() not in text.casefold():raise ValueError('译文遗漏作品番号，未保存')
        if target=='ja' and len(raw)>40 and not re.search('[ぁ-ヿ]',text):raise ValueError('模型未返回可确认的日文译文')
    def glossary(self,text,code=''):
        from .translation_glossary import matching
        with self.db.connect() as con:
            exists=con.execute("SELECT 1 FROM sqlite_master WHERE name='metadata_labels'").fetchone()
            rows=con.execute("SELECT original,zh FROM metadata_labels WHERE zh<>''").fetchall() if exists else []
        return {**{a:b for a,b in rows if a and a in text and a!=b and language(b)!='ja'},
                **matching(self.db,text,'zh',code)}
    def state(self,code,*,clean_display=True):
        with self.db.connect() as con:row=con.execute('SELECT '+','.join(FIELDS)+' FROM works WHERE code=?',(code,)).fetchone()
        if not row:raise StudioError('作品不存在',404)
        result=dict(row)
        if clean_display:
            for field in SUMMARY_TEXT_FIELDS:result[field]=strip_store_notices(result[field])
        with self.db.connect() as con:details=con.execute('SELECT value FROM studio_settings WHERE key=?',('summary-sources:'+code,)).fetchone()
        try:result['source_checks']=[{k:v for k,v in c.items() if k in {'source','state','reason','error','http_status','fetched_at','validation_status','cached','evidence'}} for c in json.loads(details[0]).get('observations',[])] if details else []
        except (ValueError,TypeError,KeyError):result['source_checks']=[]
        with self.jobs_lock:result['running']=code in self.jobs
        return result
    def save(self,code,result,expected):
        if self.closed:return
        with self.db.connect() as con:
            con.execute('UPDATE works SET '+','.join(k+'=?' for k in FIELDS)+' WHERE code=? AND summary_original=?',
                        [result.get(k,0 if k=='summary_ja_machine' else '') for k in FIELDS]+[code,expected])
    def fetch(self,code,value):
        if not self.manager:return value
        from .summary_sources import candidates,configuration_key
        observed=[];chosen=None
        for candidate in candidates(self.manager,code):
            if self.closed:break
            observed.append(candidate)
            if candidate.get('error'):continue
            raw=clean(candidate.get('ja') or candidate.get('text') or candidate.get('zh'))
            if invalid_reason(raw,candidate.get('title',''),code):continue
            if candidate.get('validation_status') in {'pending','rejected','failed'}:continue
            candidate['text']=raw
            ranks={'ja':3,'zh':2,'en':1,'und':0}
            if chosen is None or ranks[language(raw)]>ranks[language(chosen['text'])]:chosen=candidate
            elif raw!=chosen['text']:log.info('summary conflict code=%s selected=%s other=%s',code,chosen['source'],candidate['source'])
            if language(chosen['text'])=='ja':break
        checked=now()
        with self.db.connect() as con:
            con.execute("INSERT OR REPLACE INTO studio_settings(key,value) SELECT ?,? WHERE EXISTS(SELECT 1 FROM works WHERE code=?)",('summary-sources:'+code,dumps({'checked_at':checked,'configuration':configuration_key(self.manager),'observations':observed}),code))
        if not chosen:
            # Empty local fields cannot prove an inaccessible online source has
            # no synopsis. Preserve uncertainty instead of caching a false absence.
            incomplete=any(c.get('state') in {'timeout','source_limit'} for c in observed)
            uncertain=any(c.get('error') and c.get('state') not in {'not_found','not_applicable','unsupported'} for c in observed)
            failed=uncertain or bool(observed) and all(c.get('error') for c in observed)
            return {**value,'summary_checked_at':checked,'summary_status':'incomplete' if incomplete else 'source_failed' if failed else 'no_summary','summary_error':'；'.join(c['source']+'：'+(c.get('error') or c.get('reason','')) for c in observed if c.get('error') or c.get('reason'))[:1500]}
        return self.prepare({**value,'description':chosen['text'],'summary_original':chosen['text'],'description_ja':chosen.get('ja',''),
            'description_zh':chosen.get('zh',''),'summary_ja_machine':0,'summary_model':'','summary_fingerprint':'','summary_error':'',
            'summary_source':chosen['source'],'summary_source_url':chosen['url'],'summary_checked_at':checked},translate=False)
    def refresh(self,code,force=True,fetch=True,generate_ja=False,refetch=False,targets=None):
        value=self.state(code,clean_display=False);expected=value['summary_original'];value['code']=code
        def save(result,original):
            if targets is None:
                self.save(code,result,original)
                return
            from .work_quality import decode,valid_field
            with self.db.maintenance_lock,self.db.connect() as con:
                con.execute('BEGIN IMMEDIATE')
                current=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
                if not current or current['summary_original']!=original:return
                overrides=decode(current['metadata_overrides'],{}) or {}
                if 'description' in overrides:return
                locked={row[0] for row in con.execute("""SELECT field FROM quality_field_records
                    WHERE code=? AND kind='override' AND state IN ('locked','not_applicable')""",(code,))}
                updates={field:result[field] for field in ('summary_ja','summary_zh')
                         if field in targets and field not in overrides and field not in locked
                         and not valid_field(field,current[field]) and valid_field(field,result.get(field))}
                if not updates:return
                if 'summary_ja' in updates:updates['summary_ja_machine']=result.get('summary_ja_machine',0)
                for field in ('summary_model','summary_updated_at'):
                    if result.get(field):updates[field]=result[field]
                con.execute('UPDATE works SET '+','.join(field+'=?' for field in updates)+' WHERE code=?',
                            [*updates.values(),code])
        for field in SUMMARY_TEXT_FIELDS:value[field]=strip_store_notices(value[field])
        if invalid_reason(value['summary_original'] or value['description']) and (value['summary_original'] or value['description']):value={**value,'summary_original':'','summary_ja':'','summary_zh':'','description':''}
        if not value['summary_original'] and value['description']:value=self.prepare(value,translate=False)
        if (not value['summary_original'] and fetch) or refetch:
            fresh=self.fetch(code,{**value,'summary_original':'','summary_ja':'','summary_zh':'','description':''})
            if fresh['summary_original'] or not value['summary_original']:value=fresh
        if targets is None:
            save(value,expected);expected=value['summary_original']
        self.check_cancelled()
        if value['summary_original']:
            force=force or bool(value.get('summary_model') and value['summary_model']!=self.config()['model'])
            value=self.prepare(value,force=force,translate=targets is None or 'summary_zh' in targets)
        cfg=self.config()
        generate_ja=(generate_ja or cfg['generate_japanese'] and value.get('summary_language') in {'en','zh'}
                     if targets is None else 'summary_ja' in targets)
        if generate_ja and value.get('summary_original') and value.get('summary_language') in {'zh','en'} and (not value.get('summary_ja') or force and value.get('summary_ja_machine')):
            from .translation_glossary import instruction,matching
            raw=value['summary_original'];cfg['glossary']=matching(self.db,raw,'ja',code);key=self.cache_key(cfg,'ja')
            try:
                if not cfg['enabled']:raise ValueError('本地翻译已关闭，中文原文保留')
                self.check_cancelled()
                self.verify_model(cfg)
                cached=None if force else self.db.translation_cache(raw,'ja',key)
                ja=strip_store_notices(cached['translated'] if cached else translate_local(raw,'ja',cfg['endpoint'],cfg['model'],cfg['timeout'],self.transport,instruction(cfg['glossary'])))
                self.check_cancelled()
                self.validate_translation(raw,ja,'ja')
                if not cached:self.db.save_translation_cache(raw,'ja',key,ja,value['summary_language'])
                value.update(summary_ja=ja,summary_ja_machine=1,summary_model=cfg['model'],summary_status='translated' if value['summary_zh'] else 'partial_translation')
                if value['summary_zh']:value['summary_error']=''
            except Exception as error:
                if getattr(error,'kind','')=='cancelled':raise
                value.update(summary_status='failed',summary_error=str(error)[:500])
        value['summary_updated_at']=now()
        if value['summary_status'] in {'failed','partial_translation'}:value['summary_checked_at']=now()
        save(value,expected)
        return self.state(code)
    def ensure(self,code,force=False,generate_ja=False,refetch=False):
        value=self.state(code);cfg=self.config()
        if not force:
            needs_ja=(generate_ja or cfg['generate_japanese']) and not value['summary_ja']
            if value['summary_zh'] and (not value['summary_model'] or value['summary_model']==cfg['model']) and not needs_ja:return value
            if value['summary_status'] in {'no_summary','failed','source_failed','incomplete','partial_translation'} and value['summary_checked_at']:
                from datetime import datetime,timezone
                try:
                    age=(datetime.now(timezone.utc)-datetime.fromisoformat(value['summary_checked_at'].replace('Z','+00:00'))).total_seconds()
                    with self.db.connect() as con:previous=con.execute('SELECT value FROM studio_settings WHERE key=?',('summary-sources:'+code,)).fetchone()
                    from .summary_sources import configuration_key
                    unchanged=bool(value['summary_original']) or not self.manager or previous and json.loads(previous[0]).get('configuration')==configuration_key(self.manager)
                    if age<3600 and unchanged:return value
                except ValueError:pass
        with self.jobs_lock:
            if code not in self.jobs and not self.closed:
                self.jobs[code]=threading.Event();self.executor.submit(self._run,code,force,generate_ja,refetch)
        return self.state(code)
    def _run(self,code,force,generate_ja,refetch):
        with self.jobs_lock:event=self.jobs[code]
        token=CANCEL.set(event)
        from .request_manager import REFRESH
        network_token=REFRESH.set(refetch)
        try:
            if event.is_set():raise SourceError('cancelled','简介查询已取消')
            # Source refresh bypasses HTTP caches; unchanged text still uses the
            # existing translation cache. Explicit "重新翻译" remains a model retry.
            self.refresh(code,force=force and not refetch,generate_ja=generate_ja,refetch=refetch)
        except Exception as error:
            log.exception('summary background code=%s',code)
            with self.db.connect() as con:con.execute('UPDATE works SET summary_status=?,summary_error=?,summary_checked_at=? WHERE code=?',('cancelled' if getattr(error,'kind','')=='cancelled' else 'failed',str(error)[:500],now(),code))
        finally:
            REFRESH.reset(network_token)
            CANCEL.reset(token)
            with self.jobs_lock:self.jobs.pop(code,None)
    def cancel(self,code):
        self.state(code)
        with self.jobs_lock:
            if code in self.jobs:self.jobs[code].set()
        return {'cancel_requested':True}
    def start(self):
        async def watch():
            while not self.closed:
                await asyncio.sleep(3)
                if self.settings.get().translation_provider!='ollama' and self.transport is None:continue
                with self.db.connect() as con:rows=con.execute("SELECT code FROM works WHERE summary_status='pending' OR (summary_status='' AND (summary_original<>'' OR description<>'')) LIMIT 3").fetchall()
                for row in rows:self.ensure(row[0])
        self.monitor=asyncio.create_task(watch())
    async def close(self):
        self.closed=True
        with self.jobs_lock:
            for event in self.jobs.values():event.set()
        if self.monitor:
            self.monitor.cancel()
            try:await self.monitor
            except asyncio.CancelledError:pass
        self.executor.shutdown(wait=False,cancel_futures=True)
