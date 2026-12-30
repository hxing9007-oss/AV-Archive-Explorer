import re
from urllib.parse import quote,urljoin
from .base import Adapter,SourceRecord,ActorCredit,SourceError,document
from .identity import same_code
from .sample_images import html_gallery

class MGStage(Adapter):
    key='mgstage';name='MGStage';capabilities={'code'}
    def lookup(self,code):
        if not re.match(r'^(?:SIRO|\d+[A-Z]+)-\d+$',code):raise SourceError('not_applicable','MGStage 仅接收素人编号')
        raw,_,url=self.get(self.base+'/product/product_detail/'+quote(code,safe='')+'/');soup=document(raw);fields={}
        for th in soup.select('th'):
            td=th.find_next_sibling('td')
            if td:fields[th.get_text(' ',strip=True).strip('：:')]=td
        def text(*names):return next((fields[n].get_text(' ',strip=True) for n in names if n in fields),'')
        actual=text('品番','商品番号');heading=soup.select_one('h1')
        if not actual or not same_code(actual,code):raise SourceError('mismatch','MGStage 页面未声明精确匹配的品番')
        if not heading:raise SourceError('parse_error','MGStage 未提供作品标题')
        actor=fields.get('出演');credits=[]
        if actor:
            for a in actor.select('a[href]'):
                name=a.get_text(' ',strip=True)
                if name:credits.append(ActorCredit(name,source=self.key,profile_url=urljoin(url,a['href'])))
            if not credits:
                credits=[ActorCredit(n.strip(),source=self.key) for n in re.split('[、/]',actor.get_text(' ',strip=True)) if n.strip() not in {'','---','不明','素人'}]
        cover=soup.select_one('a#EnlargeImage,a[href*="_e_"],meta[property="og:image"]');summary=soup.select_one('.introduction,.txt.introduction,#introduction')
        return SourceRecord(code,title=heading.get_text(' ',strip=True),cover_url=urljoin(url,cover.get('href') or cover.get('content') or '') if cover else '',
            release_date=text('配信開始日','発売日').replace('/','-')[:10],studio=text('メーカー'),publisher=text('レーベル'),duration=text('収録時間'),series=text('シリーズ'),
            actors=credits,genres=[a.get_text(' ',strip=True) for a in fields.get('ジャンル',soup.new_tag('span')).select('a')],description=summary.get_text(' ',strip=True) if summary else '',sample_images=html_gallery(soup,url,self.key),source=self.key,source_url=url).validated(code)
