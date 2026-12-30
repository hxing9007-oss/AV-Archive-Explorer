"""三组独立配置与确定性番号路由，不通过随机来源猜测作品身份。"""
import re
from ..studio_common import StudioError

GROUPS={'commercial':'有码商业作品','amateur':'素人编号作品','uncensored':'无码与 FC2 作品'}
PRIORITIES={'commercial':['r18dev','jav321','jav123','avgood','wikipedia','dmm','javinfo'],
            'amateur':['mgstage','avwiki','jav123','avgood','wikipedia'],
            'uncensored':['fc2','onepondo','caribbean','heyzo','avsox','jav123','avgood','wikipedia']}

def route_group(code):
    value=code.upper().replace('_','-').strip()
    if value.startswith(('FC2','HEYZO-')) or re.fullmatch(r'\d{6}-\d{2,4}|\d{4}',value):return 'uncensored'
    if re.match(r'^(?:SIRO|\d+(?:MIUM|LUXU|GANA|MAAN|ARA|SCUTE|S-CUTE|NTK|NAMA|KITAI|HMDN|DCV|KIRAY|DIEGO|KAKU|UTSU|KNB|STH))-',value):return 'amateur'
    return 'commercial'

def ensure_groups(config,defaults):
    known=config['sources'];deleted=set(config.get('deleted_sources',[]));old=config.get('priority',[])
    for key,opts in defaults.get('sources',{}).items():
        if key not in deleted:known.setdefault(key,opts)
    groups=config.setdefault('groups',{})
    for group,name in GROUPS.items():
        if group not in groups:
            priority=[k for k in PRIORITIES[group] if k in known and k not in deleted]
            if group=='commercial':priority+= [k for k in old if k in known and k not in priority and k not in {'fc2','mgstage','avwiki','onepondo','caribbean','heyzo','avsox'}]
            groups[group]={'name':name,'enabled':True,'priority':priority,'source_options':{}}
    config['version']=6
    return config

def scoped(config,group):
    if group not in GROUPS:raise StudioError('未知数据源分组')
    data=config.get('groups',{}).get(group,{})
    sources={k:{**config['sources'][k],**data.get('source_options',{}).get(k,{}),'_group':group} for k in data.get('priority',[]) if k in config['sources']}
    return {**config,'sources':sources,'priority':list(sources) if data.get('enabled',True) else [],'active_group':group}
