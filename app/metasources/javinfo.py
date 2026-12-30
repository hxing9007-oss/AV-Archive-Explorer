import json
from urllib.parse import urlencode,urlsplit,quote
from .base import Adapter,SourceRecord,ActorCredit,SourceError
from .identity import same_code


class JavInfo(Adapter):
    key='javinfo';name='JAVINFO API';capabilities={'code','title','actor','actor_works'}
    def request(self,path,values):
        if urlsplit(self.base).hostname!='api.javinfo.dev':raise SourceError('config_error','JAVINFO 授权仅发送到官方 API 主机')
        key=self.options.get('_credentials',{}).get('javinfo_key','')
        if not key:raise SourceError('credentials_required','JAVINFO 需要配置 API Key，请在当前窗口的 API 设置中保存')
        raw,_,url=self.client.get(self.base+path+'?'+urlencode(values),headers={'x-javinfo-key':key})
        try:data=json.loads(raw)
        except (ValueError,UnicodeError):raise SourceError('parse_error','JAVINFO 未返回有效 JSON') from None
        if not isinstance(data,dict):raise SourceError('parse_error','JAVINFO JSON 顶层不是对象')
        if data.get('error'):raise SourceError('api_error','JAVINFO API 返回错误，请检查授权、额度和请求参数')
        return data,url

    def lookup(self,code):
        data,url=self.request('/movie',{'q':code,'providers':'fanza,dmm,javlibrary'})
        item=data.get('result')
        if not isinstance(item,dict):raise SourceError('not_found','JAVINFO 未找到对应作品')
        record=self.parse(item,url)
        if not same_code(record.code,code):raise SourceError('mismatch','JAVINFO 返回的作品番号不匹配')
        record.code=code;return record

    def search(self,query,page=1,actor=None):
        values={'q':query,'page':page,'num':10,'providers':'fanza,dmm,javlibrary'}
        if actor:values['filter']=json.dumps({'actress':actor.name},ensure_ascii=False)
        data,url=self.request('/query',values)
        rows=data.get('results')
        if not isinstance(rows,list):raise SourceError('parse_error','JAVINFO /query 缺少 results 列表')
        records=[]
        for row in rows:
            if not isinstance(row,dict):continue
            try:records.append(self.parse(row,url))
            except SourceError:continue
        if rows and not records:raise SourceError('parse_error','JAVINFO 搜索有返回数据，但没有可识别的作品编号')
        return {'records':records,'has_more':len(rows)>=10,'total':data.get('total')}

    def actor_search(self,query,page=1):
        data,url=self.request('/idols',{'q':query,'page':page,'num':10})
        rows=data.get('results')
        if not isinstance(rows,list):raise SourceError('parse_error','JAVINFO /idols 缺少 results 列表')
        actors=[]
        for a in rows:
            if not isinstance(a,dict):continue
            name=a.get('nameJa') or a.get('name')
            if not name:continue
            actors.append(ActorCredit(name=name,aliases=[n for n in [a.get('name'),*(a.get('aliases') or [])] if n and n!=name],
                avatar_url=str(a.get('image') or ''),external_id=str(a.get('id') or ''),profile_url=str(a.get('pageUrl') or ''),source=self.key))
        if rows and not actors:raise SourceError('parse_error','JAVINFO 演员数据缺少公开艺名')
        return {'actors':actors,'has_more':len(rows)>=10,'total':data.get('total')}

    def parse(self,item,url):
        code=str(item.get('dvdId') or item.get('dvd_id') or item.get('code') or '').strip()
        if not code:raise SourceError('uncertain_mapping','JAVINFO 候选只有内部 ID，未将其猜成作品番号')
        from .identity import query_code
        try:code=query_code(code)
        except ValueError:raise SourceError('parse_error','JAVINFO 作品编号无效') from None
        extra=item.get('extra') or {};rich=extra.get('actressesRich') or [];actors=[]
        names=item.get('actresses') or []
        for entry in [*rich,*names]:
            a=entry if isinstance(entry,dict) else {'name':str(entry)}
            name=a.get('nameJa') or a.get('name')
            if not name or any(n.name==name for n in actors):continue
            actors.append(ActorCredit(name=name,aliases=a.get('aliases') or [],avatar_url=str(a.get('image') or ''),external_id=str(a.get('id') or ''),source=self.key))
        def label(v):return ' / '.join(str(n) for n in v if n) if isinstance(v,list) else str(v or '')
        return SourceRecord(code=code,title=str(item.get('titleJa') or item.get('titleEn') or item.get('title') or ''),
            cover_url=str(item.get('jacketFullUrl') or item.get('jacketThumbUrl') or item.get('cover') or ''),
            release_date=str(item.get('releaseDate') or '')[:10],studio=label(item.get('makers') or extra.get('studio')),
            publisher=label(item.get('label')),series=label(item.get('series')),duration=str(item.get('runtimeMins') or ''),
            director=label(item.get('directors')),description=str(item.get('commentJa') or item.get('commentEn') or ''),
            actors=actors,genres=item.get('categories') or [],source=self.key,source_url=str(extra.get('url') or url))
