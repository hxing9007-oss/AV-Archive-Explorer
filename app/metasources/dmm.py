import os,json
from urllib.parse import urlencode
from .base import Adapter,SourceRecord,ActorCredit,SourceError
from ..video import code_key
from .identity import same_code,query_code
from .sample_images import image_urls


class DMM(Adapter):
    key='dmm';name='FANZA / DMM 官方 API';capabilities={'code','title','actor','actor_works'}
    def request(self,endpoint,values):
        credentials=self.options.get('_credentials')
        api_id=credentials.get('dmm_api_id','') if credentials is not None else os.getenv('DMM_API_ID','')
        affiliate=credentials.get('dmm_affiliate_id','') if credentials is not None else os.getenv('DMM_AFFILIATE_ID','')
        if not api_id or not affiliate:raise SourceError('credentials_required','DMM 需要配置 API ID 和 Affiliate ID')
        values={'api_id':api_id,'affiliate_id':affiliate,'output':'json',**values}
        raw,_,_=self.get(self.base+'/affiliate/v3/'+endpoint+'?'+urlencode(values))
        try:data=json.loads(raw);result=data['result']
        except (ValueError,KeyError,TypeError):raise SourceError('parse_error','DMM API 未返回有效 JSON') from None
        status=int(result.get('status',200))
        if status!=200:raise SourceError('invalid_credentials' if status in {401,403} else 'rate_limited' if status==429 else 'api_error','DMM API 拒绝请求，请检查授权与参数',status)
        return result

    def search(self,query,page=1,actor=None):
        values={'site':self.options.get('site','FANZA'),'service':self.options.get('service','digital'),'floor':self.options.get('floor','videoa'),'keyword':query,'hits':10,'offset':(page-1)*10+1}
        if actor:values.pop('keyword',None);values.update(article='actress',article_id=actor.external_id)
        result=self.request('ItemList',values);items=result.get('items');records=[]
        if not isinstance(items,list):raise SourceError('parse_error','DMM ItemList 缺少 items 列表')
        for item in items:
            try:
                rawcode=item.get('code') or item.get('product_code') or item.get('number') or item.get('product_id')
                code=query_code(rawcode)
                records.append(self.parse(json.dumps({'result':{'status':200,'items':[item]}}),code))
            except (ValueError,SourceError):continue
        if items and not records:raise SourceError('uncertain_mapping','DMM 搜索返回候选，但产品编号不能可靠映射为作品番号')
        return {'records':records,'has_more':len(items)>=10,'total':result.get('total_count')}

    def actor_search(self,query,page=1):
        result=self.request('ActressSearch',{'keyword':query,'hits':10,'offset':(page-1)*10+1});actors=[]
        if not isinstance(result.get('actress'),list):raise SourceError('parse_error','DMM ActressSearch 缺少 actress 列表')
        for a in result['actress']:
            if not a.get('name'):continue
            image=a.get('imageURL') or {}
            actors.append(ActorCredit(name=str(a['name']),aliases=[a['ruby']] if a.get('ruby') else [],avatar_url=str(image.get('large') or image.get('small') or ''),external_id=str(a.get('id') or ''),source=self.key))
        return {'actors':actors,'has_more':len(actors)>=10,'total':result.get('total_count')}
    def lookup(self,code):
        credentials=self.options.get('_credentials')
        api_id=credentials.get('dmm_api_id','') if credentials is not None else os.getenv('DMM_API_ID','')
        affiliate=credentials.get('dmm_affiliate_id','') if credentials is not None else os.getenv('DMM_AFFILIATE_ID','')
        if not api_id or not affiliate:raise SourceError('credentials_required','官方 API 需要用户自己的 DMM_API_ID 和 DMM_AFFILIATE_ID（在本地 .env 配置）')
        values={'api_id':api_id,'affiliate_id':affiliate,'site':self.options.get('site','FANZA'),
                'service':self.options.get('service','digital'),'floor':self.options.get('floor','videoa'),
                'keyword':code,'hits':20,'output':'json'}
        mapping=self.options.get('cid_map',{}).get(code)
        if mapping:values['cid']=mapping
        raw,_,_=self.get(self.options['endpoint']+'?'+urlencode(values))
        return self.parse(raw,code,mapping)

    def parse(self,raw,code,mapped_cid=None):
        try:data=json.loads(raw);result=data['result']
        except (ValueError,KeyError,TypeError):raise SourceError('parse_error','DMM API 未返回有效作品 JSON') from None
        status=int(result.get('status',200))
        if status!=200:raise SourceError('restricted' if status in {401,403} else 'rate_limited' if status==429 else 'server_error','DMM API 拒绝请求或返回错误',status)
        items=result.get('items',[])
        matches=[]
        for item in items:
            ids=[item.get(k,'') for k in ('code','product_code','product_id','number')]
            if any(same_code(str(v),code) for v in ids if v) or (mapped_cid and item.get('content_id')==mapped_cid):matches.append(item)
        if not matches:
            raise SourceError('uncertain_mapping' if items else 'not_found','API 返回候选，但没有可靠番号与 CID 对应关系' if items else '官方 API 未找到此作品')
        if len(matches)!=1:raise SourceError('ambiguous','DMM 返回多个同号候选，请核对正式 CID 映射')
        item=matches[0];info=item.get('iteminfo') or {}
        def names(key):return [str(r.get('name','')).strip() for r in info.get(key,[]) if r.get('name')]
        actors=[ActorCredit(name=str(a.get('name','')),source=self.key,external_id=str(a.get('id','')),aliases=[a['ruby']] if a.get('ruby') else []) for a in info.get('actress',[]) if a.get('name')]
        image=item.get('imageURL') or {}
        return SourceRecord(code=code,title=str(item.get('title','')),cover_url=image.get('large') or image.get('list') or '',
            release_date=str(item.get('date',''))[:10],studio=' / '.join(names('maker')),publisher=' / '.join(names('label')),
            duration=str(item.get('volume','')),series=' / '.join(names('series')),director=' / '.join(names('director')),
            actors=actors,genres=names('genre'),sample_images=image_urls((item.get('sampleImageURL',{}).get('sample_l',{}) or {}).get('image',[])),source=self.key,source_url=str(item.get('URL','')))
