"""R18.dev 公共 JSON 合约；参考 javinizer/javinizer-go/internal/scraper/r18dev。
只复用数据格式与“先 dvd_id 再 combined”验证流程，不采用其验证绕过逻辑。
"""
import json,re,logging
from urllib.parse import quote,urljoin
from .base import Adapter,ActorCredit,SourceRecord,SourceError
from .identity import same_code
from ..language import match_key
from .sample_images import r18_gallery
from ..sample_identity import display_matches

class R18Dev(Adapter):
    key='r18dev';name='R18.dev';capabilities={'code','actor_catalog'}
    def lookup_samples(self,code):
        from .identity import query_code
        normalized=query_code(code);logger=logging.getLogger('av.online')
        records=[r for r in self.options.get('_sample_identity_records',[]) if display_matches(code,r.get('record_code')) and r.get('record_cid')]
        logger.info('Sample lookup source=r18dev input=%s normalized=%s mapped_cids=%s url=%s',code,normalized,[r['record_cid'] for r in records],self.base+'/videos/vod/movies/detail/-/dvd_id='+quote(normalized,safe='')+'/json')
        try:return self.lookup(normalized)
        except SourceError as error:
            if error.status!=404:raise
            cids={r['record_cid'] for r in records}
            if len(cids)!=1:
                raise SourceError('number_not_indexed','R18.dev 番号索引返回 HTTP 404；没有唯一可信 CID，不能据此断言作品未收录',404) from None
            cid=next(iter(cids));evidence=next(r for r in records if r['record_cid']==cid)
            url=self.base+'/videos/vod/movies/detail/-/combined='+quote(cid,safe='')+'/json'
            logger.info('Sample lookup source=r18dev input=%s normalized=%s cid=%s basis=verified_record url=%s',code,normalized,cid,url)
            try:raw,_,final=self.get(url)
            except SourceError as missing:
                if missing.status==404:raise SourceError('not_found','R18.dev 番号索引及已核对 CID 详情均返回 404，该来源当前未提供此记录',404) from None
                raise
            data=self.decode(raw)
            if str(data.get('content_id') or '')!=cid:raise SourceError('mismatch','R18.dev 详情 CID 与已核对记录冲突')
            return self.parse(data,code,final,cid,evidence).validated(code)
    def actor_catalog(self,external_id,names,page=1):
        if not str(external_id).isdigit() or not 1<=page<=1000:raise SourceError('invalid_request','演员来源 ID 或页码无效')
        # 此地址来自来源自身作品列表页的 loadPage()，不猜测 API 路径。
        url=self.base+'/videos/vod/movies/list2/json?id='+str(external_id)+'&type=actress&page='+str(page)
        raw,_,final=self.get(url);data=self.decode(raw);rows=data.get('results')
        if not isinstance(rows,list) or not isinstance(data.get('total_results'),int):raise SourceError('parse_error','R18.dev 演员目录结构无效')
        keys={match_key(n) for n in names if n}
        for row in rows:
            if not isinstance(row,dict) or str(row.get('actress_id'))!=str(external_id):raise SourceError('mismatch','来源返回了不同演员的目录')
            if not any(match_key(str(row.get(k) or '')) in keys for k in ('actress_name_kanji','actress_name_romaji')):
                raise SourceError('mismatch','来源演员姓名与本地艺名/别名不匹配，未自动关联')
        return {'items':rows,'total':data['total_results'],'page':page,'has_more':page*100<data['total_results'],'source_url':final}

    def catalog_detail(self,row):
        code=row.get('dvd_id') or '';content=str(row.get('content_id') or '')
        if not code or not content:raise SourceError('uncertain_mapping','目录记录缺少可靠番号，未根据 CID 猜测')
        url=self.base+'/videos/vod/movies/detail/-/combined='+quote(content,safe='')+'/json'
        raw,_,final=self.get(url);data=self.decode(raw)
        if str(data.get('content_id') or '')!=content:raise SourceError('mismatch','目录和详情的内容 ID 不同')
        return self.parse(data,code,final,content).validated(code)
    def lookup(self,code):
        if code.startswith('FC2-PPV-'):raise SourceError('not_applicable','R18.dev 不提供 FC2 作品目录，转交 FC2 来源')
        url=self.base+'/videos/vod/movies/detail/-/dvd_id='+quote(code,safe='')+'/json'
        raw,_,final=self.get(url);data=self.decode(raw)
        content=str(data.get('content_id') or '').strip()
        if not content:raise SourceError('not_found','R18.dev 没有返回对应作品')
        actual=data.get('dvd_id')
        if actual and not same_code(actual,code):raise SourceError('mismatch','R18.dev 返回不同番号，未使用模糊命中')
        # legacy dvd_id 响应可能没有 dvd_id。这里只接受标准字母前缀+数字的精确核心匹配。
        mapped=self.options.get('_sample_identity_records',[])
        verified=next((r for r in mapped if r.get('record_cid')==content and display_matches(code,r.get('record_code'))),None)
        if not actual and not same_code(content,code) and not verified:raise SourceError('uncertain_mapping','R18.dev 返回的 CID 缺少可核对的番号映射；归属待确认')
        combined=self.base+'/videos/vod/movies/detail/-/combined='+quote(content,safe='')+'/json'
        raw,_,final=self.get(combined);full=self.decode(raw)
        if str(full.get('content_id') or '')!=content:raise SourceError('mismatch','R18.dev 两级 JSON 的内容 ID 不一致')
        return self.parse(full,code,final,content,verified)

    @staticmethod
    def decode(raw):
        try:data=json.loads(raw)
        except (ValueError,UnicodeError):raise SourceError('parse_error','R18.dev 返回的内容不是 JSON') from None
        if not isinstance(data,dict):raise SourceError('parse_error','R18.dev JSON 顶层结构错误')
        return data

    def parse(self,data,code,url,verified_content='',record_evidence=None):
        actual=data.get('dvd_id') or ''
        if actual and not same_code(actual,code):raise SourceError('mismatch','R18.dev 完整资料的番号不匹配')
        if not actual and not (record_evidence and record_evidence.get('record_cid')==str(data.get('content_id') or '')) and (not verified_content or not same_code(data.get('content_id'),code)):raise SourceError('uncertain_mapping','R18.dev 未提供可验证番号')
        actors=[]
        for a in data.get('actresses') or []:
            if not isinstance(a,dict):continue
            values=[str(a.get(k) or '').strip() for k in ('name_kanji','name_romaji','name_kana','name')]
            name=next((n for n in values if n),'')
            if not name:continue
            image=str(a.get('image_url') or '').strip()
            if image and not image.startswith(('https://','http://')):
                image=urljoin('https://pics.dmm.co.jp/mono/actjpgs/',image)
            actors.append(ActorCredit(name=name,aliases=[n for n in values if n and n!=name],avatar_url=image,external_id=str(a.get('id') or ''),source=self.key))
        def label(key):
            value=data.get(key+'_name_ja') or data.get(key+'_name_en') or data.get(key)
            return str(value.get('name') or '') if isinstance(value,dict) else str(value or '')
        images=data.get('images') or {};jacket=images.get('jacket_image') or {}
        cover=next((str(v).strip() for v in [data.get('jacket_full_url'),jacket.get('large'),jacket.get('large2'),data.get('jacket_thumb_url')] if v and str(v).strip()),'')
        title=str(data.get('title_ja') or data.get('title_en') or data.get('title') or '').strip()
        if not title:raise SourceError('parse_error','R18.dev JSON 缺少作品名称')
        directors=[str(d.get('name_kanji') or d.get('name_romaji') or '') for d in data.get('directors') or [] if isinstance(d,dict)]
        genres=[str(g.get('name_ja') or g.get('name_en') or g.get('name') or '') for g in data.get('categories') or [] if isinstance(g,dict)]
        samples=r18_gallery(data)
        evidence={'input_code':code,'source':self.key,'record_code':actual or (record_evidence or {}).get('record_code') or code,'record_cid':str(data.get('content_id') or verified_content),'sample_urls':samples,'record_id':url}
        return SourceRecord(code=code,sample_identity=evidence,original_code=actual if actual and actual!=code else '',title=title,cover_url=cover,release_date=str(data.get('release_date') or '')[:10],
            studio=label('maker'),publisher=label('label'),series=label('series'),duration=str(data.get('runtime_mins') or data.get('runtime_minutes') or ''),
            director=' / '.join(n for n in directors if n) or str(data.get('director') or ''),description=str(data.get('comment_ja') or data.get('description_ja') or data.get('comment_en') or data.get('description_en') or data.get('description') or ''),
            title_en=str(data.get('title_en') or ''),description_en=str(data.get('comment_en') or data.get('description_en') or ''),description_ja=str(data.get('comment_ja') or data.get('description_ja') or ''),description_zh=str(data.get('description_zh') or ''),
            actors=actors,genres=genres,sample_images=r18_gallery(data),source=self.key,source_url=url)
