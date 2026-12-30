"""Independent BeautifulSoup parsing of public metadata structures documented by Javinizer Go.
Reference: https://github.com/javinizer/javinizer-go/tree/main/internal/scraper (MIT).
Challenge solvers, age/login bypasses and unverified first-result fallbacks are excluded.
"""
import re
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
from .base import ActorCredit,SourceRecord,SourceError,document
from .identity import same_code
from .sample_images import html_gallery

def text(node):return node.get_text(' ',strip=True) if node else ''
def fields(soup):
    result={}
    for node in soup.select('dt,th,.panel-block strong,.single-info .title,.info .header'):
        key=re.sub(r'[\s:：]+','',text(node)).casefold()
        value=node.find_next_sibling('dd' if node.name=='dt' else 'td' if node.name=='th' else None)
        if node.name not in {'dt','th'}:
            value=node.parent.select_one('.value') if node.parent else None
            if not value:
                parts=[]
                for sibling in node.next_siblings:
                    if getattr(sibling,'name',None)=='br':break
                    parts.append(str(sibling))
                value=BeautifulSoup(''.join(parts),'html.parser')
        if key and value is not None:result[key]=value
    return result

def find(values,*labels):return next((values[re.sub(r'[\s:：]+','',label).casefold()] for label in labels if re.sub(r'[\s:：]+','',label).casefold() in values),None)
def value(values,*labels):return text(find(values,*labels))
def first(soup,selectors):return next((node for selector in selectors if (node:=soup.select_one(selector)) is not None),None)
def credits(node,source):
    result=[]
    if node:
        for a in node.select('a[href]'):
            name=text(a)
            if name:result.append(ActorCredit(name,source=source,external_id=urlsplit(a['href']).path.rstrip('/').split('/')[-1]))
        if not result:
            result=[ActorCredit(n.strip(),source=source) for n in re.split('[、/,]',text(node)) if n.strip() not in {'','不明','Unknown','---'}]
    return result

def parse_labeled(raw,url,code,source,title_selectors,cover_selectors):
    soup=document(raw);data=fields(soup);actual=value(data,'品番','番号','番號','識別碼','识别码','Product ID','商品番号')
    if not actual or not same_code(actual,code):raise SourceError('mismatch','详情页未声明与查询一致的作品编号')
    title=next((text(soup.select_one(selector)) for selector in title_selectors if text(soup.select_one(selector))), '');cover=first(soup,cover_selectors)
    if not title:raise SourceError('parse_error','来源没有提供作品标题')
    genres=find(data,'ジャンル','類別','类别','カテゴリ','Categories','Category','Tags')
    genre_names=[text(a) for a in genres.select('a')] if genres else []
    date=value(data,'配信開始日','発売日','日期','发行日期','Release Date','Release','販売日')
    match=re.search(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',date)
    return SourceRecord(code=actual,title=title.split(' | ')[0],cover_url=urljoin(url,cover.get('data-src') or cover.get('src') or cover.get('poster') or cover.get('content') or cover.get('href') or '') if cover else '',
        release_date=match[0].replace('/','-') if match else '',duration=value(data,'収録時間','長度','长度','Runtime','Length','再生時間'),
        studio=value(data,'メーカー','片商','製作商','制作商','Studio','Maker'),publisher=value(data,'レーベル','發行','发行商','Label'),
        series=value(data,'シリーズ','系列','Series'),director=value(data,'監督','導演','导演','Director'),
        actors=credits(find(data,'出演者','出演','演員','演员','Actress','Actresses','女優','Model'),source),genres=[g for g in genre_names if g],
        description=text(first(soup,['.product-description','.sentence','.description','#video_description'])),sample_images=html_gallery(soup,url,source),source=source,source_url=url).validated(code)

def exact_link(soup,url,code,pattern,limit=3):
    links=[]
    for a in soup.select('a[href]'):
        target=urljoin(url,a['href'])
        if urlsplit(target).netloc!=urlsplit(url).netloc or not re.search(pattern,urlsplit(target).path+'?'+urlsplit(target).query):continue
        tokens=[text(a),a.get('title',''),text(a.select_one('.uid,.video-title,.id'))]
        if any(same_code(token,code) or any(same_code(part,code) for part in re.findall(r'[A-Za-z]{1,10}[-_]?\d{2,8}',token)) for token in tokens):
            if target not in links:links.append(target)
        if len(links)>=limit:break
    return links
