from __future__ import annotations
import asyncio,hashlib,io,json,os,re,time,shutil,logging,traceback
from logging.handlers import RotatingFileHandler
from dataclasses import asdict
from pathlib import Path
from threading import RLock
from uuid import uuid4
from urllib.parse import urlsplit
from PIL import Image
from .base import SourceRecord,ActorCredit,SourceError
from .http import SourceHTTP
from .groups import GROUPS,ensure_groups,route_group,scoped
from .special import MGStage,AVWiki,OnePondo,Caribbean,Heyzo,AVSox,Jav123
from .schema import install
from .dmm import DMM
from .fc2 import FC2
from .avgood import AVGood
from .custom import ConfiguredSource
from .r18dev import R18Dev
from .r18local import R18Local
from .libredmm import LibreDMM
from .javlibrary import JavLibrary
from .javdb import JavDBPublic
from .javbus_public import JavBusPublic
from .tokyohot import TokyoHot
from .aventertainment import AVEntertainment
from .dlgetchu import DLGetchu
from .javstash import JAVStash
from .quality import assess,policy,clean_record,valid
from .catalog import supported
from .metrics import SourceMetrics
from .javinfo import JavInfo
from .jav321 import Jav321
from .moodyz import Moodyz
from .seesaa import SeesaaSynopsis
from .wikipedia import Wikipedia
from .credentials import Credentials
from .identity import query_code,same_code
from ..config import ROOT,within_project
from ..database import now,actor_name
from ..language import match_key,local_genre
from ..sources import normalize_code,CrawlError
from ..code_aliases import aliases,variants
from ..studio_common import StudioError,audit,dumps
from ..metadata import public_url,MetadataError
from ..video import code_key

ADAPTERS={a.key:a for a in (AVGood,Wikipedia,R18Dev,R18Local,JavInfo,Jav321,DMM,FC2,MGStage,AVWiki,OnePondo,Caribbean,Heyzo,AVSox,Jav123,LibreDMM,JavLibrary,JavDBPublic,JavBusPublic,TokyoHot,AVEntertainment,DLGetchu,JAVStash,Moodyz,SeesaaSynopsis)}
FIELDS=('title','cover_url','large_cover_url','release_date','publisher','studio','duration','series','director','description','actors','genres','tags')


_LOG_LOCK=RLock()
_LOG_HANDLERS={}


