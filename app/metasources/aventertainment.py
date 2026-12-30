from urllib.parse import quote
from .base import Adapter,SourceError,document
from .reference_html import exact_link,parse_labeled

class AVEntertainment(Adapter):
    key='aventertainment';name='AVEntertainment';capabilities={'code'}
    def lookup(self,code):
        raw,_,url=self.get(self.base+'/ppv/search?keyword='+quote(code,safe='')+'&searchby=keyword')
        links=exact_link(document(raw),url,code,r'(?:/ppv/detail|new_detail|product_lists)')
        if not links:raise SourceError('not_found','AVEntertainment 没有可核对的结果；未使用第一条模糊候选')
        raw,_,url=self.get(links[0]);return self.parse(raw,url,code)
    def parse(self,raw,url,code):return parse_labeled(raw,url,code,self.key,['.section-title h1','.section-title h2','.section-title h3','h1'],['#PlayerCover img','meta[property="og:image"]'])
