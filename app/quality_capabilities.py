"""Parser capabilities are distinct from observed availability for a given work."""
from .request_manager import get_manager,health_entry
from .metasources.groups import route_group,scoped

BASIC={'title_ja','actors','release_date','duration','studio','publisher','series','director','genres','cover'}
KNOWN={
 'r18local':BASIC|{'title_en','samples','summary_original','summary_en'},
 'r18dev':BASIC|{'title_en','samples','summary_original','summary_en'},
 'libredmm':BASIC|{'samples','summary_original','summary_ja'},
 'moodyz':{'title_ja','summary_original','summary_ja'},'seesaa':{'title_ja','summary_original','summary_ja'},
 'jav321':BASIC|{'samples'},'avgood':BASIC|{'samples'},
 'mgstage':BASIC|{'samples','summary_original','summary_ja'},
 'fc2':{'title_ja','actors','release_date','publisher','cover','genres','summary_original','summary_ja'},
 'onepondo':{'title_ja','actors','release_date','duration','studio','genres','cover','summary_original','summary_ja'},
 'caribbean':{'title_ja','actors','release_date','duration','studio','genres','cover','summary_original','summary_ja'},
 'heyzo':{'title_ja','actors','release_date','studio','publisher','genres','cover','summary_original','summary_ja'},
 'javbus':BASIC|{'samples'},'javdb':BASIC|{'samples'},'avsox':BASIC,
 'javlibrary':BASIC-{'series'},'wikipedia':set(),
 'dmm':BASIC|{'samples'},'javinfo':BASIC|{'summary_original'},'avwiki':{'title_ja','actors'},
 'aventertainment':BASIC|{'samples','summary_original'},'tokyohot':BASIC|{'summary_original'},
 'dlgetchu':{'title_ja','cover','release_date','studio','genres','summary_original'},
 'jav123':BASIC|{'summary_original'},'javstash':BASIC|{'summary_original'}}

def sources(multi,code):
    config=multi.with_private(scoped(multi.configuration(),route_group(code)))
    protection=get_manager();states={r['site']:r for r in protection.status()['sites']};metrics=multi.metrics.all();policy=protection.config();result=[]
    for index,key in enumerate(config['priority']):
        options=config['sources'].get(key,{})
        if not options.get('enabled',False):continue
        fields=set(KNOWN.get(key,set()));certainty='parser_supported' if key in KNOWN else 'unknown'
        if key.startswith('custom:'):
            mapping=options.get('field_map') or {}
            aliases={'title':'title_ja','cover_url':'cover','description':'summary_original','performers':'actors'}
            fields={aliases.get(f,f) for f in mapping};certainty='configured_mapping' if fields else 'unknown'
        if code.upper().startswith('FC2') and key not in {'fc2'} and not key.startswith('custom:'):continue
        if key=='moodyz' and not __import__('re').match(r'^(MIDV|MIDE|MIDD|MID|MIFD|MIGD|MIZD|MDVR|MIDA)-',code):continue
        _,state=health_entry(options.get('base_url',''),states,policy['aliases'],protection.clock()) if not options.get('private') and key!='r18local' else ('',{})
        paused=bool(state.get('manual_required') or state.get('cooldown_until',0)>__import__('time').time())
        stat=metrics.get(key,{});queries=stat.get('queries',0)
        result.append({'id':key,'name':options.get('name',key),'fields':sorted(fields),'capability_status':certainty,
            'enabled':True,'private':bool(options.get('private')),'options':options,'order':index,'paused':paused,'health':state,
            'success_rate':stat.get('matched',0)/queries if queries else None,'average_seconds':stat.get('seconds',0)/queries if queries else None,
            'last_error':state.get('last_error',''),'observed_fields':stat.get('fields',{})})
    return config,result
