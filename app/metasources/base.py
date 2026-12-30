from __future__ import annotations
from dataclasses import dataclass,field,asdict
from datetime import date
import re
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
from ..database import now
from ..metadata import parse_metadata,public_url,MetadataError,record_from_object,image_value
import json
from ..sources import normalize_code,extract_code
from ..video import code_key
from .identity import same_code


class SourceError(Exception):
    def __init__(self,kind,message,status=None):
        super().__init__(message);self.kind=kind;self.status=status


@dataclass
class ActorCredit:
    name:str
    aliases:list[str]=field(default_factory=list)
    avatar_url:str=''
    profile_url:str=''
    external_id:str=''
    source:str=''
    biography:str=''
    avatar_attribution_url:str=''
    avatar_credit:str=''
    avatar_license:str=''


@dataclass
class SourceRecord:
    code:str
    title:str=''
    cover_url:str=''
    release_date:str=''
    publisher:str=''
    studio:str=''
    duration:str=''
    series:str=''
    director:str=''
    description:str=''
    actors:list[ActorCredit]=field(default_factory=list)
    genres:list[str]=field(default_factory=list)
    tags:list[str]=field(default_factory=list)
    source:str=''
    source_url:str=''
    fetched_at:str=field(default_factory=now)
    large_cover_url:str=''
    original_code:str=''
    sample_images:list[str]=field(default_factory=list)
    sample_identity:dict=field(default_factory=dict)
    description_ja:str=''
    description_zh:str=''
    description_evidence:dict=field(default_factory=dict)
    title_en:str=''
    description_en:str=''

    def validated(self,wanted):
        from .sample_images import image_urls
        self.sample_images=image_urls(self.sample_images,self.source_url)
        if not same_code(self.code,wanted):raise SourceError('mismatch','来源返回的作品编号不匹配')
        if normalize_code(self.code)!=self.code and not self.original_code:self.original_code=self.code
        self.code=normalize_code(wanted)
        if self.release_date:
            try:self.release_date=date.fromisoformat(self.release_date.replace('/','-')[:10]).isoformat()
            except ValueError:self.release_date=''
        for key in ('source_url','cover_url','large_cover_url'):
            if getattr(self,key):
                if key=='source_url' and self.source=='r18local' and re.fullmatch(r'private-r18://work/[A-Za-z0-9._%+-]+',getattr(self,key)):continue
                try:setattr(self,key,public_url(getattr(self,key)))
                except MetadataError:
                    if key=='source_url':raise SourceError('parse_error','来源详情地址无效') from None
                    self.cover_url=''
        if not self.source_url or not (self.title or self.actors):raise SourceError('parse_error','来源没有可验证的作品资料')
        cleaned=[]
        for actor in self.actors:
            actor.name=actor.name.strip()[:100]
            if not actor.name:continue
            actor.source=actor.source or self.source
            actor.aliases=list(dict.fromkeys(n.strip()[:100] for n in actor.aliases if isinstance(n,str) and n.strip()))[:100]
            for key in ('avatar_url','profile_url'):
                try:setattr(actor,key,public_url(getattr(actor,key)) if getattr(actor,key) else '')
                except MetadataError:setattr(actor,key,'')
            cleaned.append(actor)
        self.actors=cleaned
        self.genres=list(dict.fromkeys(str(n).strip()[:150] for n in self.genres if str(n).strip()))[:100]
        self.tags=list(dict.fromkeys(str(n).strip()[:150] for n in self.tags if str(n).strip()))[:100]
        return self

    def complete(self):
        return all([self.title,self.cover_url,self.release_date,self.actors,self.genres])

    def public(self):return asdict(self)


def document(raw):
    soup=BeautifulSoup(raw,'html.parser')
    title=soup.title.get_text(' ',strip=True).casefold() if soup.title else ''
    if any(v in title for v in ('just a moment','attention required','access denied','captcha','verify you are human')) or soup.select_one('#challenge-form,.cf-challenge,#challenge-stage'):
        raise SourceError('restricted','来源要求验证码或 Cloudflare 验证',403)
    if any(v in title for v in ('404 not found','page not found','页面不存在','頁面不存在','お探しのページ')):
        raise SourceError('not_found','来源返回不存在的页面')
    if any(v in title for v in ('internal server error','service unavailable','bad gateway')):
        raise SourceError('server_error','来源返回错误页面',500)
    if any(v in title for v in ('年齢確認','年齢認証','age verification','age confirmation','not available in your region','access unavailable')) or soup.select_one('form[action*="age_check"],form[action*="login"]') or 'are you 18+' in soup.get_text(' ',strip=True)[:1000].lower():
        raise SourceError('restricted','来源要求年龄确认、登录或存在区域限制',403)
    return soup


