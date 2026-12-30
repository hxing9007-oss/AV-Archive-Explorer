import re
from urllib.parse import urljoin
from .base import Adapter,SourceRecord,SourceError,document
from .reference_html import text,first

class DLGetchu(Adapter):
    key='dlgetchu';name='DLGetchu';capabilities={'code'}
    def lookup(self,code):
        match=re.fullmatch(r'(?:DLGETCHU|GETCHU)-(\d{4,})',code,re.I)
        if not match:raise SourceError('not_applicable','DLGetchu 需要 GETCHU-作品ID，不将普通番号猜测为数字 ID')
        raw,_,url=self.get(self.base+'/i/item'+match[1]);return self.parse(raw,url,code,match[1])
    def parse(self,raw,url,code,identity):
        soup=document(raw);page=text(soup)
        if not re.search(r'作品ID\s*[:：]?\s*'+re.escape(identity)+r'\b',page):raise SourceError('mismatch','DLGetchu 作品 ID 无法核对')
        image=soup.select_one('img[src*="/data/item_img/"][src*="top.jpg"]');date=re.search(r'\d{4}/\d{2}/\d{2}',page)
        maker=soup.select_one('a[href*="dojin_circle_detail.php"]')
        return SourceRecord(code=code,title=text(first(soup,['h1'])) or str((soup.select_one('meta[property="og:title"]') or {}).get('content','')),cover_url=urljoin(url,image['src']) if image else '',
            release_date=date[0].replace('/','-') if date else '',studio=text(maker),genres=[text(a) for a in soup.select('a[href*="genre_id="]') if text(a)],
            description=text(soup.select_one('#description,.description')),source=self.key,source_url=url).validated(code)
