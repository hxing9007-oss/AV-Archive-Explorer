"""Read-only public-source mapping and route inspection."""
from .cinema_mappings import read_prefix
from .manufacturer_regions import maker_display
from .metasources.identity import query_code
from .metasources.quality import FIELDS
from .quality_routing import MAKERS, manufacturer, official_provider, prefix_choice
from .studio_common import StudioError
from .work_route import WorkRoute, current_index


def normalized(value):
    try:return query_code(value)
    except ValueError as error:raise StudioError(str(error),422) from None


def mapping(admin,q='',maker='',confidence='',minimum=0,conflicts=False,sort='works',page=1):
    multi=admin.multi
    route=WorkRoute(multi,'DEMO-001')
    status,index=current_index(multi.db.data_dir,route.local)
    websites={site['id']:site for site in admin.inventory()['items'] if site.get('official')}
    term=q.strip().casefold()
    try:prefix=read_prefix(query_code(q))
    except ValueError:prefix=''
    rows=[]
    for key,items in index.items():
        total=sum(count for _,count in items)
        if total<minimum or conflicts and len(items)<2:continue
        ordered=sorted(items,key=lambda pair:(-pair[1],str(pair[0]['id'])))
        distribution=[]
        for row,count in ordered:
            identity=manufacturer(row['name'],row['name_en'])
            distribution.append({'id':str(row['id']),'maker':identity,'name':maker_display(row),
                                 'count':count,'share':round(count/total,4),'decades':row.get('prefix_decades',{}).get(key,{})})
        if maker and not any(x['maker']==maker or x['id']==maker for x in distribution):continue
        if term and prefix!=key and term not in key.casefold() and not any(term in x['name'].casefold() for x in distribution):continue
        # This uses the same thresholds and corroboration as a lookup without an exact match.
        identity,basis=prefix_choice(key,items)
        level='high' if identity else 'uncertain'
        if confidence and level!=confidence:continue
        winner=distribution[0]
        site=websites.get(identity or winner['maker'],{})
        rows.append({'prefix':key,'name':winner['name'] if identity else '待识别','works':total,
                     'purity':winner['share'],'confidence':level,'basis':basis,'conflict':len(items)>1,
                     'site':site.get('base_url',''),'site_status':site.get('availability','pending'),
                     'candidates':distribution})
    ordering={'works':lambda row:(-row['works'],row['prefix']),
              'confidence':lambda row:(row['confidence']!='high',-row['purity'],row['prefix']),
              'prefix':lambda row:row['prefix']}
    rows.sort(key=ordering[sort]);return {'state':status,'total':len(rows),'page':page,'items':rows[(page-1)*24:page*24]}


def inspect(admin,q):
    code=normalized(q)
    route=WorkRoute(admin.multi,code)
    error=''
    try:records=route.r18()
    except (StudioError,OSError) as failure:records=[];error=str(failure)
    maker,basis=route.manufacturer(records)
    options=official_provider(maker,route.config,route.global_config,admin.multi)
    site=next((s for s in admin.inventory()['items'] if s['id']==maker),{})
    local_fields=[]
    if records:
        from .metasources.quality import valid
        try:
            chosen=route.select_local(records)
            payload=admin.multi.merge(code,chosen)
            local_fields=[field for field in FIELDS if valid(field,payload.get(field))]
        except Exception as failure:error=str(failure)
    missing=set(FIELDS)-set(local_fields)
    sources=list(route.network(records,missing))
    conflict=len({(r.studio,r.publisher) for r in records})>1
    exact_names={maker_display({'id':r.sample_identity['maker_id'],'name':r.studio,'name_en':r.sample_identity.get('maker_en') or ''})
                 for r in records if r.sample_identity.get('maker_id') is not None}
    return {'code':code,'exact':bool(records),'r18_error':error,'local_fields':local_fields,
            'records':[{'code':r.sample_identity.get('record_code'),'cid':r.sample_identity.get('record_cid')} for r in records[:12]],
            'manufacturer':MAKERS[maker][0] if maker else next(iter(exact_names)) if len(exact_names)==1 else '待识别',
            'confidence':'high' if maker or len(exact_names)==1 else 'uncertain',
            'conflict':conflict,'basis':basis,'website':site.get('base_url',''),'site_status':site.get('availability','pending'),
            'official_reason':('无缺失字段' if not missing else
                               '当前番号归属未确认' if not maker else
                               '对应官网暂停、未验证或未配置' if not options or options['paused'] else
                               '' if any(source['stage']==2 for source in sources) else '官网已验证字段均已齐备'),
            'unified_sources':[{'id':p['id'],'name':p['name']} for p in sources if p['stage']==3],
            'local_only':True}
