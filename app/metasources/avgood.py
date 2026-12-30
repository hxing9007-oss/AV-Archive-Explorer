"""AVGood 的公开 HTML 搜索、演员目录和详情。仅收集元数据与来源图片。"""
import re
from urllib.parse import urljoin,urlsplit,urlencode
from bs4 import BeautifulSoup
from .base import Adapter,SourceError,SourceRecord,ActorCredit,document
from .identity import query_code,same_code
from ..language import match_key,has_kana
from .sample_images import html_gallery


def text(node):return node.get_text(' ',strip=True) if node else ''


def work_code(value):
    value=re.sub(r'\s+','',value or '')
    match=re.search(r'(?<![A-Za-z0-9])(?:FC2[-_]?PPV[-_]?\d{5,9}|[A-Za-z]{2,10}[-_]\d{2,7})(?![A-Za-z0-9])',value,re.I)
    if not match:raise SourceError('parse_error','公开页面没有可确认的作品番号')
    try:return query_code(match[0])
    except ValueError:raise SourceError('parse_error','作品番号格式无法确认') from None


class AVGood(Adapter):
    key='avgood';name='AVGood';capabilities={'code','title','actor','actor_works','actor_catalog'}
    def __init__(self,options,client):
        super().__init__(options,client);self.pages={};self.details={};self.first_catalog_page=None
    def check_url(self):return self.base+'/c/518/'
    def get(self,url):
        parts=urlsplit(url)
        if parts.hostname!=urlsplit(self.base).hostname or parts.path.startswith(('/plus/ajax/','/bbs/home.php')):
            raise SourceError('restricted','仅访问站点公开的 HTML 资料和图片，不调用 robots 禁止的路径',403)
        return super().get(url)
    def absolute(self,value,url):
        result=urljoin(url,value)
        return result if urlsplit(result).hostname==urlsplit(self.base).hostname else ''
    @staticmethod
    def next_link(soup,url):
        for anchor in soup.select('a[href]'):
            if 'next' in anchor.get('rel',[]) or text(anchor) in {'下一页','下一頁','Next','›'}:
                target=urljoin(url,anchor['href'])
                if urlsplit(target).hostname==urlsplit(url).hostname and target!=url:return target
        return ''
    def image_url(self,node,url):
        if not node:return ''
        value=node.get('data-original') or node.get('data-src') or node.get('src') or ''
        if not value or value.startswith('data:') or re.search(r'nowprinting|noavatar|placeholder|/data/img/',value,re.I):return ''
        return self.absolute(value,url)
    def listing(self,raw,url):
        return self.catalog_items(document(raw),url)
    def catalog_items(self,soup,url):
        result=[];seen=set()
        for anchor in soup.select('a[href]'):
            target=self.absolute(anchor['href'],url)
            if not re.fullmatch(r'/c/\d+\.html',urlsplit(target).path):continue
            title=text(anchor.select_one('.card-title')) or text(anchor)
            try:code=work_code(title)
            except SourceError:continue
            if target in seen:continue
            seen.add(target);result.append({'dvd_id':code,'detail_url':target,'title':title,'cover_url':self.image_url(anchor.select_one('img'),url)})
        return result,self.next_link(soup,url)
    def search_page(self,query,page=1):
        key=('query',query);url=self.base+'/c/s/?'+urlencode({'q':query,'f':'title','typeid':'1','s':'pubdate_DESC'})
        start=page if (key,page) in self.pages else 1
        for number in range(start,page+1):
            url=self.pages.get((key,number),url)
            raw,_,final=self.get(url);items,next_url=self.listing(raw,final)
            if next_url:self.pages[(key,number+1)]=next_url
            if number==page:return items,next_url,final
            if not next_url:return [],'',final
            self.pages[(key,number+1)]=next_url;url=next_url
        return [],'',url
    def parse(self,raw,url,wanted=None):
        soup=document(raw);heading=soup.select_one('h1.content-title');info=soup.select_one('.content-info')
        if not heading or not info:raise SourceError('parse_error','详情页缺少明确作品标题和资料区域')
        title=text(heading);fields={}
        for p in info.select('p'):
            header=p.select_one('.header')
            if not header:continue
            label=text(header).rstrip(':：');value=text(p)[len(text(header)):].lstrip(':： ').strip()
            mapping={'识别码':'code','識別碼':'code','发行日期':'release_date','發行日期':'release_date','长度':'duration','長度':'duration','制作商':'studio','製作商':'studio','发行商':'publisher','發行商':'publisher','系列':'series','导演':'director','導演':'director'}
            if label in mapping:fields[mapping[label]]=value
        code=work_code(fields.get('code') or title)
        if wanted and not same_code(code,wanted):raise SourceError('mismatch','详情番号与输入不一致，未保存相近作品')
        actors=[]
        for box in info.select('.star-box'):
            anchor=box.select_one('.star-name a[href]');image=box.select_one('img')
            if not anchor:continue
            profile=self.absolute(anchor['href'],url);identifier=re.fullmatch(r'/c/t/(\d+)/?(?:511/?)?',urlsplit(profile).path)
            if not identifier or not text(anchor):continue
            actors.append(ActorCredit(text(anchor),avatar_url=self.image_url(image,url),profile_url=profile,external_id=identifier[1],source=self.key))
        if not actors:
            lines=info.get_text('\n',strip=True)
            match=re.search(r'【(?:出演女优|出演女優|出演者)】\s*[:：]\s*([^\n]+)',lines)
            if match:
                # 无稳定人物链接的旧资料只保留明确列出的姓名，不猜测人物 ID。
                for name in re.split(r'\s*[、,，;/／]\s*|\s{1,}',match[1].strip()):
                    if name and len(name)<80:actors.append(ActorCredit(name,source=self.key))
        genres=[text(a) for a in info.select('.genre a') if not a.find_parent(attrs={'onmouseover':True}) and text(a)]
        if not genres:
            p=next((p for p in info.select('p') if p.select_one('.header') and text(p.select_one('.header')).rstrip(':：') in {'类别','類別'}),None)
            if p:genres=[text(p)[len(text(p.select_one('.header'))):].strip()]
        cover=soup.select_one('a.bigImage[href]');cover_url=self.absolute(cover['href'],url) if cover else ''
        if not cover_url:cover_url=self.image_url(soup.select_one('img.lazy'),url)
        samples=html_gallery(soup,url,self.key,code)
        evidence={'input_code':wanted or code,'record_code':code,'record_cid':'','record_id':url,'source':self.key,'sample_urls':samples,
                  'identity_basis':'公开详情页明确番号；剧照来自该详情页 sample-box 原图链接，排除封面和推荐作品'}
        record=SourceRecord(code=code,sample_images=samples,sample_identity=evidence,title=title,cover_url=cover_url,actors=actors,genres=[g for g in genres if g],source=self.key,source_url=url,
                            **{k:fields.get(k,'') for k in ('release_date','duration','studio','publisher','series','director')})
        return record.validated(code)
    def catalog_detail(self,row):
        url=row.get('detail_url') or ''
        if not re.fullmatch(r'/c/\d+\.html',urlsplit(url).path):raise SourceError('parse_error','详情地址不是站点公开作品页')
        raw,_,final=self.get(url);return self.parse(raw,final,row.get('dvd_id'))
    def lookup_samples(self,code):
        known=self.options.get('_sample_source_url','')
        if known and urlsplit(known).hostname==urlsplit(self.base).hostname and re.fullmatch(r'/c/\d+\.html',urlsplit(known).path):
            raw,_,final=self.get(known);record=self.parse(raw,final,code)
        else:record=self.lookup(code)
        if not record.sample_images:raise SourceError('no_samples','AVGood 作品已找到，但详情页没有公开剧照原图链接')
        return record
    def lookup(self,code):
        rows,_,_=self.search_page(code);matches=[row for row in rows if same_code(row['dvd_id'],code)]
        if not matches:raise SourceError('not_found','AVGood 公开搜索没有返回完全匹配的番号')
        best=None
        for row in matches[:3]:
            record=self.catalog_detail(row)
            if best is None or self.quality(record)>self.quality(best):best=record
            if record.complete():break
        return best
    @staticmethod
    def quality(record):return sum(bool(getattr(record,k)) for k in ('title','cover_url','release_date','duration','studio','publisher','genres'))+2*bool(record.actors)+2*any(a.external_id for a in record.actors)
    def search(self,query,page=1,actor=None):
        if actor:
            result=self.actor_catalog(actor.external_id,[actor.name,*actor.aliases],page);rows=result['items'];next_url=result.get('has_more')
        else:rows,next_url,_=self.search_page(query,page)
        records=[];seen=set()
        for row in rows:
            if row['dvd_id'] in seen:continue
            seen.add(row['dvd_id']);records.append(SourceRecord(code=row['dvd_id'],title=row['title'],cover_url=row['cover_url'],source=self.key,source_url=row['detail_url']))
        return {'records':records,'has_more':bool(next_url)}
    def actor_search(self,query,page=1):
        if page>1:return {'actors':[],'has_more':False}
        names=list(dict.fromkeys([query,*self.options.get('_actor_names',[])]));keys={match_key(n) for n in names if n}
        queries=sorted(names,key=lambda n:not has_kana(n))[:2];found={}
        for name in queries:
            rows,_,_=self.search_page(name)
            for row in rows[:4]:
                record=self.catalog_detail(row)
                for actor in record.actors:
                    if actor.external_id and match_key(actor.name) in keys:
                        actor.aliases=list(dict.fromkeys([*actor.aliases,*names]));found[actor.external_id]=actor
                if found:break
            if found:break
        if not found:raise SourceError('actor_not_found','公开搜索未返回可核对的演员资料链接，未根据作品标题猜测人物 ID')
        return {'actors':list(found.values()),'has_more':False}
    def actor_catalog(self,external_id,names,page=1):
        if not str(external_id).isdigit() or not 1<=page<=1000:raise SourceError('invalid_request','演员 ID 或页码无效')
        key=('actor',str(external_id));url=self.base+'/c/t/'+str(external_id)+'/'
        names_key=frozenset(match_key(n) for n in names if n)
        first_key=(key,names_key)
        if page==1 and self.first_catalog_page and self.first_catalog_page[0]==first_key:
            # Actor resolution already verified this first page in the current task.
            _,result=self.first_catalog_page
            self.first_catalog_page=None
            return result
        start=page if (key,page) in self.pages else 1
        for number in range(start,page+1):
            url=self.pages.get((key,number),url);raw,_,final=self.get(url);soup=document(raw)
            heading=soup.select_one('.tag-name span') or soup.select_one('.nav-current')
            if match_key(text(heading)) not in names_key:raise SourceError('mismatch','演员目录名称与所选艺名/别名不一致')
            rows,next_url=self.catalog_items(soup,final)
            if next_url:
                if not urlsplit(next_url).path.startswith('/c/t/'+str(external_id)+'/'):raise SourceError('parse_error','分页链接离开了当前演员目录')
                self.pages[(key,number+1)]=next_url
            if number==page:
                result={'items':rows,'has_more':bool(next_url),'source_url':final,'total':None}
                if page==1:self.first_catalog_page=first_key,result
                return result
            if not next_url:return {'items':[],'has_more':False,'source_url':final,'total':None}
            self.pages[(key,number+1)]=next_url;url=next_url
