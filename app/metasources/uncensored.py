import json,re
from urllib.parse import quote,urljoin
from .base import Adapter,SourceRecord,ActorCredit,SourceError,document
from .identity import same_code
from ..metadata import image_value

class StudioJSON(Adapter):
    capabilities={'code'};separator='_'
    def lookup(self,code):
        if not re.fullmatch(r'\d{6}-\d{2,4}',code):raise SourceError('not_applicable','该厂商仅支持日期型番号')
        identity=code.replace('-',self.separator);url=self.base+'/dyn/phpauto/movie_details/movie_id/'+identity+'.json';raw,_,final=self.get(url)
        try:data=json.loads(raw)
        except ValueError:raise SourceError('parse_error','厂商没有返回有效目录 JSON') from None
        if not isinstance(data,dict) or not same_code(str(data.get('MovieID') or data.get('ID') or ''),code):raise SourceError('mismatch','厂商 JSON 编号与目标不一致')
        title=data.get('Title') or '';actors=data.get('Actresses') or data.get('Actor') or data.get('Actors') or []
        if isinstance(actors,str):actors=[actors]
        credits=[]
        for a in actors:
            name=(a.get('Name') or a.get('ActressName') or a.get('ActorName') or '') if isinstance(a,dict) else str(a)
            if name:credits.append(ActorCredit(name,source=self.key))
        genres=data.get('UCNAME') or data.get('Categories') or []
        if isinstance(genres,str):genres=[genres]
        genres=[str(g.get('Name') or g.get('name') or '') if isinstance(g,dict) else str(g) for g in genres]
        duration=str(data.get('Duration') or '')
        if duration.isdigit():duration=f'{int(duration)//60}分{int(duration)%60}秒'
        return SourceRecord(code,title=str(title),description=str(data.get('Desc') or data.get('Description') or ''),cover_url=image_value(data.get('ThumbHigh') or data.get('Thumb') or data.get('Image'),final),
            release_date=str(data.get('Release') or data.get('ReleaseDate') or '').replace('/','-')[:10],duration=duration,studio=self.name,publisher=self.name,actors=credits,genres=genres,source=self.key,source_url=final).validated(code)

class OnePondo(StudioJSON):key='onepondo';name='一本道'
class Caribbean(StudioJSON):key='caribbean';name='加勒比';separator='-'

class Heyzo(Adapter):
    key='heyzo';name='HEYZO';capabilities={'code'}
    def lookup(self,code):
        m=re.fullmatch(r'HEYZO-(\d{4})',code)
        if not m:raise SourceError('not_applicable','HEYZO 仅支持四位内容编号')
        raw,_,url=self.get(self.base+'/moviepages/'+m[1]+'/index.html');soup=document(raw)
        heading=soup.select_one('#movie h1,h1');detail=soup.select_one('.movieInfo,.movieInfoTable');fields={}
        if detail:
            for row in detail.select('tr'):
                cells=row.select('th,td')
                if len(cells)>1:fields[cells[0].get_text(' ',strip=True).strip(':：')]=cells[-1]
        canonical=soup.select_one('link[rel="canonical"]');identity=(canonical.get('href','') if canonical else url)
        if '/moviepages/'+m[1]+'/' not in identity or not heading:raise SourceError('parse_error','HEYZO 页面未提供对应作品资料')
        actors=[]
        for key,cell in fields.items():
            if '出演' in key or '女優' in key:actors.extend(ActorCredit(a.get_text(' ',strip=True),source=self.key) for a in cell.select('a') if a.get_text(strip=True))
        cover=soup.select_one('meta[property="og:image"]');summary=soup.select_one('.memo,.movieInfoText,.description')
        return SourceRecord(code,title=heading.get_text(' ',strip=True),cover_url=urljoin(url,cover.get('content','')) if cover else '',description=summary.get_text(' ',strip=True) if summary else '',release_date=next((v.get_text(' ',strip=True).replace('/','-')[:10] for k,v in fields.items() if '配信' in k),''),studio=self.name,publisher=self.name,actors=actors,genres=[a.get_text(' ',strip=True) for a in soup.select('.tag a')],source=self.key,source_url=url).validated(code)