class MultiSource:
    def __init__(self,db,settings,metadata,catalog,backups,fetcher=None,adapters=None):
        self.db=db;self.settings=settings;self.metadata=metadata;self.catalog=catalog;self.backups=backups
        self.fetcher=fetcher;self.adapters=adapters or ADAPTERS;self.lock=RLock();self.client=None;self.client_key=None
        self.credentials=Credentials(db)
        from ..private_sources import PrivateSources
        self.private_sources=PrivateSources(db)
        self.metrics=SourceMetrics(db)
        from ..summaries import Summaries
        self.summaries=Summaries(db,settings)
        from ..summaries import install as install_summaries
        install_summaries(db,backups.snapshot)
        self.summaries.manager=self
        self.logger=logging.getLogger('av.online');self.logger.setLevel(logging.INFO)
        install(db,backups.snapshot)
        self.path=within_project(os.environ.get('METADATA_SOURCE_CONFIG') or db.data_dir/'metadata_sources.json')
        if not self.path.exists():
            self.path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/'config/metadata_sources.json',self.path)
        self.upgrade_configuration()
        self.metadata.source_is_deleted=lambda identity:'custom:'+str(identity) in self.deleted_keys()
        log_path=(db.data_dir/'logs/online.log').resolve();log_path.parent.mkdir(parents=True,exist_ok=True)
        self.log_path=str(log_path)
        self.log_open=True
        with _LOG_LOCK:
            if self.log_path in _LOG_HANDLERS:
                handler,users=_LOG_HANDLERS[self.log_path]
            else:
                handler=RotatingFileHandler(log_path,maxBytes=2_000_000,backupCount=2,encoding='utf-8',delay=True)
                handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
                summary_logger=logging.getLogger('av.summaries');summary_logger.setLevel(logging.INFO)
                self.logger.addHandler(handler);summary_logger.addHandler(handler)
                users=0
            _LOG_HANDLERS[self.log_path]=(handler,users+1)

    def close_log(self):
        with _LOG_LOCK:
            if not self.log_open:return
            self.log_open=False
            handler,users=_LOG_HANDLERS[self.log_path]
            if users>1:
                _LOG_HANDLERS[self.log_path]=(handler,users-1)
            else:
                del _LOG_HANDLERS[self.log_path]
                self.logger.removeHandler(handler)
                logging.getLogger('av.summaries').removeHandler(handler)
                handler.close()

    def deleted_keys(self):
        try:return set(json.loads(self.path.read_text('utf-8')).get('deleted_sources',[]))
        except (OSError,ValueError,TypeError):return set()

    def upgrade_configuration(self):
        current=json.loads(self.path.read_text('utf-8'));version=current.get('version',1)
        if version>=7:return
        if version==6:
            from .catalog import PRESETS
            self.backups.create(False,'before-synopsis-sources-v7')
            deleted=set(current.get('deleted_sources',[]))
            for key in ('moodyz','libredmm','seesaa'):
                if key in deleted or key not in self.adapters:continue
                current.setdefault('sources',{}).setdefault(key,{**PRESETS[key],'enabled':True})
                if key not in current['priority']:current['priority'].append(key)
                for group in current.get('groups',{}).values():
                    if key not in group['priority']:group['priority'].append(key)
            current['version']=7;self._write_configuration(current);return
        if version==5:
            self.backups.create(False,'before-source-groups-v6')
            defaults=json.loads((ROOT/'config/metadata_sources.json').read_text('utf-8'))
            self._write_configuration(ensure_groups(current,defaults));self.upgrade_configuration();return
        self.backups.create(False,'before-source-catalog-v5')
        defaults=json.loads((ROOT/'config/metadata_sources.json').read_text('utf-8'))
        if version<4:
            legacy=self.settings.get()
            if 'javbus' in legacy.sources:self.settings.save({'sources':[key for key in legacy.sources if key!='javbus'] or ['javdb']})
            current.setdefault('sources',{}).update({k:defaults['sources'][k] for k in ('r18dev','javinfo')})
            old=['avsox','avbase','dmm','javlibrary','fc2','javbus','javdb'];priority=current.get('priority',old)
            current['priority']=['r18dev','javinfo','dmm','fc2'] if priority==old else list(dict.fromkeys(['r18dev','javinfo',*priority]))
            current['sources']['wikipedia']=defaults['sources']['wikipedia']
            retired={'avsox','avbase','javlibrary','javbus','javdb'}
            for key in retired:current['sources'].pop(key,None)
            current['sources']['avgood']=defaults['sources']['avgood']
            current['priority']=list(dict.fromkeys(['avgood',*(k for k in current['priority'] if k not in retired|{'javinfo','dmm'})]))
        if 'jav321' not in current.get('deleted_sources',[]):
            current.setdefault('sources',{}).setdefault('jav321',defaults['sources']['jav321'])
            current['priority']=list(dict.fromkeys([*current.get('priority',[]),'jav321']))
        current=ensure_groups(current,defaults)
        temporary=self.path.with_suffix('.tmp');temporary.write_text(dumps(current),'utf-8');temporary.replace(self.path)
        self.upgrade_configuration()

    def configuration(self):
        try:config=json.loads(self.path.read_text('utf-8'))
        except (OSError,ValueError):raise StudioError('多数据源配置文件无效，请检查 metadata_sources.json') from None
        sources=config.get('sources',{});priority=config.get('priority',[])
        if not isinstance(sources,dict) or not isinstance(priority,list) or not all(isinstance(k,str) for k in priority):raise StudioError('数据源优先级配置格式无效')
        for source in self.metadata.sources():
            key='custom:'+str(source['id']);sources[key]={**sources.get(key,{}),**source,'key':key};priority=priority+[key] if key not in priority else priority
        with self.db.connect() as con:actor_sources=[dict(r) for r in con.execute("SELECT * FROM public_actor_sources WHERE adapter='generic'")]
        for source in actor_sources:
            key='custom:actor-'+str(source['id'])
            options={'name':source['name'],'base_url':source['base_url'],'kind':source['kind'],'enabled':bool(source['enabled']),'permitted':bool(source['permitted']),
                'actor_search_template':source['search_template'],'catalog_template':source['catalog_template'],'profile_map':json.loads(source['profile_map']),
                'catalog_map':json.loads(source['catalog_map']),'items_path':source['items_path'],'actor_items_path':source['items_path'],'key':key}
            sources[key]={**sources.get(key,{}),**options};priority=priority+[key] if key not in priority else priority
        deleted=set(config.get('deleted_sources',[]))
        sources={key:value for key,value in sources.items() if key not in deleted};priority=[key for key in priority if key not in deleted]
        if any(key not in sources for key in priority):raise StudioError('优先级包含未配置的数据源')
        settings=self.settings.get()
        for key in ('javbus','javdb'):
            if key in sources:sources[key]={**sources[key],'base_url':settings.base_url(key)}
        for key,value in sources.items():
            if not isinstance(value,dict) or not isinstance(value.get('base_url'),str):raise StudioError('数据源配置缺少有效基础地址')
            if key=='javbus' or urlsplit(value['base_url']).hostname in {'javbus.com','www.javbus.com'}:value['enabled']=False
        config['sources']=sources;config['priority']=list(dict.fromkeys(priority))
        values=self.credentials.values()
        for key,ready in [('javinfo',bool(values['javinfo_key'])),('dmm',bool(values['dmm_api_id'] and values['dmm_affiliate_id']))]:
            if ready and key in sources and key not in config['priority']:config['priority'].append(key)
        config['timeout']=max(3,min(30,float(config.get('timeout',10))));config['interval']=max(.8,min(10,float(config.get('interval',1.2))))
        config['cache_seconds']=max(60,min(86400,int(config.get('cache_seconds',21600))))
        return config

    def http(self,config):
        key=(self.settings.get().proxy,config['timeout'],config['interval'])
        with self.lock:
            if self.client is None or self.client_key!=key:
                self.client=SourceHTTP(self.fetcher,proxy=key[0],timeout=key[1],interval=key[2],hosts=tuple(dict.fromkeys([urlsplit(v['base_url']).hostname for v in config['sources'].values()]+['wikipedia.org','wikimedia.org','pics.dmm.co.jp','r18.dev','fc2.com','mgstage.com','1pondo.tv','caribbeancom.com','heyzo.com'])))
                self.client_key=key
            return self.client

    def config_hash(self,config):
        return hashlib.sha256((dumps(config)+dumps(self.credentials.values())).encode()).hexdigest()

    def query_test_signature(self,key,options):
        return hashlib.sha256((key+json.dumps(options,sort_keys=True,ensure_ascii=False)+json.dumps(self.credentials.values(),sort_keys=True)).encode()).hexdigest()

    def query_tests(self,key,options):
        with self.db.connect() as con:row=con.execute('SELECT value FROM studio_settings WHERE key=?',('source-query-tests:'+options.get('_group','')+':'+key,)).fetchone()
        if not row:return {}
        data=json.loads(row[0])
        return data.get('modes',{}) if data.get('signature')==self.query_test_signature(key,options) else {}

    def declared_query_modes(self,key,options):
        capabilities=ConfiguredSource({**options,'key':key},None).capabilities if key.startswith('custom:') else getattr(self.adapters.get(key),'capabilities',{'code'})
        return [mode for mode in ('code','actor') if mode in capabilities]

    def query_modes(self,key,options):
        tests=self.query_tests(key,options)
        return [mode for mode in self.declared_query_modes(key,options) if tests.get(mode,{}).get('status')!='unsupported']

    def save_query_test(self,key,options,mode,result):
        tests=self.query_tests(key,options)
        tests[mode]={'status':result['status'],'success':bool(result.get('success')),'checked_at':now(),'message':result.get('message','')[:500],
                     **{key:result[key] for key in ('code','fields','accessed','parsed','image_verified','http_status','image_error') if key in result}}
        data={'signature':self.query_test_signature(key,options),'modes':tests}
        with self.db.connect() as con:
            con.execute('INSERT INTO studio_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('source-query-tests:'+options.get('_group','')+':'+key,dumps(data)))

    def status(self,group=None):
        config=self.configuration()
        if group:config=scoped(config,group)
        with self.db.connect() as con:
            rows=con.execute('SELECT * FROM source_health').fetchall();health={r['source']:dict(r) for r in rows}
            if group:
                for r in rows:
                    if r['source'].startswith(group+':'):health[r['source'][len(group)+1:]]={**dict(r),'source':r['source'][len(group)+1:]}
        credentials=self.credentials.values()
        from ..request_manager import get_manager,health_entry
        protection=get_manager();states={row['site']:row for row in protection.status()['sites']}
        for key,options in config['sources'].items():
            if key=='r18local' or options.get('private'):continue
            _,current=health_entry(options['base_url'],states,protection.config()['aliases'],protection.clock())
            if current and (current['manual_required'] or current['cooldown_until']>time.time()):
                health[key]={**health.get(key,{}),'state':current['state'],'last_error':current['last_error'] or '来源访问保护已暂停请求','http_status':current['status']}
        for key,ready in [('javinfo',bool(credentials['javinfo_key'])),('dmm',bool(credentials['dmm_api_id'] and credentials['dmm_affiliate_id']))]:
            if not ready:health[key]={**health.get(key,{}),'state':'credentials_required','last_error':'需要配置本人 API 授权'}
        defaults=json.loads((ROOT/'config/metadata_sources.json').read_text('utf-8'))['sources']
        return {'group':group,'groups':[{'id':g,'name':GROUPS[g],'enabled':v.get('enabled',True),'priority':v.get('priority',[])} for g,v in config.get('groups',{}).items()],'priority':config['priority'],'config_file':str(self.path),'log_file':self.log_path,
            'deleted_builtin_sources':[{'id':key,'name':value.get('name',key)} for key,value in defaults.items() if key in self.deleted_keys() and key in self.adapters],
            'items':[
            {'id':key,'name':config['sources'][key].get('name',key),'base_url':config['sources'][key]['base_url'],
              'capabilities':sorted(ConfiguredSource({**config['sources'][key],'key':key},None).capabilities if key.startswith('custom:') else getattr(self.adapters.get(key),'capabilities',{'code'})),
               'query_modes':self.query_modes(key,config['sources'][key]),'query_tests':self.query_tests(key,config['sources'][key]),
              'options':{k:v for k,v in config['sources'][key].items() if k in {'name','base_url','enabled','permitted','kind','lookup_template','search_template','actor_search_template','catalog_template','items_path','actor_items_path','field_map','profile_map','catalog_map','has_more_path','total_path'}},
             'enabled':config['sources'][key].get('enabled',True),**health.get(key,{'state':'unchecked','checked_at':None,'last_error':'尚未检查'})}
              for key in dict.fromkeys([*config['priority'],*config['sources']])]}

    def health(self,key,state,error='',status=None,group=None):
        if group:key=group+':'+key
        with self.db.connect() as con:con.execute('INSERT INTO source_health VALUES(?,?,?,?,?) ON CONFLICT(source) DO UPDATE SET state=excluded.state,checked_at=excluded.checked_at,last_error=excluded.last_error,http_status=excluded.http_status',(key,state,now(),error,status))

    def adapter(self,key,options,client):
        options={**options,'_credentials':self.credentials.values()}
        if key.startswith('custom:'):
            if not options.get('permitted') and not self.settings.get().auto_confirm_rules:raise SourceError('restricted','请在设置中确认此公开来源允许元数据查询',428)
            return ConfiguredSource({**options,'key':key},client)
        if key not in self.adapters:raise SourceError('unsupported','没有注册此数据源适配器')
        return self.adapters[key](options,client)

    def manage_source(self,values,key=None):
        values=dict(values);group=values.pop('group',None) or ('commercial' if key is None else None);name=str(values.get('name','')).strip()
        if not name or len(name)>100:raise StudioError('请填写 1～100 字的数据源名称')
        try:base=public_url(values.get('base_url','')).rstrip('/')
        except MetadataError as error:raise StudioError(str(error)) from None
        parsed=urlsplit(base)
        if parsed.query or parsed.fragment:raise StudioError('基础地址不能包含查询参数或片段')
        import ipaddress
        try:address=ipaddress.ip_address(parsed.hostname)
        except ValueError:address=None
        if parsed.hostname in {'localhost','localhost.localdomain'} or address and not address.is_global:raise StudioError('只支持公开资料站，不能配置本机或内网地址')
        for field in ('lookup_template','search_template','actor_search_template','catalog_template'):
            template=str(values.get(field,'')).strip();values[field]=template
            if not template:continue
            if set(re.findall(r'\{([^{}]+)\}',template))-{'code','query','actor_id','page'}:raise StudioError('模板包含不支持的占位符')
            target=template
            for token in ('code','query','actor_id','page'):target=target.replace('{'+token+'}','demo')
            try:target=public_url(target)
            except MetadataError as error:raise StudioError(str(error)) from None
            if urlsplit(target).netloc!=parsed.netloc:raise StudioError('查询及目录模板必须与基础地址同站')
        for field in ('field_map','profile_map','catalog_map'):
            mapping=values.get(field) or {}
            if not isinstance(mapping,dict) or len(mapping)>40 or any(not isinstance(k,str) or not isinstance(v,str) or len(v)>500 for k,v in mapping.items()):raise StudioError('字段映射必须是字符串键值 JSON 对象')
        with self.db.maintenance_lock,self.lock:
            config=self.configuration()
            if key is None:
                from .catalog import site_key
                duplicate=next((v for v in config['sources'].values() if site_key(v['base_url'])==site_key(base) or str(v.get('name','')).strip().casefold()==name.casefold()),None)
                if duplicate:raise StudioError('已存在同站或同名来源：'+duplicate.get('name',''),409)
            key=key or 'custom:'+uuid4().hex
            if key not in config['sources'] and not key.startswith('custom:'):raise StudioError('数据源不存在',404)
            custom=key.startswith('custom:')
            if custom and not any(values.get(k) for k in ('lookup_template','search_template','catalog_template','actor_search_template')):raise StudioError('自定义来源至少配置一个真实查询或目录模板')
            if values.get('kind','html') not in {'html','json'}:raise StudioError('仅支持 HTML 或公开 JSON')
            self.backups.create(False,'before-source-config')
            if group and key in config['sources']:
                if group not in GROUPS:raise StudioError('未知分组')
                target=config['groups'][group];target.setdefault('source_options',{})[key]={**target.get('source_options',{}).get(key,{}),**values,'base_url':base}
                if key not in target['priority']:target['priority'].append(key)
                self._write_configuration(config);return self.status(group)
            previous=config['sources'].get(key,{})
            config['sources'][key]={**previous,**values,'name':name,'base_url':base,'key':key}
            if re.fullmatch(r'custom:\d+',key):
                self.metadata.save_source({**config['sources'][key],'search_template':values.get('lookup_template') or values.get('search_template','')},int(key.split(':')[1]))
            if re.fullmatch(r'custom:actor-\d+',key):
                with self.db.connect() as con:con.execute('''UPDATE public_actor_sources SET name=?,base_url=?,kind=?,enabled=?,permitted=?,search_template=?,catalog_template=?,items_path=?,profile_map=?,catalog_map=? WHERE id=?''',
                    (name,base,values.get('kind','html'),int(values.get('enabled',True)),int(values.get('permitted',False)),values.get('actor_search_template',''),values.get('catalog_template',''),values.get('items_path',''),dumps(values.get('profile_map',{})),dumps(values.get('catalog_map',{})),int(key.rsplit('-',1)[1])))
            if key not in config['priority']:config['priority'].append(key)
            if group:
                target=config['groups'][group]
                if key not in target['priority']:target['priority'].append(key)
                target.setdefault('source_options',{})[key]=dict(values)
            self._write_configuration(config)
        return self.status()

    def groups_status(self):
        return {'items':[{**g,'sources':self.status(g['id'])['items']} for g in self.status()['groups']]}

    def update_group(self,group,priority=None,enabled=None,source=None,source_enabled=None,remove=False):
        if group not in GROUPS:raise StudioError('未知数据源分组')
        with self.db.maintenance_lock,self.lock:
            config=self.configuration();target=config['groups'][group];known=target['priority']
            if priority is not None:
                if len(priority)!=len(set(priority)) or set(priority)!=set(known):raise StudioError('请提交该分组完整且不重复的顺序')
                target['priority']=priority
            if enabled is not None:target['enabled']=bool(enabled)
            if source is not None:
                if source not in known:raise StudioError('来源不属于该分组',404)
                if remove:target['priority']=[k for k in known if k!=source];target.setdefault('removed',[]).append(source);target.setdefault('source_options',{}).pop(source,None)
                elif source_enabled is not None:target.setdefault('source_options',{}).setdefault(source,{})['enabled']=bool(source_enabled)
            self.backups.create(False,'before-source-group-update');self._write_configuration(config)
        return self.groups_status()

    def catalog_configuration(self):
        config=self.configuration();sources={};priority=[]
        for group in GROUPS:
            part=scoped(config,group)
            for key in part['priority']:
                if key not in sources:sources[key]=part['sources'][key];priority.append(key)
        return self.with_private({**config,'sources':sources,'priority':priority})

    def work_catalog_configuration(self):
        from ..quality_routing import MAKERS,official_host
        from ..work_route import WorkRoute
        config=self.catalog_configuration()
        route=WorkRoute(self,'DEMO-001')
        sources={key:option for key,option in config['sources'].items() if key=='r18local' or
                 (key not in MAKERS and not official_host(option['base_url']) and route.allowed(key,option))}
        return {**config,'sources':sources,'priority':sorted(sources,key=lambda key:
                  (key!='r18local',urlsplit(sources[key]['base_url']).hostname or '',key))}

    def with_private(self,config):
        try:options=self.private_sources.options()
        except (StudioError,ValueError,OSError):return config
        if not options:return config
        return {**config,'sources':{**config['sources'],'r18local':options},'priority':['r18local',*[key for key in config['priority'] if key!='r18local']]}

    def delete_source(self,key,confirmed=False):
        from ..studio_common import require_confirmation
        require_confirmation(confirmed)
        with self.db.maintenance_lock,self.lock:
            config=self.configuration()
            if key not in config['sources']:raise StudioError('数据源不存在或已删除',404)
            backup=self.backups.create(False,'before-source-delete')
            config['deleted_sources']=list(dict.fromkeys([*config.get('deleted_sources',[]),key]))
            config['sources'].pop(key);config['priority']=[value for value in config['priority'] if value!=key]
            self._write_configuration(config)
            with self.db.connect() as con:audit(con,'sources.delete',key,after={'backup':backup['id'],'metadata_preserved':True})
        return self.status()

    def restore_source(self,key,confirmed=False):
        from ..studio_common import require_confirmation
        require_confirmation(confirmed)
        defaults=json.loads((ROOT/'config/metadata_sources.json').read_text('utf-8'))['sources']
        with self.db.maintenance_lock,self.lock:
            config=self.configuration()
            if key not in defaults or key not in self.adapters or key not in self.deleted_keys():raise StudioError('没有可以重新添加的内置来源',404)
            self.backups.create(False,'before-source-restore')
            config['deleted_sources']=[value for value in config.get('deleted_sources',[]) if value!=key]
            config['sources'][key]=defaults[key];config['priority'].append(key);self._write_configuration(config)
        return self.status()

    def _write_configuration(self,config):
        temporary=self.path.with_suffix('.tmp');temporary.write_text(dumps(config),'utf-8');temporary.replace(self.path)
        self.client=None
        with self.db.connect() as con:audit(con,'sources.configure','metadata_sources',after={'priority':config['priority']})

    async def check_task(self,ctx,args):
        config=self.configuration();client=self.http(config)
        for i,key in enumerate(config['priority']):
            await ctx.checkpoint();options=config['sources'][key]
            ctx.progress(i,len(config['priority']),'正在检查 '+options.get('name',key))
            if not options.get('enabled',True):self.health(key,'disabled');continue
            try:
                if key in {'dmm','javinfo'}:
                    values=self.credentials.values()
                    ready=bool(values['dmm_api_id'] and values['dmm_affiliate_id']) if key=='dmm' else bool(values['javinfo_key'])
                    if not ready:raise SourceError('credentials_required','需要配置本人 API 授权')
                    self.health(key,'configured','授权已保存，需实际搜索验证；此状态不代表搜索成功');continue
                await asyncio.to_thread(client.get,self.adapter(key,options,client).check_url())
                self.health(key,'reachable','入口可访问；不代表已验证作品解析')
            except SourceError as e:self.health(key,e.kind,str(e),e.status)
            except Exception:self.health(key,'parse_error','来源检查失败，其他来源继续')
        ctx.progress(len(config['priority']),len(config['priority']),'数据源检查完成')
        return self.status()

    async def invoke(self,ctx,call,deadline):
        from .budget_context import DEADLINE,CANCEL
        from threading import Event
        signal=Event();token=DEADLINE.set(deadline);cancel_token=CANCEL.set(signal)
        worker=asyncio.create_task(asyncio.to_thread(call))
        try:
            while not worker.done():
                await ctx.checkpoint()
                remaining=deadline-time.monotonic()
                if remaining<=0:raise SourceError('timeout','查询总时间预算已用完')
                await asyncio.wait([worker],timeout=min(.15,remaining))
            return worker.result()
        except BaseException:
            signal.set()
            if getattr(ctx,'drain_worker',False) and not asyncio.current_task().cancelling():
                # A detail-page worker may be applying validated fields. Let
                # it exit its transaction before deletion can proceed.
                await asyncio.gather(worker,return_exceptions=True)
            else:worker.cancel()
            raise
        finally:DEADLINE.reset(token);CANCEL.reset(cancel_token)

    async def lookup_task(self,ctx,args):
        from ..task_hub import TaskCancelled
        mode=args.get('mode','code')
        if mode!='code':return await self.search_task(ctx,args)
        from ..work_route import WorkRoute
        from ..task_errors import safe
        code=query_code(args.get('q') or args['code']);route=WorkRoute(self,code,args.get('group'));config=route.config
        settings=policy(config);query_mode=args.get('query_mode') or settings.get('default_mode','smart')
        trusted=self.local_record(code)
        trusted_key=trusted.public() if trusted else {};trusted_key.pop('fetched_at',None)
        signature=self.config_hash({**config,'priority':sorted(config['sources']),'_query_mode':query_mode,'_trusted_record':trusted_key,'_code_prefix_aliases':aliases(),'_route_version':3})
        if not args.get('force'):
            with self.db.connect() as con:cached=con.execute('SELECT payload FROM source_work_previews WHERE code=? AND config_hash=? AND expires_at>? ORDER BY created_at DESC LIMIT 20',(code,signature,time.time())).fetchall()
            for row in cached:
                previous=json.loads(row['payload'])
                if previous.get('lookup_mode','code')=='code':
                    previous['actors']=self.decorate_actors(previous['actors'])
                    return {**previous,'cached':True}
        records=[];errors=[];attempted=[];started=time.monotonic();deadline=started+settings['total_timeout'];stop_reason='sources_exhausted'
        if trusted:
            trusted=clean_record(trusted)
            if trusted.title or trusted.actors:
                records.append(trusted);self.metrics.add('local','matched',0,[f for f in FIELDS if valid(f,getattr(trusted,f))]);ctx.progress(message='已读取应用本地资料；正在检查缺失字段')
        def enough(payload):
            if 'r18local' in config['sources']:
                return not assess(payload,settings)['missing']
            if query_mode=='quick' or not settings.get('enabled',True):return bool(records)
            q=assess(payload,settings)
            return q['satisfied'] and (not settings.get('optional_fields') or not q['missing'])
        activity=[];local_records=[]
        def progress(key,name,stage,state,**extra):
            entry={'source':key,'name':name,'stage':stage,'state':state,**extra}
            activity[:]=[row for row in activity if row['source']!=key]+[entry]
            ctx.progress(message=f'阶段 {stage} · {name}',source_activity={'code':code,'sources':activity.copy()})
        progress('r18local','R18 本地数据库',1,'searching')
        try:
            local_records=await self.invoke(ctx,route.r18,deadline)
            local=route.select_local(local_records)
            records[:0]=[clean_record(record) for record in local]
            raw=self.merge(code,local)
            progress('r18local','R18 本地数据库',1,'completed' if local else 'not_found' if route.local else 'skipped',
                     code=code if local else '',fields=[f for f in FIELDS if valid(f,raw.get(f))])
        except (SourceError,StudioError,OSError) as error:
            kind=getattr(error,'kind','source_unavailable')
            errors.append({'source':'r18local','kind':kind,'message':safe(error)})
            progress('r18local','R18 本地数据库',1,kind,error=safe(error))
        maker,basis=route.manufacturer(local_records)
        candidates=list(route.network(local_records,FIELDS))
        if not any(source['stage']==2 for source in candidates):
            progress('manufacturer','厂商官网',2,'skipped',error=basis+'；没有可用的已验证官网')
        for provider in candidates:
            key=provider['id'];stage=provider['stage'];name=provider['name']
            await ctx.checkpoint()
            merged=self.merge(code,records)
            if key!='r18local' and records and enough(merged):stop_reason='complete';break
            if len(attempted)>=settings['max_sources']:stop_reason='source_budget';break
            if time.monotonic()>=deadline:stop_reason='time_budget';break
            missing=set(assess(merged,settings)['missing'])
            if records and not missing.intersection(provider['fields']):
                progress(key,name,stage,'skipped',error='没有需要由此来源补齐的字段');continue
            attempted.append(key);source_started=time.monotonic();before={f:valid(f,merged.get(f)) for f in FIELDS}
            progress(key,name,stage,'searching')
            try:
                record=await self.invoke(ctx,lambda:route.lookup(provider,local_records),deadline)
                if not record.title and not record.actors:raise SourceError('parse_error','返回内容只有占位符，没有有效标题或演员')
                records.append(record)
                merged=self.merge(code,records)
                contribution=[f for f in FIELDS if not before[f] and valid(f,merged.get(f))]
                self.metrics.add(key,'matched',time.monotonic()-source_started,contribution)
                self.health(key,'available' if record.complete() else 'partial')
                progress(key,name,stage,'completed',code=record.original_code or record.code,fields=contribution,
                         missing=sorted(missing-set(contribution)))
                if enough(merged):stop_reason='complete';break
            except TaskCancelled:raise
            except (SourceError,CrawlError) as error:
                kind=getattr(error,'kind','parse_error');self.metrics.add(key,kind,time.monotonic()-source_started)
                self.health(key,kind,safe(error),getattr(error,'status',None));errors.append({'source':key,'kind':kind,'message':safe(error),'http_status':getattr(error,'status',None)})
                progress(key,name,stage,kind,error=safe(error),http_status=getattr(error,'status',None))
                if kind=='timeout' and time.monotonic()>=deadline:stop_reason='time_budget';break
            except Exception:
                self.metrics.add(key,'parse_error',time.monotonic()-source_started)
                self.logger.error('Search parser exception source=%s frames=%s',key,''.join(traceback.format_tb(__import__('sys').exc_info()[2])))
                errors.append({'source':key,'kind':'parse_error','message':'来源结构无法验证，已保留原有资料并继续回退'})
                progress(key,name,stage,'parse_error',error='来源结构无法验证')
        await ctx.checkpoint()
        if not records:
            return {'code':code,'found':False,'actors':[],'errors':errors,'outcome':self.outcome(errors),'stop_reason':stop_reason,'message':'本地和允许访问的在线来源均未取得可验证元数据，未保存空作品。'}
        payload=self.merge(code,records);quality=assess(payload,settings)
        payload.update(id=uuid4().hex,found=True,errors=errors,local_fallback=bool(trusted and attempted and len(records)==1),local_only=all(r.source in {'local','r18local'} for r in records),cached=False,lookup_mode='code',query_mode=query_mode,quality=quality,stop_reason=stop_reason,attempted_sources=attempted,elapsed_seconds=round(time.monotonic()-started,3),records=[r.public() for r in records])
        payload['group']=config.get('active_group',route_group(code));payload['actors']=self.decorate_actors(payload['actors']);payload['source_activity']=activity
        with self.db.connect() as con:con.execute('INSERT INTO source_work_previews VALUES(?,?,?,?,?,?)',(payload['id'],code,signature,dumps(payload),time.time(),time.time()+config['cache_seconds']))
        ctx.progress(len(attempted),len(attempted),'元数据查询完成；完整度 '+str(quality['score'])+'%，等待选择确认',errors=[e['source']+'：'+e['message'] for e in errors])
        return payload

    @staticmethod
    def outcome(errors):
        kinds={e.get('kind') for e in errors}
        if kinds and kinds<={'credentials_required','unsupported','not_applicable'}:return 'needs_configuration'
        if kinds and kinds<={'not_found','actor_not_found','unsupported','not_applicable'}:return 'not_found'
        if 'parse_error' in kinds:return 'parse_failed'
        return 'source_failed'

    async def refresh_work_task(self,ctx,args):
        code=self.catalog.require_code(args['code']);p=await self.lookup_task(ctx,{'code':code,'force':True})
        if not p.get('found'):raise StudioError(p.get('message','来源未返回可靠资料'),502)
        p=await asyncio.to_thread(self.prepare_payload,p)
        self.backups.snapshot('before-work-metadata-refresh')
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE');self.save_work(con,p);audit(con,'work.metadata.refresh',code)
        self.catalog.refresh_text([code])
        return {'code':code,'message':'元数据已补齐；原文与翻译状态已保存','summary_status':p.get('summary_status')}

    def store_records(self,records,errors=None):
        code=records[0].code;payload=self.merge(code,records)
        payload.update(id=uuid4().hex,found=True,errors=errors or [],local_fallback=False,cached=False,lookup_mode='title',records=[r.public() for r in records])
        payload['actors']=self.decorate_actors(payload['actors'])
        config=self.configuration()
        with self.db.connect() as con:con.execute('INSERT INTO source_work_previews VALUES(?,?,?,?,?,?)',(payload['id'],code,self.config_hash(config),dumps(payload),time.time(),time.time()+config['cache_seconds']))
        return payload

    async def search_task(self,ctx,args):
        mode=args.get('mode','title');query=str(args.get('q') or args.get('code') or '').strip();page=int(args.get('page',1))
        if mode not in {'title','actor','actor_works'} or not query:raise StudioError('请选择查询类型并输入内容')
        config=self.configuration()
        if args.get('group'):config=scoped(config,args['group'])
        else:
            active=self.catalog_configuration();config={**config,'sources':active['sources'],'priority':[k for k in config['priority'] if k in active['sources']]}
        config=self.with_private(config);client=self.http(config);errors=[]
        if mode in {'title','actor_works'}:
            from ..quality_routing import MAKERS,official_host
            from ..work_route import WorkRoute
            route=WorkRoute(self,'DEMO-001',args.get('group'))
            enabled=not args.get('group') or config.get('groups',{}).get(args['group'],{}).get('enabled',True)
            online=sorted(key for key in config['sources'] if key!='r18local') if enabled else []
            config={**config,'priority':['r18local',*online]}
        self.logger.info('Search start mode=%s query=%s page=%d',mode,query[:150].replace('\n',' '),page)
        if mode=='actor' and not args.get('force'):
            with self.db.connect() as con:
                cached=con.execute("SELECT id,payload FROM source_work_previews WHERE code='' AND config_hash=? AND expires_at>? ORDER BY created_at DESC LIMIT 50",(self.config_hash(config),time.time())).fetchall()
            for row in cached:
                previous=json.loads(row['payload'])
                if previous.get('query')==query and previous.get('page',1)==page:return {**self.preview(row['id']),'cached':True}
        source_actor=args.get('_actor');selected_source=args.get('_source')
        for i,key in enumerate(config['priority']):
            await ctx.checkpoint();options=config['sources'].get(key)
            if not options:continue
            if mode in {'title','actor_works'} and key!='r18local' and (key in MAKERS or official_host(options['base_url']) or not route.allowed(key,options)):continue
            if not options.get('enabled',True) or (selected_source and selected_source!=key):continue
            if key in {'wikipedia','avgood','r18local'} and mode=='actor':
                from ..language import ActorResolver
                suggestions=ActorResolver(self.db,self.settings.get()).suggest(query,online=False)['items']
                aliases=[n for r in suggestions if r.get('score',0)>=.99 for n in [r.get('name_ja'),r.get('name_zh'),*r.get('aliases',[])] if n]
                options={**options,'_actor_names':aliases}
            try:adapter=self.adapter(key,options,client)
            except SourceError as error:
                errors.append({'source':key,'kind':error.kind,'message':str(error)});continue
            if mode not in getattr(adapter,'capabilities',set()):continue
            if mode=='actor' and 'actor' not in self.query_modes(key,config['sources'][key]):continue
            ctx.progress(i,len(config['priority']),'正在在线搜索 '+options.get('name',key))
            try:
                if mode=='actor':result=await asyncio.to_thread(adapter.actor_search,query,page)
                else:result=await asyncio.to_thread(adapter.search,query,page,ActorCredit(**source_actor) if source_actor else None)
                await ctx.checkpoint()
                if mode=='actor':
                    credits=result.get('actors') or []
                    if not credits:raise SourceError('actor_not_found','该来源未找到对应演员')
                    holder=SourceRecord(code='',actors=credits,source=key,source_url=adapter.base)
                    payload=self.merge('',[holder]);payload.update(id=uuid4().hex,kind='actors',found=True,errors=errors,records=[],sources=[{'id':key,'url':adapter.base,'fetched_at':now()}],query=query,page=page,has_more=bool(result.get('has_more')),total=result.get('total'))
                    payload['actors']=self.decorate_actors(payload['actors'])
                    payload['message']='已找到公开演员资料；作品目录单独查询，不依赖 JavBus。'
                    for warning in result.get('warnings',[]):errors.append({'source':key,'kind':'partial','message':warning})
                    with self.db.connect() as con:con.execute('INSERT INTO source_work_previews VALUES(?,?,?,?,?,?)',(payload['id'],'',self.config_hash(config),dumps(payload),time.time(),time.time()+config['cache_seconds']))
                    self.health(key,'available');self.logger.info('Search success mode=actor source=%s actors=%d',key,len(credits));return payload
                records=result.get('records') or []
                if not records:raise SourceError('not_found','该来源未找到符合关键词的作品')
                items=[]
                for record in records:
                    record.code=query_code(record.code);record.validated(record.code)
                    item=self.store_records([record]);items.append({**{k:item.get(k) for k in ('code','title','cover_url','release_date')},'id':item['id'],'actor_count':len(item['actors']),'source':key})
                self.health(key,'available');self.logger.info('Search success mode=%s source=%s works=%d',mode,key,len(items))
                return {'kind':'works','found':True,'items':items,'errors':errors,'page':page,'has_more':bool(result.get('has_more')),'total':result.get('total'),'query':query}
            except SourceError as e:
                self.health(key,e.kind,str(e),e.status);errors.append({'source':key,'kind':e.kind,'message':str(e),'http_status':e.status});self.logger.warning('Search failure mode=%s source=%s kind=%s status=%s',mode,key,e.kind,e.status)
            except Exception:
                self.logger.error('Search parser exception mode=%s source=%s frames=%s',mode,key,''.join(traceback.format_tb(__import__('sys').exc_info()[2])))
                errors.append({'source':key,'kind':'parse_error','message':'接口返回或字段转换失败，请查看在线日志'})
        return {'kind':'actors' if mode=='actor' else 'works','found':False,'actors':[],'items':[],'errors':errors,'outcome':self.outcome(errors),'message':'在线演员搜索未获得结果，请检查 API 授权或网络' if mode=='actor' else '在线作品名称搜索未获得结果，请检查 API 授权或网络'}

    def actor_works_args(self,preview_id,actor_key,page):
        p=self.preview(preview_id);actor=next((a for a in p['actors'] if a['key']==actor_key),None)
        if not actor:raise StudioError('请选择查询结果中的演员')
        identity=next((i for i in actor['identities'] if i['source'] in {'avgood','dmm','javinfo'}),None)
        if not identity:raise StudioError('此来源不支持按演员查询作品')
        return {'mode':'actor_works','q':actor['name'],'page':page,'_source':identity['source'],'_actor':{'name':actor['name'],'aliases':actor.get('aliases',[]),'source':identity['source'],'external_id':identity['external_id']}}

    @staticmethod
    def merge(code,records):
        if code and any(not same_code(r.code,code) for r in records):raise SourceError('mismatch','不同番号的元数据不能合并')
        merged={'code':code,'field_sources':{},'actors':[],'genres':[],'tags':[],'conflicts':[]}
        actors={}
        for field in FIELDS:
            if field in {'actors','genres','tags'}:continue
            merged[field]=''
            for record in records:
                value=getattr(record,field)
                if valid(field,value):
                    merged[field]=value;merged['field_sources'][field]={'source':record.source,'url':record.source_url,'fetched_at':record.fetched_at};break
            for record in records:
                value=getattr(record,field)
                if valid(field,value) and valid(field,merged[field]) and value!=merged[field]:merged['conflicts'].append({'field':field,'selected':merged[field],'candidate':value,'source':record.source,'url':record.source_url})
        for record in records:
            for field in ('genres','tags'):
                merged[field]=list(dict.fromkeys([*merged[field],*getattr(record,field)]))
                if getattr(record,field) and field not in merged['field_sources']:merged['field_sources'][field]={'source':record.source,'url':record.source_url,'fetched_at':record.fetched_at}
            if record.actors and 'actors' not in merged['field_sources']:merged['field_sources']['actors']={'source':record.source,'url':record.source_url,'fetched_at':record.fetched_at}
            for a in record.actors:
                key=match_key(a.name)
                if key not in actors:
                    alias_keys={match_key(n) for n in [a.name,*a.aliases] if n}
                    candidates=[k for k,v in actors.items() if alias_keys.intersection(match_key(n) for n in [v['name'],*v['aliases']] if n)
                                or any(p['source']==a.source and p['external_id'] and p['external_id']==a.external_id for p in v['identities'])]
                    if len(candidates)==1:key=candidates[0]
                if key in actors and any(p['source']==a.source and p['external_id'] and a.external_id and p['external_id']!=a.external_id for p in actors[key]['identities']):key+=':'+a.source+':'+a.external_id
                value=actors.setdefault(key,{'key':hashlib.sha256(key.encode()).hexdigest()[:24],'name':a.name,'aliases':[],'avatar_url':'','biography':'','identities':[]})
                value['aliases']=list(dict.fromkeys([*value['aliases'],*a.aliases,*([a.name] if value['name']!=a.name else [])]));value['avatar_url']=value['avatar_url'] or a.avatar_url;value['biography']=value['biography'] or a.biography
                if a.avatar_license and a.avatar_url==value['avatar_url']:
                    value.update(avatar_attribution_url=a.avatar_attribution_url,avatar_credit=a.avatar_credit,avatar_license=a.avatar_license)
                identity={'source':a.source,'external_id':a.external_id,'profile_url':a.profile_url}
                if identity not in value['identities']:value['identities'].append(identity)
        merged['sample_images']=next((r.sample_images for r in records if r.sample_images),[])
        merged['actors']=list(actors.values());merged['sources']=[{'id':r.source,'url':r.source_url,'fetched_at':r.fetched_at} for r in records]
        merged['complete']=all(merged.get(k) for k in ('title','cover_url','release_date','actors','genres'))
        merged['quality']=assess(merged)
        return merged

    def local_record(self,code):
        with self.db.connect() as con:
            w=con.execute('SELECT * FROM works WHERE code=? COLLATE NOCASE',(self.storage_code(con,code),)).fetchone()
            if not w:return None
            actors=[ActorCredit(name=r['name_ja'] or r['name_zh'] or r['name'],external_id=str(r['id']),source='local') for r in con.execute('SELECT a.* FROM actors a JOIN actor_works aw ON a.id=aw.actor_id WHERE aw.code=? AND a.deleted_at IS NULL',(w['code'],))]
            genres=[r[0] for r in con.execute('SELECT name FROM work_terms WHERE code=?',(w['code'],))]
            record=SourceRecord(**{k:w[k] for k in ('code','title','cover_url','release_date','publisher','studio','duration','series','director','description')},actors=actors,genres=genres,source='local',source_url=w['detail_url'] or w['metadata_source_url'])
            failed=con.execute("SELECT error FROM work_images WHERE code=? AND requested_url=? AND status='failed'",(w['code'],w['cover_url'])).fetchall()
            if any(re.search(r'404|无效图片|不是有效图片|非图片|invalid image',r[0] or '',re.I) for r in failed):record.cover_url=''
            return record

    def matches(self,con,actor):
        exact=set();keys={match_key(n) for n in [actor['name'],*actor.get('aliases',[])] if n};conflict=False
        for identity in actor.get('identities',[]):
            if identity['source']=='local':
                row=con.execute('SELECT id FROM actors WHERE id=?',(identity['external_id'],)).fetchone()
                if row:exact.add(row[0])
            if identity['external_id']:
                row=con.execute('SELECT actor_id FROM metadata_actor_identities WHERE source=? AND external_id=?',(identity['source'],identity['external_id'])).fetchone()
                if row:exact.add(row[0])
            if identity['profile_url']:
                exact.update(r[0] for r in con.execute('SELECT actor_id FROM actor_sources WHERE source=? AND profile_url=?',(identity['source'],identity['profile_url'])))
        if exact:ids=exact
        else:
            ids=set()
            for row in con.execute('SELECT a.*,al.normalized FROM actors a LEFT JOIN actor_aliases al ON al.actor_id=a.id'):
                if row['normalized'] in keys or any(match_key(row[k] or '') in keys for k in ('name','name_ja','name_zh','custom_name')):ids.add(row['id'])
            for identity in actor.get('identities',[]):
                if identity['external_id']:
                    for target in ids:
                        if con.execute('SELECT 1 FROM metadata_actor_identities WHERE actor_id=? AND source=? AND external_id<>?',(target,identity['source'],identity['external_id'])).fetchone():conflict=True
        items=[dict(r) for r in con.execute('SELECT id,name,name_zh,name_ja,custom_name,deleted_at FROM actors WHERE id IN ('+','.join('?' for _ in ids)+')',list(ids))] if ids else []
        return items,len(ids)!=1 or conflict or any(r['deleted_at'] for r in items),bool(exact)

    def decorate_actors(self,actors):
        with self.db.connect() as con:
            for actor in actors:
                matches,needs,stable=self.matches(con,actor)
                actor.update(candidates=matches,existing=bool(matches),actor_id=matches[0]['id'] if matches and not needs else None,needs_choice=bool(matches and needs),stable_identity=stable)
        return actors

    def preview(self,identity):
        with self.db.connect() as con:row=con.execute('SELECT * FROM source_work_previews WHERE id=?',(identity,)).fetchone()
        if not row:raise StudioError('作品查询预览不存在，请重新搜索',404)
        if row['expires_at']<time.time():raise StudioError('作品预览已过期，请重新搜索',410)
        data=json.loads(row['payload']);data['actors']=self.decorate_actors(data['actors']);return data

    def import_actors(self,identity,selections,confirmed,import_work=False):
        if not confirmed:raise StudioError('请先选择演员并确认添加',428)
        payload=self.preview(identity);selected={s['key']:s for s in selections};actors={a['key']:a for a in payload['actors']}
        if not selected or set(selected)-actors.keys() or len(selected)!=len(selections):raise StudioError('请选择有效且不重复的演员')
        self.backups.snapshot('before-work-actor-import')
        result={'code':payload['code'],'added':0,'existing':0,'linked':0,'already_linked':0,'failed':0,'errors':[],'actors':[]}
        with self.db.maintenance_lock,self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE');resolved=[]
            for key,choice in selected.items():
                a=actors[key];matches,needs,stable=self.matches(con,a);target=choice.get('actor_id');new=bool(choice.get('create_new'))
                if target:
                    if target not in {r['id'] for r in matches} or any(r['id']==target and r['deleted_at'] for r in matches):
                        result['failed']+=1;result['errors'].append(a['name']+'：所选档案不匹配或已删除');continue
                    if stable and len(matches)==1 and target!=matches[0]['id']:raise StudioError('来源身份已属于其他演员',409)
                elif matches and not new:
                    if needs:
                        result['failed']+=1;result['errors'].append(a['name']+'：请明确选择本地档案或独立新建');continue
                    target=matches[0]['id']
                if new and stable:
                    result['failed']+=1;result['errors'].append(a['name']+'：来源身份已绑定本地档案，请复用');continue
                if target:result['existing']+=1
                else:
                    name=actor_name(a['name']);internal=name
                    if con.execute('SELECT 1 FROM actors WHERE name=?',(internal,)).fetchone():internal+=' · '+uuid4().hex[:8]
                    target=con.execute('INSERT INTO actors(id,name,name_zh,created_at) VALUES(?,?,?,?)',(self.db.next_actor_id(con),internal,name,now())).lastrowid
                    result['added']+=1
                con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id,stage_name) VALUES(?,?)',(target,a['name']))
                for alias in [a['name'],*a['aliases']]:con.execute('INSERT OR IGNORE INTO actor_aliases VALUES(?,?,?)',(target,alias,match_key(alias)))
                for source in a['identities']:
                    if source['source']=='local':continue
                    if source['external_id']:
                        owner=con.execute('SELECT actor_id FROM metadata_actor_identities WHERE source=? AND external_id=?',(source['source'],source['external_id'])).fetchone()
                        if owner and owner[0]!=target:raise StudioError('来源身份发生变化，整次添加已回滚，请重新搜索',409)
                        con.execute('INSERT INTO metadata_actor_identities VALUES(?,?,?,?,?) ON CONFLICT(source,external_id) DO UPDATE SET updated_at=excluded.updated_at',(source['source'],source['external_id'],target,source['profile_url'],now()))
                    if source['profile_url']:
                        con.execute('INSERT INTO actor_sources(actor_id,source,profile_url,source_name) VALUES(?,?,?,?) ON CONFLICT DO NOTHING',(target,source['source'],source['profile_url'],a['name']))
                primary=a['identities'][0] if a['identities'] else {}
                con.execute("UPDATE actor_profiles SET source_name=CASE WHEN source_name='' THEN ? ELSE source_name END,source_url=CASE WHEN source_url='' THEN ? ELSE source_url END,biography=CASE WHEN biography='' THEN ? ELSE biography END,avatar_url=CASE WHEN avatar_url='' THEN ? ELSE avatar_url END,synced_at=? WHERE actor_id=?",(primary.get('source',''),primary.get('profile_url',''),a['biography'],a['avatar_url'],now(),target))
                if a['avatar_url']:
                    cached=self.db.data_dir/'previews'/'multisource'/(hashlib.sha256(a['avatar_url'].encode()).hexdigest()+'.img')
                    if cached.is_file():
                        raw=cached.read_bytes();image_key=hashlib.sha256(b'actor:'+raw).hexdigest();destination=self.db.data_dir/'images'/(image_key+'.img')
                        destination.parent.mkdir(exist_ok=True)
                        if not destination.exists():destination.write_bytes(raw)
                        updated=con.execute("UPDATE actor_profiles SET avatar_key=?,avatar_url=? WHERE actor_id=? AND avatar_key=''",(image_key,a['avatar_url'],target))
                        if a.get('avatar_license') and updated.rowcount:
                            status={'state':'complete','message':'头像已缓存','checked_at':now(),'source_url':primary.get('profile_url',''),'source_name':'Wikipedia 公开职业资料','image_url':a['avatar_url'],'attribution_url':a.get('avatar_attribution_url',''),'credit':a.get('avatar_credit',''),'license':a['avatar_license']}
                            con.execute('INSERT INTO studio_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('actor-avatar:'+str(target),dumps(status)))
                resolved.append((target,a['name']))
                if payload.get('code'):con.execute('INSERT INTO studio_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('actor-basis:'+str(target),dumps(payload['code'])))
                result['actors'].append({'id':target,'name':a['name']})
            if import_work and resolved and payload.get('code'):
                self.save_work(con,payload)
                result['code']=payload['code']
                for target,name in resolved:
                    cursor=con.execute('INSERT INTO actor_works VALUES(?,?) ON CONFLICT DO NOTHING',(target,payload['code']))
                    result['linked']+=cursor.rowcount;result['already_linked']+=int(not cursor.rowcount)
            audit(con,'work.actors.import',payload['code'],after={k:v for k,v in result.items() if k!='errors'})
        if import_work and resolved and payload.get('code'):
            self.catalog.refresh_text([payload['code']])
            if payload.get('cover_url'):
                cached=self.db.data_dir/'previews'/'multisource'/(hashlib.sha256(payload['cover_url'].encode()).hexdigest()+'.img')
                if cached.is_file():
                    try:self.cache_cover(payload['code'],cached,payload['cover_url'])
                    except (OSError,ValueError):result['errors'].append('演员及关联已保存，封面缓存未完成，可重新查询')
        return result

    def cache_cover(self,code,cached,url):
        with self.db.connect() as con:work=con.execute('SELECT cover_url,large_cover_url FROM works WHERE code=?',(code,)).fetchone()
        if work['cover_url']!=url:return
        raw=cached.read_bytes()
        with Image.open(io.BytesIO(raw)) as im:mime=Image.MIME.get(im.format,'image/jpeg');im.verify()
        folder=self.db.data_dir/'images';folder.mkdir(exist_ok=True)
        for kind in ('cover','large'):
            if kind=='large' and work['large_cover_url'] and work['large_cover_url']!=url:continue
            key=hashlib.sha256(('original:'+kind+':'+url).encode()).hexdigest()
            path=folder/(key+'.img');temp=path.with_suffix('.'+uuid4().hex+'.part');temp.write_bytes(raw);temp.replace(path)
            self.db.save_image(code,kind,url,url,key,mime)

    @staticmethod
    def storage_code(con,code):
        choices=variants(code)
        rows=con.execute('SELECT code FROM works WHERE code COLLATE NOCASE IN('+','.join('?' for _ in choices)+')',choices).fetchall()
        exact=next((r[0] for r in rows if r[0].upper()==code.upper()),None)
        if exact:return exact
        if len(rows)>1:raise StudioError('多个历史来源编号可能对应同一作品，请先人工核对，未自动合并',409)
        return rows[0][0] if rows else code

    def save_work(self,con,p):
        display_code=query_code(p['code']);p['code']=self.storage_code(con,display_code)
        stamp=now();code=p['code'];url=p['sources'][0]['url']
        con.execute('INSERT INTO works(code,title,detail_url,first_seen_at,last_synced_at) VALUES(?,?,?,?,?) ON CONFLICT(code) DO NOTHING',(code,p['title'] or code,url,stamp,stamp))
        previous=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone();overrides=json.loads(previous['metadata_overrides'] or '{}')
        if p.get('sample_images') and 'sample_images' in previous.keys() and 'sample_images' not in overrides:
            from .sample_images import image_urls
            values=image_urls(p['sample_images'])
            if values:con.execute('UPDATE works SET sample_images=? WHERE code=? AND sample_images=\'[]\'',(dumps(values),code))
        if display_code!=code and not previous['catalog_code']:con.execute('UPDATE works SET catalog_code=? WHERE code=?',(display_code,code))
        bad_covers={r['requested_url'] for r in con.execute("SELECT requested_url,error FROM work_images WHERE code=? AND status='failed'",(code,)) if re.search(r'404|无效图片|不是有效图片|非图片|invalid image',r['error'] or '',re.I)}
        if p.get('summary_original') and 'description' not in overrides and (not previous['summary_original'] or previous['summary_original']==p['summary_original']):
            from ..summaries import FIELDS as SUMMARY_FIELDS
            fields=[k for k in SUMMARY_FIELDS if k!='description' and k not in overrides
                    and (k not in {'summary_ja','summary_zh'} or not previous[k])]
            con.execute('UPDATE works SET '+','.join(k+'=?' for k in fields)+' WHERE code=?',tuple(p.get(k,0 if k=='summary_ja_machine' else '') for k in fields)+(code,))
        for field in ('title','cover_url','large_cover_url','release_date','publisher','studio','duration','series','director','description'):
            if valid(field,p.get(field)) and field not in overrides and (not valid(field,previous[field]) or (field=='title' and previous[field]==code) or field in {'cover_url','large_cover_url'} and previous[field] in bad_covers):
                con.execute('UPDATE works SET '+field+'=? WHERE code=?',(p[field],code))
        names=json.loads(previous['performers_json'] or '[]')
        if 'performers' not in overrides and not names:names=list(dict.fromkeys(a['name'] for a in p['actors']))
        fetched=int(bool(p['title'] and p['actors'] and p['genres']))
        con.execute("UPDATE works SET performers_json=?,cast_count=CASE WHEN cast_count IS NULL THEN ? ELSE cast_count END,is_detail_fetched=MAX(is_detail_fetched,?),metadata_source_url=CASE WHEN metadata_source_url='' THEN ? ELSE metadata_source_url END,metadata_source_name=CASE WHEN metadata_source_name='' THEN ? ELSE metadata_source_name END,metadata_updated_at=?,metadata_status=CASE WHEN metadata_status='missing' THEN 'catalog' ELSE metadata_status END,last_synced_at=? WHERE code=?",(dumps(names),len(p['actors']),fetched,url,' / '.join(s['id'] for s in p['sources']),stamp,stamp,code))
        for r in p['records']:
            if r['source']=='local':continue
            if r.get('original_code'):con.execute('INSERT INTO source_observations VALUES(?,?,?,?,?,?,0) ON CONFLICT(code,field,source,source_url) DO UPDATE SET value_json=excluded.value_json,fetched_at=excluded.fetched_at',(code,'original_code',r['source'],r['source_url'],dumps(r['original_code']),r['fetched_at']))
            con.execute('''INSERT INTO work_sources(code,source,title,cover_url,detail_url,release_date,large_cover_url,duration,series,studio,is_detail_fetched,last_synced_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(code,source) DO UPDATE SET
                title=COALESCE(NULLIF(excluded.title,''),work_sources.title),cover_url=COALESCE(NULLIF(excluded.cover_url,''),work_sources.cover_url),
                detail_url=COALESCE(NULLIF(excluded.detail_url,''),work_sources.detail_url),release_date=COALESCE(NULLIF(excluded.release_date,''),work_sources.release_date),
                large_cover_url=COALESCE(NULLIF(excluded.large_cover_url,''),work_sources.large_cover_url),duration=COALESCE(NULLIF(excluded.duration,''),work_sources.duration),
                series=COALESCE(NULLIF(excluded.series,''),work_sources.series),studio=COALESCE(NULLIF(excluded.studio,''),work_sources.studio),
                is_detail_fetched=MAX(work_sources.is_detail_fetched,excluded.is_detail_fetched),last_synced_at=excluded.last_synced_at''',
                (code,r['source'],r['title'],r['cover_url'],r['source_url'],r['release_date'],r.get('large_cover_url') or r['cover_url'],r['duration'],r['series'],r['studio'],int(bool(r['actors'] and r['genres'])),stamp))
            for field in FIELDS:
                value=r.get(field)
                if value:
                    current=con.execute('SELECT * FROM works WHERE code=?',(code,)).fetchone()
                    selected=int(current[field]==value if field not in {'actors','genres','tags'} else True)
                    con.execute('INSERT INTO source_observations VALUES(?,?,?,?,?,?,?) ON CONFLICT(code,field,source,source_url) DO UPDATE SET value_json=excluded.value_json,fetched_at=excluded.fetched_at,selected=excluded.selected',(code,field,r['source'],r['source_url'],dumps(value),r['fetched_at'],selected))
            for genre in [*r['genres'],*r['tags']]:
                con.execute('INSERT OR IGNORE INTO source_terms VALUES(?,?,?)',(code,r['source'],genre))
                if 'genres' not in overrides:
                    con.execute("INSERT OR IGNORE INTO work_terms(code,kind,name) VALUES(?,'category',?)",(code,genre))
                zh,complete=local_genre(genre);con.execute('INSERT OR IGNORE INTO term_labels VALUES(?,?,?)',(genre,zh,'local' if complete else 'pending'))
                con.execute('INSERT OR IGNORE INTO managed_tags(name) VALUES(?)',(genre,))
        if getattr(self,'bilingual',None):self.bilingual.save_prepared(con,p)

    def prepare_payload(self,payload):
        payload=self.summaries.prepare(payload,translate=False)
        return self.bilingual.prepare(payload) if getattr(self,'bilingual',None) else payload

    def image(self,preview_id,actor_key=''):
        payload=self.preview(preview_id)
        if actor_key:
            a=next((a for a in payload['actors'] if a['key']==actor_key),None);url=a['avatar_url'] if a else ''
        else:url=payload.get('cover_url','')
        if not url:raise StudioError('该来源未提供图片',404)
        path=self.db.data_dir/'previews'/'multisource'/(hashlib.sha256(url.encode()).hexdigest()+'.img')
        if not path.exists():
            raw,_,_=self.http(self.configuration()).get(url,8_000_000)
            try:
                with Image.open(io.BytesIO(raw)) as im:
                    if im.width*im.height>30_000_000:raise StudioError('图片尺寸过大')
                    im.verify()
            except (OSError,SyntaxError):raise StudioError('图片内容无效',502) from None
            path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_suffix('.'+uuid4().hex+'.part');temp.write_bytes(raw);temp.replace(path)
        return path
