import re
from urllib.parse import quote
from .base import Adapter,SourceError,document
from .reference_html import exact_link,parse_labeled

class TokyoHot(Adapter):
    key='tokyohot';name='Tokyo-Hot';capabilities={'code'}
    def lookup(self,code):
        if not re.fullmatch(r'[NK]-?\d{3,5}',code,re.I):raise SourceError('not_applicable','Tokyo-Hot 仅查询本站明确的 N/K 系列编号')
        raw,_,url=self.get(self.base+'/product/?q='+quote(code.replace('-',''),safe=''));links=exact_link(document(raw),url,code,r'/product/[^/?]+')
        if not links:raise SourceError('not_found','Tokyo-Hot 没有精确匹配结果')
        raw,_,url=self.get(links[0]);return self.parse(raw,url,code)
    def parse(self,raw,url,code):return parse_labeled(raw,url,code,self.key,['h1','title'],['img[src*="jacket"]','img[src*="list_image"]','video[poster]','meta[property="og:image"]'])
