"""限时、限量、可取消的简介补全；复用公开来源、请求节奏及作品身份校验。"""
import hashlib,json,logging,time
from .database import now
from .sample_identity import display_matches
from .metasources.base import SourceError
from .metasources.groups import scoped
from .work_route import WorkRoute
from .metasources.budget_context import DEADLINE,CANCEL
from .synopsis_text import clean,invalid_reason,language

log=logging.getLogger('av.summaries')

def configuration_key(manager):
    config=manager.with_private(scoped(manager.configuration(),'commercial'))
    return hashlib.sha256(json.dumps({'sources':config['sources'],'official':config.get('official_sites',{}),'version':5},sort_keys=True,default=str).encode()).hexdigest()

def candidates(manager,code):
    route=WorkRoute(manager,code);evidence=[]
    limits=manager.summaries.config() if getattr(manager,'summaries',None) else {'max_sources':8,'source_timeout':45}
    deadline=min(DEADLINE.get() or float('inf'),time.monotonic()+limits['source_timeout'])
    token=DEADLINE.set(deadline)
    try:
        def providers():
            nonlocal evidence
            if route.local:yield {'id':'r18local','stage':1,'options':route.local}
            yield from route.network(evidence,{'description'})
        tried=0
        for provider in providers():
            key=provider['id'];item=provider['options']
            if CANCEL.get() is not None and CANCEL.get().is_set():raise SourceError('cancelled','简介查询已取消')
            if time.monotonic()>=deadline:
                yield {'source':'pipeline','error':'简介来源查询总时间已用完','state':'timeout','code':code};break
            try:
                if key=='r18local':evidence=route.r18()
                cache_key='summary-source-cache:'+key+':'+code
                signature=hashlib.sha256(json.dumps({'options':item,'evidence':[r.sample_identity for r in evidence],'version':5},sort_keys=True,default=str).encode()).hexdigest()
                cached=None
                if getattr(manager,'db',None):
                    with manager.db.connect() as con:
                        row=con.execute('SELECT value FROM studio_settings WHERE key=?',(cache_key,)).fetchone()
                    if row:
                        try:
                            entry=json.loads(row[0])
                            if entry['signature']==signature and entry['expires_at']>time.time():cached=entry['records']
                        except (ValueError,KeyError,TypeError):pass
                from .request_manager import REFRESH
                if cached is not None and not REFRESH.get():
                    for entry in cached:yield {**entry,'cached':True}
                    continue
                if key!='r18local':
                    if tried>=limits['max_sources']:
                        yield {'source':'pipeline','error':'已达到简介来源查询数量上限','state':'source_limit','code':code};break
                    tried+=1
                if key=='r18local':
                    records=route.select_local(evidence)
                    if not records:raise SourceError('not_found','R18 本地库未找到作品')
                else:records=[route.lookup(provider,evidence)]
                results=[]
                for record in records:
                    if not display_matches(code,record.code):raise SourceError('mismatch','简介来源番号与当前作品不符')
                    record.validated(code);proof=dict(getattr(record,'description_evidence',{}) or {})
                    proof.setdefault('basis','来源作品记录明确声明匹配番号；读取解析器独立简介字段')
                    proof.setdefault('record_code',record.code)
                    if key=='r18local':proof.setdefault('record_cid',record.source_url.rsplit('/',1)[-1])
                    elif getattr(record,'sample_identity',{}).get('record_cid'):proof.setdefault('record_cid',record.sample_identity['record_cid'])
                    if not display_matches(code,proof['record_code']):raise SourceError('mismatch','简介字段证据与当前作品不符')
                    text=clean(getattr(record,'description_ja','') or record.description or getattr(record,'description_zh',''))
                    reason=invalid_reason(text,record.title,code)
                    result={'source':key,'stage':provider['stage'],'url':proof.get('source_url') or record.source_url,'code':code,'title':record.title,'raw_text':record.description[:30000],'text':'' if reason else text,
                            'ja':clean(getattr(record,'description_ja','')) if not reason else '',
                            'zh':clean(getattr(record,'description_zh','')) if not reason else '',
                            'language':language(text),'fetched_at':now(),'evidence':proof,'validation_status':'verified' if not reason else 'empty' if not text else 'rejected',
                            'state':'success' if not reason else 'no_summary' if not text else 'invalid_summary','reason':reason,
                            'content_hash':hashlib.sha256(text.encode()).hexdigest() if text else ''}
                    results.append(result)
                if getattr(manager,'db',None):
                    with manager.db.connect() as con:con.execute('INSERT OR REPLACE INTO studio_settings VALUES(?,?)',(cache_key,json.dumps({'code':code,'signature':signature,'expires_at':time.time()+(21600 if any(r['text'] for r in results) else 3600),'records':results},ensure_ascii=False)))
                for result in results:
                    log.info('summary candidate code=%s source=%s state=%s language=%s chars=%s basis=%s',code,key,result['state'],result['language'],len(result['text']),proof['basis'])
                    yield result
            except Exception as error:
                reason=getattr(error,'kind','source_error')
                if reason=='cancelled':raise
                log.warning('summary lookup code=%s source=%s state=%s status=%s error=%s',code,key,reason,getattr(error,'status',None),error)
                yield {'source':key,'error':str(error),'state':reason,'http_status':getattr(error,'status',None),'code':code,'fetched_at':now(),'validation_status':'pending' if reason in {'uncertain_mapping','ambiguous'} else 'failed'}
    finally:DEADLINE.reset(token)