def structured(raw,url,source,wanted):
    soup=document(raw);verified=False
    def verify(value):
        nonlocal verified
        if isinstance(value,list):
            for child in value:verify(child)
        elif isinstance(value,dict):
            types=value.get('@type',[]);types=types if isinstance(types,list) else [types]
            if any(str(t).lower() in {'movie','videoobject','product','creativework','tvepisode'} for t in types):
                r=record_from_object(value,url,source)
                if r.code and code_key(r.code)==code_key(wanted):verified=True
            for k in ('@graph','mainEntity'):
                if k in value:verify(value[k])
    for node in soup.select('script[type="application/ld+json"]'):
        try:verify(json.loads(node.string or node.get_text()))
        except (ValueError,TypeError):continue
    if not verified:
        kind=soup.select_one('meta[property="og:type"]');title=soup.select_one('meta[property="og:title"]')
        verified=bool(kind and kind.get('content','').lower() in {'video','video.movie','product'} and title and code_key(extract_code(title.get('content','')))==code_key(wanted))
    if not verified:raise SourceError('parse_error','缺少可核对的作品类型与明确番号，不把搜索页或错误页当作作品')
    rows=parse_metadata(raw,url,source)
    matches=[r for r in rows if r.get('code') and code_key(r['code'])==code_key(wanted)]
    if not matches:raise SourceError('parse_error','公开页面未提供编号完全匹配的结构化元数据')
    if len(matches)>1:raise SourceError('ambiguous','来源中有多个同号作品，需要人工核对')
    item=matches[0]
    fields={k:item.get(k,'') for k in ('code','title','cover_url','release_date','publisher','studio','duration','series','director','description')}
    actors=[ActorCredit(name=n,source=source) for n in item.get('performers',[])]
    def walk(value):
        if isinstance(value,list):
            for child in value:walk(child)
        elif isinstance(value,dict):
            candidate=record_from_object(value,url,source)
            if candidate.code and code_key(candidate.code)==code_key(wanted):
                credits=value.get('actor') or value.get('performer') or value.get('performers') or []
                if not isinstance(credits,list):credits=[credits]
                for person in credits:
                    if not isinstance(person,dict):continue
                    actor=next((a for a in actors if a.name==str(person.get('name','')).strip()),None)
                    if actor is None:continue
                    aliases=person.get('alternateName') or []
                    actor.aliases=aliases if isinstance(aliases,list) else [str(aliases)]
                    actor.avatar_url=image_value(person.get('image'),url)
                    actor.biography=BeautifulSoup(str(person.get('description') or ''),'html.parser').get_text(' ',strip=True)[:12000]
                    profile=person.get('url')
                    if isinstance(profile,str):actor.profile_url=urljoin(url,profile)
                    identifier=person.get('identifier') or person.get('@id') or actor.profile_url
                    if isinstance(identifier,dict):identifier=identifier.get('value','')
                    actor.external_id=str(identifier or '')[:500]
            for key in ('@graph','mainEntity'):
                if key in value:walk(value[key])
    for script in document(raw).select('script[type="application/ld+json"]'):
        try:walk(json.loads(script.string or script.get_text()))
        except (ValueError,TypeError):continue
    return SourceRecord(**fields,actors=actors,genres=item.get('genres',[]),source=source,source_url=url)


class Adapter:
    key='';name=''
    def __init__(self,options,client):self.options=options;self.client=client;self.base=options['base_url'].rstrip('/')
    def get(self,url):return self.client.get(url)
    def lookup(self,code):raise SourceError('unsupported','该来源没有已核实的公开查询入口')
    def check_url(self):return self.base+'/'


def linked_results(soup,url,wanted,path_pattern):
    result=[]
    for a in soup.select('a[href]'):
        href=urljoin(url,a['href'])
        if urlsplit(href).netloc!=urlsplit(url).netloc or not re.search(path_pattern,urlsplit(href).path):continue
        if code_key(wanted) not in code_key(a.get_text(' ',strip=True)):continue
        if href not in result:result.append(href)
    return result
