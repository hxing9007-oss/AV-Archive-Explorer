from __future__ import annotations

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor,as_completed
from dataclasses import asdict,replace
from threading import Event
from uuid import uuid4

from .crawler import Crawler
from .language import match_key,seed_for,simplified
from .models import Work
from .sources import CrawlError,normalize_code


class CatalogLookup:
    def __init__(self,db,settings,crawler_factory=Crawler):
        self.db,self.settings,self.crawler_factory=db,settings,crawler_factory

    def search(self,value: str,source: str='javbus',force: bool=False) -> dict:
        code=normalize_code(value)
        sources=('javbus','javdb') if source=='merge' else (source,)
        if any(item not in {'javbus','javdb'} for item in sources): raise ValueError('资料源无效')
        cache_key=hashlib.sha256(json.dumps({item:self.settings.base_url(item) for item in sources},sort_keys=True).encode()).hexdigest()
        if not force:
            cached=self.db.cached_lookup(code,cache_key)
            if cached: return {**cached,'cached':True}
        def lookup_one(item):
            config=replace(self.settings,sources=(item,),request_timeout=min(self.settings.request_timeout,12),request_retries=0)
            client=self.crawler_factory(config,Event())
            try:
                result=client.lookup(code,item)
                if result.work.code!=code or not result.work.detail_complete or not result.actors:
                    raise CrawlError('作品编号或女优资料未通过校验')
                return result
            finally: client.close()
        results=[]; errors=[]
        with ThreadPoolExecutor(max_workers=len(sources),thread_name_prefix='lookup-code') as pool:
            futures={pool.submit(lookup_one,item):item for item in sources}
            for future in as_completed(futures):
                item=futures[future]
                try: results.append(future.result())
                except CrawlError as error: errors.append(f'{item}：{error}')
                except Exception:
                    logging.getLogger(__name__).exception('作品号查询解析失败：%s',item)
                    errors.append(f'{item}：作品资料解析失败，请查看终端日志')
        if not results: raise CrawlError('；'.join(errors) or '未找到对应作品')
        results.sort(key=lambda result:result.work.source!='javbus')
        actors={}
        for result in results:
            for profile in result.actors:
                seed=seed_for(profile.name)
                canonical=seed['name_ja'] if seed else profile.name
                key=match_key(canonical)
                if not key: continue
                matches=[item for item in self.db.actor_suggestions(profile.name) if item['score']>=0.99]
                local=matches[0] if len(matches)==1 else None
                actor=actors.setdefault(key,{'key':hashlib.sha256(key.encode()).hexdigest()[:20],
                    'name_ja':canonical,'name_zh':seed['name_zh'] if seed else local['name_zh'] if local else '',
                    'display_name':local.get('display_name') if local else '',
                    'actor_id':local['actor_id'] if local else None,'profiles':[]})
                if not any(item['url']==profile.url and item['source']==profile.source for item in actor['profiles']):
                    actor['profiles'].append(asdict(profile))
        payload={'id':uuid4().hex,'code':code,'works':[asdict(result.work) for result in results],
                 'actors':list(actors.values()),'errors':errors,'cached':False}
        with self.db.connect() as con:
            row=con.execute('SELECT title_zh,title_ja FROM works WHERE code=?',(code,)).fetchone()
        payload['title_zh']=row['title_zh'] if row else ''
        payload['title_ja']=row['title_ja'] if row else ''
        self.db.save_lookup(payload['id'],code,cache_key,payload)
        return payload

    def import_actors(self,lookup_id: str,keys: list[str]) -> dict:
        from urllib.parse import urlsplit
        payload=self.db.get_lookup(lookup_id)
        if not payload: raise ValueError('查询结果不存在，请重新查询作品号')
        selected=[item for item in payload['actors'] if item['key'] in set(keys)]
        if not selected or len(selected)!=len(set(keys)): raise ValueError('请选择查询结果中的女优')
        actors=[]; new_works=0
        for item in selected:
            for profile in item['profiles']:
                if urlsplit(profile['url']).netloc!=urlsplit(self.settings.base_url(profile['source'])).netloc:
                    raise ValueError('资料源地址已变更，请重新查询作品号')
        for item in selected:
            actor=self.db.ensure_actor(item['name_zh'] or item['name_ja'],item['name_zh'],item['name_ja'],[item['name_zh'],item['name_ja']])
            for profile in item['profiles']:
                self.db.bind_profile(actor['id'],profile['source'],profile['url'],profile['name'])
            for work in payload['works']:
                new_works+=int(self.db.upsert(actor['id'],Work(**work),None))
            actors.append(actor)
        return {'actors':list({actor['id']:actor for actor in actors}.values()),'new_works':new_works,'code':payload['code']}
