from urllib.parse import quote,urljoin
from .base import Adapter,ActorCredit,SourceRecord,SourceError,document
from .reference_html import text,first,exact_link
from .identity import same_code

class JavLibrary(Adapter):
    key='javlibrary';name='JavLibrary';capabilities={'code'}
    def lookup(self,code):
        raw,_,url=self.get(self.base.rstrip('/')+'/cn/vl_searchbyid.php?keyword='+quote(code,safe=''));soup=document(raw)
        if not soup.select_one('#video_info'):
            links=exact_link(soup,url,code,r'(?:\?v=|/[^/]+\.html)')
            if not links:raise SourceError('not_found','JavLibrary 没有精确匹配结果')
            raw,_,url=self.get(links[0])
        return self.parse(raw,url,code)
    def parse(self,raw,url,code):
        soup=document(raw);actual=text(soup.select_one('#video_id .text'))
        if not same_code(actual,code):raise SourceError('mismatch','JavLibrary 详情页编号不一致')
        def field(name):return text(soup.select_one('#video_'+name+' .text'))
        cover=soup.select_one('#video_jacket_img')
        actors=[ActorCredit(text(a),source=self.key,profile_url=urljoin(url,a['href'])) for a in soup.select('#video_cast a[href]') if text(a)]
        return SourceRecord(code=actual,title=text(first(soup,['#video_title h3','#video_title a','h3.post-title'])),cover_url=urljoin(url,cover.get('src','')) if cover else '',
            release_date=field('date'),duration=field('length'),studio=field('maker'),publisher=field('label'),director=field('director'),
            actors=actors,genres=[text(a) for a in soup.select('#video_genres a') if text(a)],source=self.key,source_url=url).validated(code)
