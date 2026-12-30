import re
from urllib.parse import quote,urljoin,urlsplit
from .base import Adapter,SourceRecord,ActorCredit,SourceError,document
from .identity import same_code
from ..sources import extract_code

class AVWiki(Adapter):
    key='avwiki';name='AV-Wiki';capabilities={'code'}
    def lookup(self,code):
        raw,_,url=self.get(self.base+'/?s='+quote(code,safe=''));soup=document(raw);matches=[]
        for entry in soup.select('article'):
            if not any(same_code(c,code) for c in re.findall(r'(?:\d+)?[A-Z]{2,15}-\d+',entry.get_text(' ',strip=True),re.I)):continue
            a=entry.select_one('.read-more a[href]') or entry.select_one('h2 a[href],h1 a[href],a[rel="bookmark"][href]')
            if a:
                target=urljoin(url,a['href'])
                if urlsplit(target).netloc==urlsplit(url).netloc:matches.append(target)
        if len(set(matches))!=1:raise SourceError('not_found' if not matches else 'ambiguous','AV-Wiki 没有唯一的精确番号资料')
        raw,_,url=self.get(matches[0]);soup=document(raw);article=soup.select_one('article');actors=[]
        if not article or code.replace('-','').lower() not in re.sub('[^a-z0-9]','',article.get_text(' ',strip=True).lower()):raise SourceError('mismatch','AV-Wiki 详情品番不匹配')
        # 仅读取作者明确标注的演员分类，不把销售者或正文猜测当作职业身份。
        for a in article.select('a[href*="/actress/"],a[href*="/actors/"],a[rel="tag"][href*="/av-actress/"]'):
            name=a.get_text(' ',strip=True)
            if name and '/unknown/' not in a['href'] and name not in {'不明','未知','(≥o≤)'}:actors.append(ActorCredit(name,source=self.key,profile_url=urljoin(url,a['href'])))
        heading=article.select_one('h1');image=article.select_one('img[data-srcset],img[data-src],img.wp-post-image');cover=''
        if image:
            sizes=re.findall(r'(https?://[^,\s]+)\s+(\d+)w',image.get('data-srcset','') or image.get('srcset',''))
            cover=max(sizes,key=lambda v:int(v[1]))[0] if sizes else image.get('data-src') or image.get('src','')
        return SourceRecord(code,title=heading.get_text(' ',strip=True) if heading else code,cover_url=urljoin(url,cover) if cover else '',actors=list({a.name:a for a in actors}.values()),source=self.key,source_url=url).validated(code)
