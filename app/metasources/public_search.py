import re
from urllib.parse import urljoin,urlsplit,urlencode
from .base import Adapter,SourceError,document,structured
from .identity import same_code
from ..sources import extract_code

class PublicSearch(Adapter):
    capabilities={'code'}
    def lookup(self,code):
        raw,_,url=self.get(self.base+'/');soup=document(raw);form=None;field=None
        for candidate in soup.select('form[action]'):
            node=candidate.select_one('input[type="search"][name],input[name="s"],input[name="q"],input[name="keyword"],input[name="search"]')
            if node:form,field=candidate,node['name'];break
        if form is None:raise SourceError('unsupported','来源未提供可核对的公开搜索表单；可配置实际详情模板')
        action=urljoin(url,form.get('action') or url)
        if urlsplit(action).netloc!=urlsplit(url).netloc:raise SourceError('restricted','搜索表单属于其他网站')
        if form.get('method','get').lower()=='post':raw,_,url=self.client.post(action,{field:code})
        else:raw,_,url=self.get(action+('&' if '?' in action else '?')+urlencode({field:code}))
        soup=document(raw);matches=[]
        for a in soup.select('a[href]'):
            target=urljoin(url,a['href'])
            if urlsplit(target).netloc!=urlsplit(url).netloc:continue
            if re.search(r'download|torrent|magnet',target,re.I):continue
            if same_code(extract_code(a.get_text(' ',strip=True)+' '+a.get('title','')),code) and target not in matches:matches.append(target)
        if not matches:
            return structured(raw,url,self.key,code).validated(code)
        records=[]
        for target in matches[:3]:
            raw,_,final=self.get(target)
            try:records.append(structured(raw,final,self.key,code).validated(code))
            except SourceError as e:
                if e.kind in {'restricted','rate_limited'}:raise
        if len(records)!=1:raise SourceError('parse_error','来源没有唯一、可验证的结构化作品资料')
        return records[0]

class Jav123(PublicSearch):key='jav123';name='JAV123'
class AVSox(PublicSearch):key='avsox';name='AVSOX'
