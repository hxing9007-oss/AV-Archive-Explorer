import json
from .base import Adapter,SourceRecord,ActorCredit,SourceError
from .identity import same_code

class JAVStash(Adapter):
    key='javstash';name='JAVStash';capabilities={'code'}
    def lookup(self,code):
        key=self.options.get('_credentials',{}).get('javstash_key','')
        if not key:raise SourceError('credentials_required','JAVStash 需要本人的 API Key；未发起请求')
        query='query searchScene($term: String!, $limit: Int) { searchScene(term: $term, limit: $limit) { id code title release_date duration director details studio { id name } performers { performer { id name } } tags { id name } images { id url } } }'
        endpoint=self.base if self.base.endswith('/graphql') else self.base+'/graphql'
        raw,_,_=self.client.post_json(endpoint,{'query':query,'variables':{'term':code,'limit':5}},headers={'ApiKey':key})
        try:data=json.loads(raw)
        except ValueError:raise SourceError('parse_error','JAVStash 未返回 GraphQL JSON') from None
        if data.get('errors'):raise SourceError('invalid_credentials' if 'authoriz' in str(data['errors']).lower() else 'parse_error','JAVStash 返回授权或查询错误')
        rows=(data.get('data') or {}).get('searchScene') or [];row=next((r for r in rows if same_code(r.get('code'),code)),None)
        if not row:raise SourceError('not_found','JAVStash 没有相同番号的结果')
        actors=[ActorCredit(a['performer']['name'],source=self.key,external_id=str(a['performer'].get('id',''))) for a in row.get('performers',[]) if a.get('performer',{}).get('name')]
        return SourceRecord(code=row['code'],title=row.get('title') or '',release_date=(row.get('release_date') or '')[:10],duration=str(row['duration']//60) if row.get('duration') else '',
            studio=(row.get('studio') or {}).get('name',''),director=row.get('director') or '',description=row.get('details') or '',actors=actors,
            genres=[t['name'] for t in row.get('tags',[]) if t.get('name')],source=self.key,source_url=self.base.removesuffix('/graphql')+'/scenes/'+str(row['id'])).validated(code)
