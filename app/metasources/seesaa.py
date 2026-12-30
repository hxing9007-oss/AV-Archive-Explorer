"""公开 AV 名称 Wiki 的“作品説明”引用区块；不读取演员简介或推荐列表。"""
import re
from urllib.parse import quote
from .base import Adapter,SourceRecord,SourceError,document
from .identity import same_code

class SeesaaSynopsis(Adapter):
    key='seesaa';name='Seesaa 作品説明资料';capabilities={'code'}
    def lookup(self,code):
        if not re.fullmatch(r'[A-Z]{2,10}-\d{2,8}',code):raise SourceError('not_applicable','该 Wiki 适配器仅查询标准作品番号')
        url=self.base+'/av_name/d/'+quote(code,safe='')
        raw,_,final=self.get(url);return self.parse(raw,final,code)
    def parse(self,raw,url,code):
        soup=document(raw);fields={}
        for th in soup.select('table th'):
            td=th.find_next_sibling('td')
            if td:fields[th.get_text(strip=True)]=td.get_text(' ',strip=True)
        actual=fields.get('品番','')
        if not same_code(actual,code):raise SourceError('mismatch','Wiki 基本资料中的品番不符，未采用附近作品简介')
        heading=next((h for h in soup.select('h3') if re.fullmatch(re.escape(code)+r'\s*の作品説明',h.get_text(' ',strip=True))),None)
        intro=None
        if heading:
            # Heading wrappers and content blocks are siblings on the actual site.
            block=heading.find_parent(class_='title-1') or heading
            for node in block.next_siblings:
                if getattr(node,'name',None) is None:continue
                if node.select_one('h2,h3') or node.name in {'h2','h3'}:break
                intro=node if node.name=='blockquote' else node.select_one('blockquote')
                if intro:break
        text=intro.get_text('\n',strip=True) if intro else ''
        return SourceRecord(code=code,title=fields.get('タイトル') or code,description=text,description_ja=text,
            description_evidence={'field':'作品説明 / blockquote','record_code':actual,'record_cid':fields.get('配信品番',''),
                                  'basis':'同页基本资料品番及专属作品説明标题；只取引用区块','origin':'public_catalog_quote'},
            source=self.key,source_url=url).validated(code)
