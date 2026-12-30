from urllib.parse import quote
from .base import Adapter,SourceError,document
from .reference_html import parse_labeled,exact_link

class JavDBPublic(Adapter):
    key='javdb';name='JavDB';capabilities={'code'}
    def lookup(self,code):
        raw,_,url=self.get(self.base+'/search?q='+quote(code,safe='')+'&f=all');soup=document(raw)
        links=exact_link(soup,url,code,r'/v/[^/?]+')
        if not links:raise SourceError('not_found','JavDB 没有精确匹配的公开作品')
        raw,_,url=self.get(links[0]);return self.parse(raw,url,code)
    def parse(self,raw,url,code):return parse_labeled(raw,url,code,self.key,['h2.title','h1'],['img.video-cover','.video-cover img','meta[property="og:image"]'])
