import re
import json
from urllib.parse import urlsplit
from .base import Adapter,SourceError,structured,SourceRecord,ActorCredit,document
from ..metadata import image_value,names,plain


class FC2(Adapter):
    key='fc2';name='FC2 官方';capabilities={'code'}
    def lookup(self,code):
        match=re.fullmatch(r'FC2-PPV-(\d{5,10})',code)
        if not match:raise SourceError('not_applicable','FC2 仅查询明确的 FC2-PPV 作品编号')
        raw,_,url=self.get(self.base+'/article/'+match[1]+'/')
        return self.parse(raw,url,code)
    def parse(self,raw,url,code):
        match=re.search(r'/article/(\d+)/',urlsplit(url).path)
        if not match or code!='FC2-PPV-'+match[1]:raise SourceError('mismatch','FC2 官方文件 ID 与编号不一致')
        soup=document(raw)
        for node in soup.select('script[type="application/ld+json"]'):
            try:objects=json.loads(node.string or node.get_text())
            except ValueError:continue
            objects=objects if isinstance(objects,list) else [objects]
            for item in objects:
                if not isinstance(item,dict) or item.get('@type')!='Product':continue
                # 已核对真实页面：FC2 Product 的 sku / productID 是纯数字内容 ID。
                # 映射仅在官方 /article/{id}/ 与页面声明完全一致时成立。
                if str(item.get('productID') or item.get('sku'))!=match[1]:continue
                meta=soup.select_one('meta[property="og:url"]')
                if meta and urlsplit(meta.get('content','')).path.rstrip('/')!=urlsplit(url).path.rstrip('/'):
                    raise SourceError('mismatch','FC2 官方页面声明的内容地址不一致')
                return SourceRecord(code=code,title=plain(item.get('name')),description=plain(item.get('description')),
                    cover_url=image_value(item.get('image'),url),release_date=str(item.get('datePublished') or item.get('releaseDate') or '')[:10],
                    duration=plain(item.get('duration')),actors=[ActorCredit(name=n,source=self.key) for n in names(item.get('actor') or item.get('performer'))],
                    genres=names(item.get('genre')),source=self.key,source_url=url)
        # 不把 brand / seller / uploader 当作制作商或参演者。
        record=structured(raw,url,self.key,code);record.studio='';record.publisher=''
        return record
