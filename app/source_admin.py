"""One public-source list; additions are deduplicated and tested before committing."""
import asyncio,json,time
from uuid import uuid4
from urllib.parse import urlsplit
from .metasources.catalog import PRESETS,kind,supported,needs_auth,site_key
from .metasources.quality import assess,clean_record
from .metasources.http import SourceHTTP
from .metasources.identity import query_code
from .metasources.base import SourceError
from .metadata import public_url,MetadataError
from .studio_common import StudioError,dumps,require_confirmation
from .database import now
from .config import ROOT
from .task_errors import safe
from .quality_routing import CHECKED_AT, MAKERS, OFFICIAL_CHECKS, PUBLIC_CHECKS, UNVERIFIED_CHECKS, official_host


def access_record(site, network, tested, clock, enabled=True):
    """Read a persisted deadline; never infer a timer from an old error message."""
    network=network or {}
    tested=tested or {}
    result={'site':site,'state':'idle','started_at':None,'ends_at':None,
            'reason':'','last_test':{'state':tested.get('state','unchecked'),
            'checked_at':tested.get('checked_at'),'reason':safe(tested.get('last_error') or ''),
            'http_status':tested.get('http_status')}}
    if not enabled:
        return {**result,'state':'disabled'}
    reason=safe(network.get('last_error') or '')
    if network.get('manual_required'):
        return {**result,'state':'manual_required','reason':reason,'http_status':network.get('status')}
    end=network.get('cooldown_until') or 0
    start=network.get('updated_at') or 0
    if end>0:
        return {**result,'state':'cooldown' if end>clock else 'ready','ends_at':end,
                'started_at':start if 0<start<end else None,'reason':reason,'http_status':network.get('status')}
    latest_cooldown=tested.get('state')=='cooldown' or '来源处于冷却期' in result['last_test']['reason']
    if network.get('state')=='cooldown' or latest_cooldown and network.get('state') not in {'normal','recheck_required'}:
        return {**result,'state':'unknown_end','reason':reason or result['last_test']['reason']}
    return result


