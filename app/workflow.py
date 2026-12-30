from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict,replace
from threading import Event,RLock
from uuid import uuid4
from urllib.parse import urlsplit

from .crawler import Crawler
from .language import local_genre
from .models import Profile
from .sources import CrawlError


class ConfirmationRequired(ValueError):
    pass


class CollectionWorkflow:
    """Explicit, expiring confirmation records; previews never write catalogue data."""
    def __init__(self,db,settings,crawler_factory=None):
        self.db,self.settings=db,settings
        self.factory=crawler_factory or Crawler
        self.lock=RLock(); self.grants={}; self.previews={}

    def fingerprint(self):
        return hashlib.sha256(json.dumps(asdict(self.settings.get()),sort_keys=True).encode()).hexdigest()

    def sites(self,sources=None):
        config=self.settings.get()
        fingerprint=hashlib.sha256(json.dumps(asdict(config),sort_keys=True).encode()).hexdigest()
        result=[]
        for source in sources or config.sources:
            recognized=urlsplit(config.base_url(source)).hostname in ({'javbus.com','www.javbus.com'} if source=='javbus' else {'javdb.com','www.javdb.com'})
            result.append({'source':source,'url':config.base_url(source),'recognized':recognized,'fingerprint':fingerprint,
                           'type':'AV 作品资料网站（已知域名记录）' if recognized else '站点类型未核实'})
        return result

    def prune(self):
        now=time.time()
        for records in (self.grants,self.previews):
            for key in list(records):
                if records[key]['expires']<now: del records[key]
            if len(records)>=200: raise ConfirmationRequired('待确认任务过多，请稍后重试')

    def confirm_sites(self,sources,confirmed,fingerprint):
        if not confirmed or not sources or any(s not in {'javbus','javdb'} for s in sources):
            raise ConfirmationRequired('请逐项确认目标网站为 AV 资料网站')
        with self.lock,self.settings.lock:
            if fingerprint!=self.fingerprint(): raise ConfirmationRequired('网站地址或设置已改变，请重新打开网站确认步骤并核对最新地址')
            self.prune(); token=uuid4().hex
            self.grants[token]={'fingerprint':self.fingerprint(),'sources':set(sources),'expires':time.time()+1200,'used':False}
        return {'site_token':token,'sites':self.sites(sources),'state':'site_confirmed'}

    def require_sites(self,token,sources,consume=False):
        if self.settings.get().auto_confirm_rules:return self.fingerprint()
        with self.lock:
            record=self.grants.get(token)
            if not record or record['expires']<time.time() or record['fingerprint']!=self.fingerprint() or not set(sources)<=record['sources'] or (consume and record['used']):
                raise ConfirmationRequired('网站尚未确认、确认已过期或设置已改变，请重新确认')
            if consume: record['used']=True
            return record['fingerprint']

    def preview(self,identity,site_token):
        config=self.settings.get()
        config_fingerprint=hashlib.sha256(json.dumps(asdict(config),sort_keys=True).encode()).hexdigest()
        name=identity.get('name_ja') or identity['name']
        local=self.db.get_actor(identity['actor_id']) if identity.get('actor_id') else None
        if identity.get('actor_id') and (not local or local.get('deleted_at')): raise ValueError('女优不存在')
        lookup_profiles=None
        if identity.get('lookup_id'):
            lookup=self.db.get_lookup(identity['lookup_id'])
            cast=next((item for item in lookup['actors'] if item['key']==identity.get('actor_key')),None) if lookup else None
            if not cast: raise ValueError('作品女优查询结果已失效，请重新查询')
            lookup_profiles=cast['profiles']
            for profile in lookup_profiles:
                if profile['source'] not in {'javbus','javdb'} or urlsplit(profile['url']).netloc!=urlsplit(config.base_url(profile['source'])).netloc:
                    raise ValueError('资料源地址已变更，请重新查询作品号')
            identity={**identity,'name':cast['name_zh'] or cast['name_ja'],'name_zh':cast['name_zh'],'name_ja':cast['name_ja'],'aliases':[cast['name_zh'],cast['name_ja']]}
            config=replace(config,sources=tuple(dict.fromkeys(profile['source'] for profile in lookup_profiles)))
        approved_fingerprint=self.require_sites(site_token,config.sources)
        if approved_fingerprint!=config_fingerprint: raise ConfirmationRequired('设置已改变，请重新确认网站')
        candidates=[]; errors=[]
        config=replace(config,request_timeout=min(config.request_timeout,12),request_retries=0)
        client=self.factory(config,Event())
        try:
            for source in config.sources:
                try:
                    saved=self.db.profiles(local['id'],source) if local else []
                    profiles=[Profile(**row) for row in lookup_profiles if row['source']==source] if lookup_profiles is not None else [Profile(row['source_name'],row['profile_url'],source) for row in saved] if saved else client.resolve(name,source)
                    for profile in profiles[:4]:
                        parts=urlsplit(profile.url)
                        if parts.scheme not in {'http','https'} or parts.netloc!=urlsplit(config.base_url(source)).netloc:
                            raise CrawlError('已绑定主页与当前资料源地址不符，请重新绑定正确主页后再确认')
                        examples=[]; seen=set(); url=client.first_page(source,profile.url)
                        for page in range(1,3):
                            listing=client.listing(source,url,page)
                            pending=[work for work in listing.works if work.code not in seen][:12]
                            seen.update(work.code for work in pending)
                            def fetch(work):
                                try:
                                    route=getattr(self,'routed_detail',None)
                                    return route(work,client.check_cancelled) if route else client.detail(work)
                                except CrawlError: return None
                            with ThreadPoolExecutor(max_workers=4,thread_name_prefix='identity-preview') as pool:
                                details=list(pool.map(fetch,pending))
                            examples += [work for original,work in zip(pending,details) if work and work.code==original.code and work.source==source and work.detail_complete and any(local_genre(tag)[0]=='单体作品' for tag in work.genres)]
                            if len(examples)>=3 or not listing.next_url: break
                            url=listing.next_url
                        if len(examples)>=2:
                            candidates.append({'id':uuid4().hex,'profile':asdict(profile),'examples':[asdict(work) for work in examples[:3]]})
                        else: errors.append(f'{source} / {profile.name}：前两页只找到 {len(examples)} 部可验证的单体作品，需要至少 2 部才能确认身份；请换资料源或绑定正确主页')
                except CrawlError as error: errors.append(f'{source}：{error}')
        finally: client.close()
        with self.lock:
            self.prune(); key=uuid4().hex
            payload={'id':key,'identity':identity,'candidates':candidates,'errors':errors,'expires':time.time()+1200,'used':False,'fingerprint':approved_fingerprint}
            self.previews[key]=payload
        return {**payload,'state':'awaiting_identity_confirmation'}

    def candidate(self,key,candidate_id):
        with self.lock:
            preview=self.previews.get(key)
            if not preview or preview['expires']<time.time() or preview['fingerprint']!=self.fingerprint() or preview['used']:
                raise ConfirmationRequired('示例确认已过期或已使用，请重新搜索')
            candidate=next((item for item in preview['candidates'] if item['id']==candidate_id),None)
            if not candidate: raise ConfirmationRequired('请选择有单体作品示例的女优主页')
            return preview,candidate
