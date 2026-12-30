from .html import PublicHTMLAdapter
from .base import SourceRecord,ActorCredit,SourceError,document
from ..metadata import parse_metadata
from ..video import code_key
from ..actor_center import parse_people,get_path,json_items
from urllib.parse import quote,urljoin
import json


class ConfiguredSource(PublicHTMLAdapter):
    def __init__(self,options,client):
        super().__init__(options,client);self.key=options['key'];self.name=options['name']
        self.capabilities=set()
        if options.get('lookup_template') or options.get('search_template'):self.capabilities.add('code')
        if options.get('actor_search_template'):self.capabilities.add('actor')
        if options.get('catalog_template'):self.capabilities.add('actor_catalog')
    def url(self,template,**values):
        for key,value in values.items():template=template.replace('{'+key+'}',quote(str(value),safe=''))
        return template
    def record(self,r,url):
        return SourceRecord(**{k:r.get(k,'') for k in ('code','title','cover_url','release_date','publisher','studio','duration','series','director','description')},
            actors=[ActorCredit(name=n,source=self.key) for n in r.get('performers',[])],genres=r.get('genres',[]),source=self.key,source_url=r.get('source_url') or url)
    def lookup(self,code):
        if 'code' not in self.capabilities:raise SourceError('unsupported','此来源尚未配置番号查询模板')
        template=self.options.get('lookup_template') or self.options.get('search_template')
        if self.options.get('kind','html')=='html':return super().lookup(code).validated(code)
        raw,_,url=self.get(self.url(template,code=code,query=code,page=1))
        return self.parse(raw,url,code).validated(code)
    def search_url(self,code):
        template=self.options.get('lookup_template') or self.options.get('search_template')
        return self.url(template,code=code,query=code,page=1) if template else super().search_url(code)
    def parse(self,raw,url,code):
        if self.options.get('kind','html')=='html':document(raw)
        records=parse_metadata(raw,url,self.name,self.options.get('kind','html'),self.options.get('field_map'),self.options.get('items_path',''))
        matches=[r for r in records if code_key(r.get('code',''))==code_key(code)]
        if len(matches)!=1:raise SourceError('parse_error','自定义来源没有唯一的精确番号记录')
        return self.record(matches[0],url)
    def actor_search(self,query):
        template=self.options.get('actor_search_template')
        if not template:raise SourceError('unsupported','此来源没有配置演员查询模板')
        raw,_,url=self.get(self.url(template,query=query,page=1))
        if self.options.get('kind','html')=='html':document(raw)
        rows=parse_people(raw,url,self.name,self.options.get('kind','html'),self.options.get('profile_map'),self.options.get('actor_items_path',''))
        return {'actors':[ActorCredit(name=r['name'],aliases=r.get('aliases',[]),avatar_url=r.get('avatar_url',''),external_id=r.get('external_id',''),profile_url=r.get('source_url',''),source=self.key) for r in rows]}
    def actor_catalog(self,identity,names,page=1):
        template=self.options.get('catalog_template')
        if not template:raise SourceError('unsupported','此来源没有配置演员作品目录模板')
        raw,_,url=self.get(self.url(template,actor_id=identity,query=names[0],page=page))
        kind=self.options.get('kind','html')
        if kind=='html':soup=document(raw)
        mapping=self.options.get('catalog_map') or self.options.get('field_map')
        if kind=='json':
            items=json_items(raw,self.options.get('items_path',''));rows=[]
            for item in items:
                if not isinstance(item,dict):continue
                rows.extend(parse_metadata(json.dumps(item).encode(),url,self.name,kind,mapping))
        else:rows=parse_metadata(raw,url,self.name,kind,mapping,self.options.get('items_path',''))
        records=[]
        for r in rows:
            if not r.get('code'):continue
            try:records.append(self.record(r,url).validated(r['code']))
            except SourceError:continue
        if rows and not records:raise SourceError('parse_error','目录条目未提供可核对的作品番号，未作为空目录处理')
        more=False;total=0
        if kind=='json':
            try:data=json.loads(raw)
            except ValueError:raise SourceError('parse_error','目录返回的内容不是有效 JSON') from None
            value=get_path(data,self.options.get('has_more_path') or 'has_more')
            if value is None:value=get_path(data,'has_next')
            more=value is True or value==1 or isinstance(value,str) and value.lower() in {'true','1'}
            count=get_path(data,self.options.get('total_path') or 'total')
            try:total=max(0,int(count or 0))
            except (TypeError,ValueError):total=0
        else:more=bool(soup.select_one('a[rel="next"][href]'))
        return {'records':records,'has_more':more,'total':total}
    def catalog_detail(self,row):
        if 'code' not in self.capabilities:return row
        detail=self.lookup(row.code)
        for key in ('title','cover_url','release_date','publisher','studio','duration','series','director','description','actors','genres','tags'):
            if not getattr(detail,key):setattr(detail,key,getattr(row,key))
        return detail
