from urllib.parse import quote
from .base import Adapter,SourceError,document
from .reference_html import parse_labeled,exact_link

class JavBusPublic(Adapter):
    key='javbus';name='JavBus';capabilities={'code'}
    def lookup(self,code):
        raw,_,url=self.get(self.base+'/search/'+quote(code,safe='')+'&type=0&parent=uc')
        links=exact_link(document(raw),url,code,r'/[^/?]+$')
        if not links:raise SourceError('not_found','JavBus 没有精确匹配的公开结果')
        raw,_,url=self.get(links[0])
        return parse_labeled(raw,url,code,self.key,['h3','h1'],['a.bigImage img','.bigImage img','meta[property="og:image"]'])
