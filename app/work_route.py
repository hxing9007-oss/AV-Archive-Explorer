"""Shared, evidence-based routing for exact work-code metadata lookup."""
from pathlib import Path
import time
from urllib.parse import urlsplit

from .cinema_mappings import read_prefix, source_stamp
from .metasources.base import SourceError
from .metasources.catalog import supported
from .metasources.groups import route_group, scoped
from .metasources.http import SourceHTTP
from .quality_routing import MAKERS, identify, official_host, official_provider, prefix_index, verified
from .request_manager import get_manager, health_entry, health_key, service_key
from .studio_common import StudioError


class WorkRoute:
    def __init__(self,multi,code,group=None):
        self.multi=multi
        self.code=code
        self.global_config=multi.configuration()
        group=group or route_group(code)
        self.config=multi.with_private(scoped(self.global_config,group))
        self.local=self.config['sources'].get('r18local')

    def adapter(self,key,options):
        host=urlsplit(options['base_url']).hostname
        client=SourceHTTP(self.multi.fetcher,proxy=self.multi.settings.get().proxy,
                          hosts=tuple(filter(None,(host,'pics.dmm.co.jp','pics.dmm.com'))),
                          timeout=self.config['timeout'],interval=self.config['interval'])
        if options.get('_reviewed_official'):
            from .metasources.moodyz import ReviewedManufacturer
            return ReviewedManufacturer(key,options,client)
        return self.multi.adapter(key,options,client)

    def r18(self,*,strict=False):
        if not self.local:return []
        from .metasources.r18local import image_url,picture_rows
        from .sample_identity import corroborate_local,local_work_evidence,display_matches
        adapter=self.adapter('r18local',self.local)
        with adapter.read() as con:
            rows=picture_rows(con,self.code)
            if not rows:
                evidence=local_work_evidence(self.multi.db,self.code)
                mapped=corroborate_local(self.local,self.code,evidence) if evidence else []
                if mapped:
                    rows=con.execute('SELECT rowid AS record_rowid,* FROM derived_video WHERE rowid=? AND content_id=?',
                                     (mapped[0]['record_id'],mapped[0]['record_cid'])).fetchall()
            matches=[]
            columns={x[1] for x in con.execute('PRAGMA table_info(derived_video)')}
            for row in rows:
                if row['dvd_id'] and not display_matches(self.code,row['dvd_id']):continue
                record=adapter.record(con,row,self.code)
                if 'jacket_thumb_url' in columns:record.cover_url=image_url(row['jacket_thumb_url']) or record.cover_url
                maker=con.execute('SELECT name_ja,name_en FROM derived_maker WHERE id=?',(row['maker_id'],)).fetchone()
                record.sample_identity={'record_code':row['dvd_id'] or self.code,'record_cid':row['content_id'],
                                        'source':'r18local','record_id':row['record_rowid'],'sample_urls':record.sample_images,
                                        'maker_id':row['maker_id'],'maker_en':maker[1] if maker else ''}
                matches.append(record)
        return self.select_local(matches) if strict else matches

    def select_local(self,matches):
        from .sample_identity import local_work_evidence
        from .language import match_key
        if len({match_key(record.title) for record in matches})<=1:return matches
        evidence=(local_work_evidence(self.multi.db,self.code) or {}).get('corroboration',{})
        titles={match_key(title) for title in [evidence.get('title_ja'),*evidence.get('title_variants',[])] if title}
        cast=set(evidence.get('actors',[]))
        matches=[r for r in matches if match_key(r.title) in titles and any(a.name in cast for a in r.actors)]
        if not matches or len({match_key(r.title) for r in matches})!=1:
            raise SourceError('uncertain_mapping','R18 同号版本的作品资料存在冲突，需进一步核对')
        return matches

    def manufacturer(self,records,year=''):
        return identify(self.code,records,self.multi.db.data_dir,self.local or {},year)

    def network(self,records,fields,year='',*,providers=None):
        """Return an unordered group as a ranked, bounded route for the missing fields."""
        if not self.global_config.get('groups',{}).get(self.config['active_group'],{}).get('enabled',True):
            return
        maker,basis=self.manufacturer(records,year)
        official=official_provider(maker,self.config,self.global_config,self.multi)
        if official and not official['paused'] and set(fields)&{'title','description'}:
            yield {'id':maker,'name':official['name'],'stage':2,
                   'options':{**official['options'],'_reviewed_official':True},
                   'fields':{'title','description'},'basis':basis}
        protection=get_manager()
        policy=protection.config()
        health={row['site']:row for row in protection.status()['sites']}
        metrics=self.multi.metrics.all()
        ranked=[]
        for key,opts in (providers or self.config['sources']).items():
            if key=='r18local' or key in MAKERS or official_host(opts.get('base_url','')):continue
            if not opts.get('enabled',True) or 'code' not in self.multi.declared_query_modes(key,opts):continue
            if not self.allowed(key,opts,protection,policy,health):continue
            declared=set(supported(key))
            from .quality_capabilities import KNOWN
            if 'samples' in KNOWN.get(key,set()):declared.add('sample_images')
            if key in KNOWN and not any(field.startswith('summary_') for field in KNOWN[key]):declared.discard('description')
            if key.startswith('custom:') and opts.get('field_map'):
                declared=set(opts['field_map'])|{'title'}
            if 'genres' in declared:declared.add('tags')
            if 'cover_url' in declared:declared.add('large_cover_url')
            matched=len(set(fields)&declared)
            if not matched:continue
            stats=metrics.get(key,{})
            reliability=(stats.get('matched',0)+1)/(stats.get('queries',0)+2)
            entry={'id':key,'name':opts.get('name',key),'stage':3,'options':opts,'fields':declared}
            ranked.append(((-matched,-reliability,urlsplit(opts['base_url']).hostname or '',key),entry))
        for _,entry in sorted(ranked,key=lambda value:value[0]):yield entry

    def allowed(self,key,options,manager=None,policy=None,health=None):
        if key=='javbus':return False
        url=options.get('base_url','')
        manager=manager or get_manager()
        policy=policy or manager.config()
        if health is None:health={row['site']:row for row in manager.status()['sites']}
        _,entry=health_entry(url,health,policy['aliases'],manager.clock())
        if any(policy['sites'].get(site,{}).get('enabled') is False
               for site in (health_key(url),service_key(url,policy['aliases']))):return False
        if entry.get('manual_required') or entry.get('cooldown_until',0)>manager.clock():return False
        return verified(self.multi,{'id':key,'options':options})

    def lookup(self,provider,local_records=()):
        from .network import STANDARD_HTTP
        from .metasources.quality import clean_record
        token=STANDARD_HTTP.set(True)
        try:
            options=provider['options']
            if provider['id']=='r18dev':
                options={**options,'_sample_identity_records':[record.sample_identity for record in local_records if record.sample_identity]}
            elif provider['id']=='avgood' and provider['fields']=={'sample_images'}:
                with self.multi.db.connect() as con:
                    row=con.execute("SELECT detail_url FROM work_sources WHERE code=? AND source='avgood'",(self.code,)).fetchone()
                if row:options={**options,'_sample_source_url':row[0]}
            adapter=self.adapter(provider['id'],options)
            result=adapter.lookup_samples(self.code) if (provider['id']=='r18dev' or
                   provider['fields']=={'sample_images'} and hasattr(adapter,'lookup_samples')) else adapter.lookup(self.code)
            return clean_record(result.validated(self.code))
        finally:STANDARD_HTTP.reset(token)

    async def records_for(self,ctx,fields,*,seconds=45,limit=4,report=None):
        """Yield verified records so callers can stop when their fields are usable."""
        from .task_errors import safe
        from .task_hub import TaskCancelled
        deadline=time.monotonic()+seconds
        evidence=[];activity={}
        def event(source,stage,state,**values):
            entry={'source':source,'stage':stage,'state':state,**values}
            activity[source]=entry
            ctx.progress(message=f'阶段 {stage} · {entry.get("name",source)}',
                         source_activity={'code':self.code,'sources':list(activity.values())})
            if report is not None:report.append(entry)
        event('r18local',1,'searching')
        try:
            evidence=await self.multi.invoke(ctx,self.r18,deadline)
            records=self.select_local(evidence)
            event('r18local',1,'completed' if records else 'not_found' if self.local else 'skipped',
                  **({'code':self.code,'fields':sorted({field for r in records for field in fields if getattr(r,field,None)})} if records else {}))
            for record in records:yield record
        except TaskCancelled:raise
        except (SourceError,StudioError,OSError) as error:
            event('r18local',1,getattr(error,'kind','source_unavailable'),error=safe(error))
        providers=list(self.network(evidence,fields))
        if not any(p['stage']==2 for p in providers):
            _,basis=self.manufacturer(evidence)
            event('manufacturer',2,'skipped',error=basis+'；没有可用的已验证官网或适用字段')
        for provider in providers[:limit]:
            await ctx.checkpoint()
            if time.monotonic()>=deadline:break
            key=provider['id'];stage=provider['stage'];name=provider['name']
            event(key,stage,'searching',name=name)
            started=time.monotonic()
            try:
                record=await self.multi.invoke(ctx,lambda:self.lookup(provider,evidence),deadline)
            except TaskCancelled:raise
            except Exception as error:
                kind=getattr(error,'kind','parse_error');status=getattr(error,'status',None)
                event(key,stage,kind,name=name,error=safe(error),http_status=status)
                self.multi.metrics.add(key,kind,time.monotonic()-started)
                continue
            found=sorted(field for field in fields if getattr(record,field,None))
            event(key,stage,'completed' if found else 'not_provided',name=name,code=record.original_code or record.code,
                  fields=found,missing=sorted(set(fields)-set(found)))
            self.multi.metrics.add(key,'matched',time.monotonic()-started,found)
            if found:yield record


def current_index(data_dir,options):
    path=Path(data_dir)/'cinema_r18_analysis.json'
    if not options:return 'unconfigured',{}
    try:
        stat=path.stat()
        stamp,index=prefix_index(path,stat.st_mtime_ns,stat.st_size)
        return ('current',index) if stamp==source_stamp(Path(options['database_path'])) else ('stale',{})
    except (OSError,StudioError):return 'unavailable',{}


def compatible_work(data,source):
    from .models import Work,category_flags
    genre=list(dict.fromkeys([*data.get('genres',[]),*data.get('tags',[])]))
    names=[actor['name'] for actor in data.get('actors',[])]
    solo,compilation=category_flags(genre)
    values={field:data.get(field,'') for field in ('release_date','large_cover_url','duration','series','studio','description','director','publisher')}
    return Work(data['code'],data['title'],data.get('cover_url',''),
                next((r['url'] for r in data.get('sources',[]) if r.get('url')),''),source,
                genres=genre,performers=names,detail_complete=bool(data['title'] and genre),
                cast_count=len(names) if names else None,has_solo_tag=solo,has_compilation_tag=compilation,**values)
