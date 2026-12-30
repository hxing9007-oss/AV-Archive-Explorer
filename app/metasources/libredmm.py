"""LibreDMM public JSON contracts (legacy Rails and current public web API)."""
import json
from urllib.parse import quote,urljoin
from .base import Adapter,ActorCredit,SourceRecord,SourceError
from .identity import same_code

class LibreDMM(Adapter):
    key='libredmm';name='LibreDMM';capabilities={'code'}
    def lookup(self,code):
        # The current public frontend calls this endpoint. /search now returns
        # its Svelte shell, even with format=json. Keep the old contract only for
        # older installations and their previously validated persistent cache.
        try:
            raw,headers,url=self.get(self.base+'/api/v1/movies/'+quote(code,safe=''))
            data=self.decode(raw)
        except SourceError as error:
            if error.kind not in {'not_found','parse_error'}:raise
            raw,headers,url=self.get(self.base+'/search?q='+quote(code,safe='')+'&format=json')
            data=self.decode(raw)
        if isinstance(data,dict) and 'movie' in data:
            if not isinstance(data['movie'],dict):raise SourceError('parse_error','LibreDMM 作品记录结构无效')
            return self.parse_current(data['movie'],url,code)
        if isinstance(data,dict) and data.get('works'):
            raise SourceError('uncertain_mapping','LibreDMM 返回多个同号作品，需要进一步核对，未自动选择简介')
        if not isinstance(data,dict):raise SourceError('parse_error','LibreDMM JSON 结构无效')
        if data.get('err'):
            if hasattr(self.client,'invalidate'):self.client.invalidate(url)
            raise SourceError('pending' if any(s in str(data['err']).lower() for s in ['process','pending','wait']) else 'not_found','LibreDMM 当前尚未返回可用资料；不会将处理中认定为成功')
        actual=data.get('normalized_id') or data.get('subtitle')
        if not same_code(actual,code):raise SourceError('mismatch','LibreDMM 返回的作品身份无法核对')
        actors=[ActorCredit(a['name'],source=self.key,avatar_url=urljoin(url,a.get('image_url') or '')) for a in data.get('actresses',[]) if isinstance(a,dict) and a.get('name')]
        first=lambda key:next((str(n).strip() for n in data.get(key,[]) if n),'')
        return SourceRecord(code=code,title=str(data.get('title') or ''),cover_url=urljoin(url,data['cover_image_url']) if data.get('cover_image_url') else '',release_date=str(data.get('date') or '')[:10],
            duration=str(int(data['volume'])//60) if data.get('volume') else '',studio=first('makers'),publisher=first('labels'),director=first('directors'),
            description=str(data.get('description') or ''),description_evidence={'field':'description','record_code':actual,'record_cid':data.get('subtitle',''),
                'basis':'JSON normalized_id 精确匹配输入番号；读取独立 description 字段','source_url':url,'upstream_url':data.get('url',''),'origin':'public_catalog'},
            actors=actors,genres=data.get('genres') or [],source=self.key,source_url=data.get('url') or url).validated(code)

    @staticmethod
    def decode(raw):
        try:return json.loads(raw)
        except (ValueError,UnicodeError):
            # A normal JS application shell is not evidence of a CAPTCHA.
            raise SourceError('parse_error','LibreDMM 返回网页而非作品 JSON；不能据此判断作品或简介不存在') from None

    def parse_current(self,data,url,code):
        actual=data.get('code')
        if not same_code(actual,code) or data.get('base_code') and not same_code(data['base_code'],code):
            raise SourceError('mismatch','LibreDMM 返回的作品身份无法核对')
        names=lambda key:[str(x.get('name') or '').strip() for x in data.get(key,[]) if isinstance(x,dict) and x.get('name')]
        first=lambda key:next(iter(names(key)),'')
        actors=[ActorCredit(a['name'],source=self.key,external_id=str(a.get('id') or ''),
                    avatar_url=urljoin(url,a['image_url']) if a.get('image_url') else '')
                for a in data.get('actresses',[]) if isinstance(a,dict) and a.get('name')]
        products=[p for p in data.get('products',[]) if isinstance(p,dict)]
        product=next((p for p in products if p.get('preferred')),next(iter(products),{}))
        cover=data.get('cover') or {};cover=cover if isinstance(cover,dict) else {}
        description=data.get('description') or ''
        if not isinstance(description,str):raise SourceError('parse_error','LibreDMM 简介字段不是文本')
        return SourceRecord(code=actual,title=str(data.get('title') or ''),
            cover_url=urljoin(url,cover['url']) if cover.get('url') else '',release_date=str(data.get('release_date') or '')[:10],
            duration=str(data.get('runtime_minutes') or ''),studio=first('makers'),publisher=first('labels'),series=first('series'),director=first('directors'),
            actors=actors,genres=names('genres'),description=description,
            description_evidence={'field':'movie.description','record_code':actual,'record_cid':product.get('content_id') or '',
                'basis':'公开网页 API movie.code 与 base_code 核对输入番号；读取独立 description 字段',
                'source_url':url,'upstream_url':product.get('url') or '', 'origin':'public_catalog'},
            source=self.key,source_url=self.base+'/movies/'+quote(actual,safe='')).validated(code)
