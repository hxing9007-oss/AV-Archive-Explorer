"""MOODYZ 官方公开作品页；只读取页面明确声明的品番及作品介绍。"""
import re
from urllib.parse import quote
from .base import Adapter,SourceRecord,ActorCredit,SourceError,document
from .identity import same_code

class Moodyz(Adapter):
    key='moodyz';name='MOODYZ 官方作品介绍';capabilities={'code'}
    def lookup(self,code):
        if not re.fullmatch(r'(?:MIDV|MIDE|MIDD|MID|MIFD|MIGD|MIZD|MDVR|MIDA)-\d+',code,re.I):
            raise SourceError('not_applicable','MOODYZ 仅查询自身已知作品系列')
        return self.lookup_detail(code)
    def lookup_detail(self,code):
        url=self.base+'/works/detail/'+quote(code.replace('-','').lower(),safe='')
        raw,_,final=self.get(url);return self.parse(raw,final,code)
    def parse(self,raw,url,code):
        soup=document(raw);root=soup.select_one('.p-workPage')
        if not root:raise SourceError('parse_error','厂商没有返回作品详情区域')
        identities=[]
        for header in root.select('.th'):
            if header.get_text(strip=True)!='品番':continue
            row=header.parent
            for tag in row.select('.c-tag02'):tag.decompose()
            identities.extend(re.findall(r'\b[A-Za-z]{2,10}[-_]?\d{2,8}\b',row.get_text(' ',strip=True)))
        matched=next((n for n in identities if same_code(n,code)),None)
        if not matched:raise SourceError('mismatch','厂商详情品番与输入不符，资料未使用')
        heading=root.select_one('h2');intro=root.select_one('p.p-workPage__text')
        if not heading:raise SourceError('parse_error','厂商作品标题缺失')
        description=intro.get_text('\n',strip=True) if intro else ''
        return SourceRecord(code=code,title=heading.get_text(' ',strip=True),description=description,description_ja=description,
            description_evidence={'field':'p.p-workPage__text','record_code':matched,'basis':'官方作品详情区域明确品番；独立作品介绍段落','origin':'manufacturer'},
            source=self.key,source_url=url).validated(code)


class ReviewedManufacturer(Moodyz):
    """Shared detail layout, used only after the router confirms the manufacturer."""
    def __init__(self,key,options,client):
        super().__init__(options,client)
        self.key=key

    def lookup(self,code):
        if not re.fullmatch(r'[A-Z]{2,10}-\d{1,8}',code,re.I):
            raise SourceError('not_applicable','官网适配器只支持已核对的标准番号')
        return self.lookup_detail(code)
