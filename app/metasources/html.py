from urllib.parse import urljoin,urlsplit,urlencode,quote
from .base import Adapter,SourceError,document,structured,linked_results


class PublicHTMLAdapter(Adapter):
    result_pattern=r'/works?/|/movies?/|/v/|vl_searchbyid|vl_searchbytitle'
    def search_url(self,code):
        template=self.options.get('search_template')
        if template:return template.replace('{code}',quote(code,safe='')).replace('{query}',quote(code,safe=''))
        raw,_,url=self.get(self.base+'/');soup=document(raw)
        for form in soup.select('form'):
            if form.get('method','get').lower()!='get':continue
            inputs=form.select('input[name]')
            query=next((i for i in inputs if i.get('type')=='search' or i.get('name') in {'q','query','keyword','search'}),None)
            if query is None:continue
            target=urljoin(url,form.get('action') or '')
            if urlsplit(target).netloc!=urlsplit(url).netloc:continue
            values={i['name']:i.get('value','') for i in inputs if i.get('type')=='hidden'}
            if any(k.lower() in {'csrf','_csrf','token','password'} for k in values):continue
            values[query['name']]=code
            return target+('&' if '?' in target else '?')+urlencode(values)
        raise SourceError('unsupported','页面为动态加载或没有可核实的公开 GET 搜索表单；未调用未公开接口')

    def lookup(self,code):
        raw,_,url=self.get(self.search_url(code));soup=document(raw)
        try:return self.parse(raw,url,code)
        except SourceError as e:
            if e.kind not in {'parse_error','not_found'}:raise
        candidates=linked_results(soup,url,code,self.result_pattern)
        if not candidates:
            if any(t in soup.get_text(' ',strip=True).lower() for t in ('no results','no result','没有找到','沒有找到','該当する作品が','検索結果はありません')):
                raise SourceError('not_found','来源明确未找到此编号')
            raise SourceError('unsupported','未找到可验证的公开作品详情链接，可能为动态页面或结构变化')
        if len(candidates)>1:raise SourceError('ambiguous','来源返回多个同号候选，未自动选取')
        raw,_,final=self.get(candidates[0]);return self.parse(raw,final,code)

    def parse(self,raw,url,code):return structured(raw,url,self.key,code)
