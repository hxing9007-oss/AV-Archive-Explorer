"""Local assessment endpoints and explicit, background enrichment actions."""
import asyncio,csv,io
from collections import Counter
from typing import Literal
from fastapi import Request
from fastapi.responses import Response
from pydantic import BaseModel,ConfigDict,Field
from .work_quality import LABELS,STATES
from .quality_capabilities import sources
from .studio_common import StudioError,audit

class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid')
    codes:list[str]|None=Field(default=None,max_length=100000)
    fields:list[str]|None=Field(default=None,max_length=30)
    confirmed:bool=False
class Listing(Selection):
    q:str=Field(default='',max_length=200)
    max_score:float=Field(default=100,ge=0,le=100)
    missing:str=''
    sort:Literal['score','score_desc','code']='score'
    page:int=Field(default=1,ge=1)
    size:int=Field(default=24,ge=1,le=5000)
class Annotation(BaseModel):
    state:Literal['auto','locked','not_applicable','keep_current']
    reason:str=Field(default='',max_length=500)
    confirmed:bool=False

def install(app):
    def selection(request,value):
        if value.fields and set(value.fields)-set(LABELS):raise StudioError('未知检测字段')
        if value.codes is None:
            with request.app.state.db.connect() as con:return [r[0] for r in con.execute('SELECT code FROM works ORDER BY code')]
        import json
        with request.app.state.db.connect() as con:
            rows=con.execute('''SELECT w.code FROM json_each(?) requested
                LEFT JOIN works w ON w.code=requested.value COLLATE NOCASE ORDER BY CAST(requested.key AS INTEGER)''',
                (json.dumps(value.codes),)).fetchall()
        if any(row[0] is None for row in rows):raise StudioError('所选作品有记录已经不存在，请重新选择',404)
        return list(dict.fromkeys(row[0] for row in rows))
    async def listing(request,value):
        codes=selection(request,value)
        return await asyncio.to_thread(request.app.state.work_quality.listing,codes,value.q,value.max_score,value.missing,value.sort,value.page,value.size)
    @app.get('/api/studio/works/{code}/quality')
    async def detail(code:str,request:Request):
        return await asyncio.to_thread(request.app.state.work_quality.assess,request.app.state.catalog.require_code(code))
    @app.post('/api/studio/quality/list')
    async def reports(value:Listing,request:Request):return await listing(request,value)
    @app.post('/api/studio/quality/export')
    async def export(value:Listing,request:Request):
        value.page=1;value.size=5000;result=await listing(request,value)
        output=io.StringIO();writer=csv.writer(output);writer.writerow(['番号','标题','完整度','完整字段数','缺失字段','待验证字段','检查时间'])
        def cell(text):
            text=str(text)
            return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text
        for item in result['items']:
            writer.writerow([cell(item['code']),cell(item['title']),item['score'],item['complete_count'],'、'.join(LABELS[f] for f in item['needs']),'、'.join(LABELS[f] for f in item['pending']),item['checked_at']])
        return Response('\ufeff'+output.getvalue(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="metadata-quality.csv"'})
    @app.post('/api/studio/quality/plan')
    async def plan(value:Selection,request:Request):
        codes=selection(request,value)
        if len(codes)>5000:raise StudioError('一次最多处理 5000 部作品')
        def calculate():
            state=request.app.state;data=state.work_quality.dataset(set(codes));counts=Counter();providers={};needing=[]
            for code in codes:
                report=state.work_quality.assess(code,data);needed=state.quality_enrichment.needs(report,value.fields)
                if not needed:continue
                needing.append(code);counts.update(needed)
                _,items=sources(state.multi_source,code)
                for item in items:
                    if needed.intersection(item['fields']):providers[item['id']]={k:item[k] for k in ('id','name','fields','private','paused','capability_status','success_rate','average_seconds')}
            return {'codes':needing,'selected_count':len(codes),'query_count':len(needing),'fields':dict(counts),'sources':list(providers.values()),'labels':LABELS,
                'message':'先复用本地资料与缓存；只查询缺项。图片下载与在线来源仍受访问规则、限流和冷却保护。'}
        return await asyncio.to_thread(calculate)
    @app.post('/api/studio/quality/enrich')
    async def enrich(value:Selection,request:Request):
        return await request.app.state.quality_enrichment.start(selection(request,value),value.fields,value.confirmed)
    @app.post('/api/studio/quality/scan')
    async def scan(value:Selection,request:Request):
        codes=selection(request,value)
        if not codes or len(codes)>5000:raise StudioError('请选择 1～5000 部作品')
        selected=value.fields or list(LABELS)
        async def handler(ctx,args):
            state=request.app.state;data=await asyncio.to_thread(state.work_quality.dataset,set(args['codes']));counts=Counter();scores=[];items=[]
            for index,code in enumerate(args['codes']):
                await ctx.checkpoint();report=await asyncio.to_thread(state.work_quality.assess,code,data)
                checks=[report['fields'][field] for field in args['fields'] if report['fields'][field]['state']!='not_applicable']
                issues=[{'field':field['field'],'state':field['state'],'locked':bool(field.get('locked'))}
                        for field in checks if field['state']!='complete']
                if issues:items.append({'code':code,'issues':issues,'fillable':sorted(state.quality_enrichment.needs(report,args['fields']))})
                if args['custom_fields']:
                    scores.append(100*sum(field['state']=='complete' for field in checks)/len(checks) if checks else 100)
                    counts.update(field['field'] for field in checks if field['state']!='complete')
                else:
                    scores.append(report['score']);counts.update(report['needs'])
                if index%20==0 or index==len(args['codes'])-1:ctx.progress(index+1,len(args['codes']),'本地资料检测：'+code)
            return {'count':len(scores),'complete':len(scores)-len(items),'abnormal':len(items),'items':items,
                    'average_score':round(sum(scores)/len(scores),1) if scores else 0,
                    'fields':args['fields'],'missing':dict(counts),'local_only':True,'message':'本地检测完成，未发送网络请求。'}
        request.app.state.task_hub.register('quality_scan',handler)
        return await request.app.state.task_hub.start('quality_scan',{'codes':codes,'fields':selected,'custom_fields':bool(value.fields)})
    @app.put('/api/studio/works/{code}/quality/{field}')
    async def annotate(code:str,field:str,value:Annotation,request:Request):
        state=request.app.state
        if value.state=='keep_current':
            code=state.catalog.require_code(code)
            if not value.confirmed or field not in LABELS:raise StudioError('保留本地值需要确认',428)
            with state.db.connect() as con:
                con.execute("UPDATE quality_field_records SET state='resolved' WHERE code=? AND field=? AND kind='conflict'",(code,field))
                audit(con,'quality.keep_current',code,after={'field':field})
            return await asyncio.to_thread(state.work_quality.assess,code)
        return await asyncio.to_thread(state.work_quality.annotate,code,field,value.state,value.reason,value.confirmed)