class SourceAdmin:
    def __init__(self,multi):self.multi=multi;self.db=multi.db

    def inventory(self):
        data=self.multi.status();stats=self.multi.metrics.all();config=self.multi.configuration()
        data['local_statistics']={key:stats.get(key) for key in ('local','r18local')}
        for source in data['items']:
            key=source['id'];source.update(type=kind(key,source['options']),supported_fields=sorted(supported(key)),statistics=stats.get(key),requires_auth=needs_auth(key))
            scopes=[v for v in config.get('groups',{}).values() if key in v.get('priority',[])]
            states=[bool(g.get('enabled',True) and g.get('source_options',{}).get(key,{}).get('enabled',source['enabled'])) for g in scopes]
            source['mixed_enabled']=bool(states and any(states) and not all(states))
        access=self.access_status()
        existing={source['id']:source for source in data['items']}
        sources=[source for source in data['items'] if source['id'] not in MAKERS and not official_host(source['base_url'])]
        for key,(name,base,prefixes,_) in MAKERS.items():
            review=OFFICIAL_CHECKS.get(key)
            url=review[1] if review else base
            found=existing.get(key) or next((s for s in data['items'] if official_host(s['base_url'])==key),{})
            enabled=found.get('enabled',True) and config.get('official_sites',{}).get(key,True) and key not in config.get('deleted_sources',())
            test=self.multi.query_tests(key,{'base_url':url,'_official':True}).get('code',{}) if url else {}
            previous=bool(review)
            status,reason=UNVERIFIED_CHECKS.get(key,('unchecked','待核实公开作品目录或解析方式'))
            sources.append({**found,'id':key,'name':name,'base_url':url,'type':'厂商官网','official':True,
                            'prefixes':prefixes.split(),'enabled':enabled,'test_example':review[0] if review else '',
                            'supported_fields':['title','description'] if review else [],'query_modes':['code'] if review else [],
                            'query_tests':{'code':test},'checked_at':test.get('checked_at') or (CHECKED_AT if previous or key in UNVERIFIED_CHECKS else None),
                            'last_error':test.get('message') or ('样本已核验番号、标题及简介' if review else reason),
                            'found_work':bool(test.get('success') or previous),'detected_fields':test.get('fields') or (['title','description'] if previous else []),
                            'state':test.get('status') or ('available' if review else status)})
        for source in sources:
            key=source['id']
            check=source.get('query_tests',{}).get('code',{})
            if not source.get('official'):
                reviewed=PUBLIC_CHECKS.get(key)==source['base_url'].rstrip('/')
                source['found_work']=bool(check.get('success') or reviewed or (source['statistics'] or {}).get('matched'))
                source['detected_fields']=check.get('fields') or sorted((source['statistics'] or {}).get('fields',{}))
                if not check and reviewed:
                    source['checked_at']=source.get('checked_at') or CHECKED_AT
                    if source['state']=='unchecked':source['state']='available'
                elif check:
                    source['state']=check.get('status',source['state'])
                    source['checked_at']=check.get('checked_at') or source.get('checked_at')
                    source['last_error']=check.get('message') or source.get('last_error')
            network=access['items'].get(key,{})
            source['availability']=('paused' if not source['enabled'] or network.get('state') in {'disabled','manual_required','cooldown','unknown_end'}
                                     else 'available' if source['state'] in {'available','partial'} and source['found_work']
                                     else 'pending' if source['state'] in {'unchecked','unsupported','not_found','actor_not_found'}
                                     else 'unavailable')
        data['items']=sorted(sources,key=lambda source:(not source.get('official'),source['name'].casefold(),source['id']))
        data.pop('priority',None);data.pop('groups',None)
        defaults=json.loads((ROOT/'config/metadata_sources.json').read_text('utf-8'))['sources']
        data['presets']=[{'id':key,**value,'present':key in config['sources'],'requires_auth':needs_auth(key)} for key,value in {**defaults,**PRESETS}.items() if key in self.multi.adapters]
        return data

    def access_status(self):
        from .request_manager import get_manager,health_entry,health_key,service_key
        manager=get_manager()
        with manager.connect() as con:
            rows={row['site']:dict(row) for row in con.execute('SELECT * FROM health')}
        policy=manager.config()
        clock=manager.clock()
        with self.db.connect() as con:
            history={row['source']:dict(row) for row in con.execute('SELECT * FROM source_health')}
        def state(url,tested=None,enabled=True):
            site,record=health_entry(url,rows,policy['aliases'],clock)
            keys={health_key(url),service_key(url,policy['aliases'])}
            return access_record(site,record,tested,clock,
                                 enabled and all(policy['sites'].get(key,{}).get('enabled',True) for key in keys))
        items={key:state(option['base_url'],history.get(key),option.get('enabled',True))
               for key,option in self.multi.configuration()['sources'].items()}
        config=self.multi.configuration()
        for key,(_,url,_,_) in MAKERS.items():
            if key in OFFICIAL_CHECKS:url=OFFICIAL_CHECKS[key][1]
            if url:items[key]=state(url,history.get(key),config.get('official_sites',{}).get(key,True))
        images=state('https://pics.dmm.co.jp')
        return {'server_time':clock,'items':items,'r18_images':images}

    def duplicate(self,values,exclude=None):
        config=self.multi.configuration();domain=site_key(values.get('base_url',''));name=str(values.get('name','')).strip().casefold()
        for key,options in config['sources'].items():
            if key==exclude:continue
            if domain and site_key(options['base_url'])==domain or name and str(options.get('name','')).strip().casefold()==name:
                return {'id':key,'name':options.get('name',key),'base_url':options['base_url']}
        maker=official_host(values.get('base_url',''))
        if maker and maker!=exclude:return {'id':maker,'name':MAKERS[maker][0],'base_url':MAKERS[maker][1]}
        return None

    def candidate_options(self,data):
        adapter=data.get('adapter_id') or ''
        presets={p['id']:p for p in self.inventory()['presets']}
        if adapter:
            if adapter not in presets:raise StudioError('没有该来源的已实现适配器')
            preset=presets[adapter];values={k:v for k,v in preset.items() if k not in {'id','present','requires_auth'}}
            values.update({k:v for k,v in data.get('source',{}).items() if v is not None})
        else:values=dict(data.get('source',{}))
        try:values['base_url']=public_url(values.get('base_url','')).rstrip('/')
        except MetadataError as error:raise StudioError(str(error)) from None
        if not str(values.get('name','')).strip():raise StudioError('请填写来源名称')
        import ipaddress,re
        parsed=urlsplit(values['base_url'])
        try:address=ipaddress.ip_address(parsed.hostname)
        except ValueError:address=None
        if parsed.hostname in {'localhost','localhost.localdomain'} or address and not address.is_global:raise StudioError('不能添加本机、内网或保留地址')
        if parsed.query or parsed.fragment:raise StudioError('基础地址不能包含查询参数或片段')
        for key in ('lookup_template','search_template','actor_search_template','catalog_template'):
            template=values.get(key,'')
            if not template:continue
            if set(re.findall(r'\{([^{}]+)\}',template))-{'code','query','page','actor_id'}:raise StudioError('查询模板占位符无效')
            if urlsplit(template).netloc!=parsed.netloc:raise StudioError('模板必须与基础地址同站')
        values.update(enabled=True,permitted=bool(values.get('permitted')))
        return adapter,values

    async def check(self,ctx,args):
        adapter,values=self.candidate_options(args)
        duplicate=self.duplicate(values)
        if duplicate:return {'duplicate':True,'existing':duplicate,'success':False,'message':'已存在同名或同站来源，请使用已有条目，不会重复添加。'}
        if not values['permitted'] and not self.multi.settings.get().auto_confirm_rules:raise StudioError('请先核对来源允许公开元数据访问；未发起网络请求')
        key=adapter or 'custom:candidate';config=self.multi.configuration();settings=self.multi.settings.get()
        client=SourceHTTP(self.multi.fetcher,proxy=settings.proxy,hosts=(urlsplit(values['base_url']).hostname,),timeout=config['timeout'],interval=config['interval'])
        await ctx.checkpoint();ctx.progress(0,1,'正在测试候选来源的实际元数据查询…')
        started=time.monotonic()
        try:
            source=self.multi.adapter(key,values,client);mode=args.get('mode','code');query=args.get('query','').strip()
            if mode not in getattr(source,'capabilities',set()):raise SourceError('unsupported','此来源没有实现所选查询方式')
            if mode=='code':
                code=query_code(query);record=await self.multi.invoke(ctx,lambda:source.lookup(code),time.monotonic()+min(30,config['timeout']*2))
                record.validated(code);record=clean_record(record)
                if not record.title and not record.actors:raise SourceError('parse_error','没有有效作品资料，不会把首页成功当作查询成功')
                result={'success':True,'status':'available' if record.complete() else 'partial','code':record.code,'title':record.title,'actors':[a.name for a in record.actors],'quality':assess(self.multi.merge(code,[record])),'message':'已返回精确匹配的真实元数据；尚未添加来源或导入作品。'}
            else:
                people=await self.multi.invoke(ctx,lambda:source.actor_search(query),time.monotonic()+min(30,config['timeout']*2))
                if not people.get('actors'):raise SourceError('actor_not_found','未取得演员候选')
                result={'success':True,'status':'available','actors':[a.name for a in people['actors'][:20]],'message':'取得真实演员候选；尚未添加来源或演员。'}
        except SourceError as error:result={'success':False,'status':error.kind,'message':str(error),'http_status':error.status}
        result['elapsed_seconds']=round(time.monotonic()-started,3);result['duplicate']=False;result['mode']=args.get('mode','code')
        identity=uuid4().hex;payload={'adapter_id':adapter,'options':values,'result':result,'configuration_hash':self.multi.config_hash(self.multi.configuration())}
        with self.db.connect() as con:con.execute('INSERT INTO review_previews VALUES(?,?,?,?,?,?,NULL)',(identity,'source_candidate','public',dumps(payload),time.time(),time.time()+900))
        return {**result,'preview_id':identity,'can_enable':bool(result['success'])}

    def add(self,identity,enabled,confirmed):
        require_confirmation(confirmed)
        with self.db.connect() as con:row=con.execute("SELECT payload,expires_at FROM review_previews WHERE id=? AND kind='source_candidate'",(identity,)).fetchone()
        if not row or row['expires_at']<time.time():raise StudioError('添加检查已过期，请重新测试',410)
        payload=json.loads(row['payload']);values=payload['options'];key=payload['adapter_id'] or 'custom:'+uuid4().hex
        if enabled and not payload['result']['success']:raise StudioError('测试未通过，只允许明确保存为停用来源')
        with self.db.maintenance_lock,self.multi.lock:
            duplicate=self.duplicate(values)
            if duplicate:raise StudioError('该来源已经存在：'+duplicate['name'],409)
            config=self.multi.configuration()
            if payload['configuration_hash']!=self.multi.config_hash(config):raise StudioError('来源配置已改变，请重新检查以避免并发重复添加',409)
            self.multi.backups.create(False,'before-public-source-add')
            values['enabled']=bool(enabled);config['sources'][key]={**values,'key':key};config['deleted_sources']=[k for k in config.get('deleted_sources',[]) if k!=key]
            if key not in config['priority']:config['priority'].append(key)
            for group in config.get('groups',{}).values():
                if key not in group['priority']:group['priority'].append(key)
            self.multi._write_configuration(config)
            self.multi.health(key,payload['result']['status'],payload['result']['message'],payload['result'].get('http_status'))
            for group in ('','commercial','amateur','uncensored'):
                opts={**values,'key':key,**({'_group':group} if group else {})}
                self.multi.save_query_test(key,opts,payload['result'].get('mode','code'),payload['result'])
        return self.inventory()

    def toggle(self,key,enabled):
        with self.db.maintenance_lock,self.multi.lock:
            config=self.multi.configuration()
            if key in MAKERS:
                config.setdefault('official_sites',{})[key]=bool(enabled)
                if key in config['sources']:
                    config['sources'][key]['enabled']=bool(enabled)
                    for group in config.get('groups',{}).values():
                        if key in group.get('source_options',{}):
                            group['source_options'][key]['enabled']=bool(enabled)
                self.multi._write_configuration(config)
                return self.inventory()
            if key not in config['sources']:raise StudioError('来源不存在',404)
            self.multi.backups.create(False,'before-public-source-toggle');config['sources'][key]['enabled']=bool(enabled)
            for group in config.get('groups',{}).values():
                if key in group.get('priority',[]):group.setdefault('source_options',{}).setdefault(key,{})['enabled']=bool(enabled)
            self.multi._write_configuration(config)
        return self.inventory()

    def edit(self,key,values):
        duplicate=self.duplicate(values,key)
        if duplicate:raise StudioError('该名称或网站已属于来源：'+duplicate['name'],409)
        values=dict(values);values.pop('group',None);self.multi.manage_source(values,key)
        with self.db.maintenance_lock,self.multi.lock:
            config=self.multi.configuration()
            for group in config.get('groups',{}).values():
                if key in group.get('source_options',{}):group['source_options'][key].update(values)
            self.multi._write_configuration(config)
        return self.inventory()
