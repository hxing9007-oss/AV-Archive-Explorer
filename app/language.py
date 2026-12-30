from __future__ import annotations

import re
import time
import unicodedata
import httpx
from difflib import SequenceMatcher
from threading import Event, Lock, local

from curl_cffi import requests
from opencc import OpenCC

_cc = OpenCC('t2s')
SEED_ACTORS = [
    {'name_zh':'桃乃木香奈','name_ja':'桃乃木かな','aliases':['桃乃木香奈','桃乃木かな']},
    {'name_zh':'石川澪','name_ja':'石川澪','aliases':['石川澪','石川 澪']},
    {'name_zh':'皆月光','name_ja':'皆月ひかる','aliases':['皆月光','皆月ひかる','皆月ヒカル','Minazuki Hikaru','Hikaru Minazuki']},
]
GLOSSARY = {
    'Blu-ray（ブルーレイ）':'蓝光（Blu-ray）','VR専用':'VR 专用',
    '単体作品':'单体作品','單體作品':'单体作品','中文字幕':'中文字幕',
    'OL':'职场女性','POV':'主观视角','VR':'虚拟现实','3D':'立体影像','4K':'4K超高清',
    'AV女優':'女优','女優':'女优','お姉さん':'姐姐','お姉ちゃん':'姐姐','姉':'姐姐',
    'ドキュメンタリー':'纪录片','ドラマ':'剧情','コスプレ':'角色扮演','インタビュー':'访谈',
    'メイド':'女仆','ナース':'护士','アイドル':'偶像','モデル':'模特','デビュー':'出道作品',
    'サンプル':'样片','総集編':'精选合集','ベスト':'精选作品','オムニバス':'合集',
    '制服':'制服','水着':'泳装','着物':'和服','浴衣':'浴衣','眼鏡':'眼镜','メガネ':'眼镜',
    'ショートカット':'短发','ロングヘア':'长发','スポーツ':'运动','ダンス':'舞蹈',
    '人妻':'已婚女性','熟女':'成熟女性','素人':'素人','美少女':'美少女','美脚':'美腿',
}


def simplified(value: str) -> str:
    return _cc.convert(value or '')


def match_key(value: str) -> str:
    return re.sub(r'[\W_]+','',simplified(unicodedata.normalize('NFKC',value))).casefold()


def fuzzy_score(query: str, candidate: str) -> float:
    left,right = match_key(query),match_key(candidate)
    if not left or not right:
        return 0
    if left == right:
        return 1.0
    if left in right or right in left:
        return 0.75 + 0.2 * min(len(left),len(right)) / max(len(left),len(right))
    return SequenceMatcher(None,left,right).ratio()


def has_kana(value: str) -> bool:
    return bool(re.search(r'[\u3040-\u30ff]',value))


def local_genre(value: str) -> tuple[str, bool]:
    if value in GLOSSARY:
        return GLOSSARY[value], True
    text = simplified(value)
    if text in GLOSSARY:
        return GLOSSARY[text], True
    pending = has_kana(text) or bool(re.search(r'[a-zA-Z]{3,}',text))
    return text, not pending


def seed_for(value: str) -> dict | None:
    key=match_key(value)
    return next((item for item in SEED_ACTORS if any(match_key(alias)==key for alias in item['aliases'])),None)


def clean_actor_name(value: str) -> str:
    return re.sub(r'\s*[(（][^()（）]*(?:女優|女优|演员|演員|俳優|男優|アイドル|モデル)[^()（）]*[)）]$','',value).strip()


class LanguageError(RuntimeError):
    pass


class ActorResolver:
    def __init__(self,db,settings):
        self.db,self.settings = db,settings

    def suggest(self,query: str,online: bool=False) -> dict:
        candidates = self.db.actor_suggestions(query)
        for item in SEED_ACTORS:
            score=max(fuzzy_score(query,alias) for alias in item['aliases'])
            if score >= 0.45:
                candidates.append({**item,'actor_id':None,'score':score,'origin':'常用别名'})
        warning = ''
        if online and self.settings.online_name_lookup:
            cached = self.db.name_cache(query)
            if cached:
                candidates.extend(cached)
            else:
                try:
                    remote = self._wikidata(query)
                    self.db.save_name_cache(query,remote)
                    candidates.extend(remote)
                except LanguageError as error:
                    warning = str(error)
        grouped = {}
        for candidate in candidates:
            key=match_key(candidate.get('name_ja') or candidate.get('name_zh') or candidate.get('name',''))
            if not key:
                continue
            previous=grouped.get(key)
            if previous is None:
                aliases={match_key(value) for value in candidate.get('aliases',[]) if value}
                previous=next((item for item in grouped.values() if aliases.intersection(match_key(value) for value in item.get('aliases',[]))
                    and not (item.get('actor_id') and candidate.get('actor_id') and item['actor_id']!=candidate['actor_id'])),None)
            if previous:
                previous['aliases']=list(dict.fromkeys(previous['aliases']+candidate.get('aliases',[])))
                previous['score']=max(previous['score'],candidate['score'])
                if candidate.get('actor_id'):
                    previous['actor_id']=candidate['actor_id']; previous['origin']='本地演员'
                for field in ['name_zh','name_ja']:
                    previous[field]=previous.get(field) or candidate.get(field,'')
            else:
                grouped[key]=dict(candidate)
        items=sorted(grouped.values(),key=lambda item:(-item['score'],not bool(item.get('actor_id')),item.get('name_zh','')))
        return {'items':items[:10],'warning':warning}

    def _wikidata(self,query: str) -> list[dict]:
        try:
            from .managed_session import ManagedSession
            from .metadata import MetadataError
            with ManagedSession(proxy=self.settings.proxy,timeout=4) as session:
                try:
                    page_response=session.get('https://zh.wikipedia.org/w/api.php',params={
                        'action':'query','titles':query,'prop':'langlinks|categories','lllang':'ja','cllimit':50,
                        'redirects':1,'converttitles':1,'format':'json'},timeout=4)
                    if page_response.status_code==200:
                        for page in page_response.json().get('query',{}).get('pages',{}).values():
                            native=next((item.get('*','') for item in page.get('langlinks',[]) if item.get('lang')=='ja'),'')
                            actor_page=any(re.search(r'女优|女優|演员|演員|男優|俳優|藝人|艺人|模特',category.get('title','')) for category in page.get('categories',[]))
                            if native and actor_page and 'missing' not in page:
                                native=clean_actor_name(native)
                                zh=simplified(clean_actor_name(page.get('title','')))
                                return [{'name_zh':zh,'name_ja':native,'aliases':list(dict.fromkeys([query,zh,page['title'],native])),
                                         'actor_id':None,'score':1.0,'origin':'跨语言资料'}]
                except (requests.RequestsError,MetadataError,ValueError,TypeError,KeyError):
                    pass
                response=session.get('https://www.wikidata.org/w/api.php',params={
                    'action':'wbsearchentities','search':query,'language':'ja' if has_kana(query) else 'zh',
                    'uselang':'zh','type':'item','limit':6,'format':'json'},timeout=4)
                if response.status_code != 200:
                    raise LanguageError(f'在线姓名资料暂时不可用（HTTP {response.status_code}），仍可选择本地候选或按原名建立档案')
                search=response.json().get('search',[])
                ids=[item['id'] for item in search if re.search(r'actor|actress|idol|model|女優|女优|演员|演員|模特|藝人|艺人|俳優',item.get('description',''),re.I)]
                if not ids:
                    return []
                response=session.get('https://www.wikidata.org/w/api.php',params={
                    'action':'wbgetentities','ids':'|'.join(ids),'props':'labels|aliases','languages':'zh|zh-cn|zh-tw|ja','format':'json'},timeout=4)
                if response.status_code != 200:
                    raise LanguageError('跨语言姓名资料读取失败，可稍后重试')
                entities=response.json().get('entities',{})
            items=[]
            for entity in entities.values():
                labels=entity.get('labels',{})
                ja=labels.get('ja',{}).get('value','')
                zh=next((labels[lang]['value'] for lang in ['zh-cn','zh','zh-tw'] if lang in labels),'')
                aliases=list(dict.fromkeys([label['value'] for label in labels.values()]+[
                    alias['value'] for group in entity.get('aliases',{}).values() for alias in group]))
                if not ja or not aliases:
                    continue
                score=max(fuzzy_score(query,alias) for alias in aliases)
                if score >= 0.35:
                    items.append({'name_zh':simplified(zh),'name_ja':ja,'aliases':aliases,'actor_id':None,'score':score,'origin':'跨语言资料'})
            return items
        except (requests.RequestsError,MetadataError,ValueError,KeyError,TypeError) as error:
            raise LanguageError('在线姓名匹配连接失败，仍可使用本地候选或按原名建立档案') from error


class Translator:
    def __init__(self,db,settings,cancelled: Event | None=None):
        self.db,self.settings=db,settings
        self.cancelled=cancelled or Event()
        self.local=local(); self.lock=Lock(); self.sessions=[]; self.next_request=0.0
        self.unavailable=Event(); self.failure_reason=''
        self.batch_supported=True

    @property
    def enabled(self):
        return self.settings.translation_provider != 'off'

    def _session(self):
        if not hasattr(self.local,'session'):
            from urllib.parse import urlsplit
            if self.settings.translation_provider=='bing' or urlsplit(self.settings.translation_url).hostname not in {'localhost','127.0.0.1','::1'}:
                from .managed_session import ManagedSession
                self.local.session=ManagedSession(proxy=self.settings.proxy,cancel=self.cancelled)
            else:
                self.local.session=requests.Session(impersonate='chrome120',proxy=self.settings.proxy or None,
                    trust_env=not bool(self.settings.proxy),use_thread_local_curl=False)
            with self.lock: self.sessions.append(self.local.session)
        return self.local.session

    def cache_key(self):
        provider=self.settings.translation_provider
        if provider=='ollama':return provider+':'+self.settings.translation_url+':'+self.settings.translation_model
        return provider+(':'+self.settings.translation_url if provider=='libretranslate' else '')

    def translate(self,text: str,target: str,code='') -> tuple[str,str]:
        if self.cancelled.is_set():
            raise LanguageError('翻译任务已取消')
        provider=self.settings.translation_provider
        cache_key=self.cache_key()
        if provider=='ollama':
            from .translation_glossary import cache_key as glossary_key,instruction,matching
            terms=matching(self.db,text,target,code)
            cache_key=glossary_key(cache_key,terms)
        cached=self.db.translation_cache(text,target,cache_key)
        if cached:
            return cached['translated'],cached['detected']
        if not self.enabled:
            raise LanguageError('在线翻译已关闭，可在设置中启用或手动校对标题')
        if self.unavailable.is_set():
            raise LanguageError(self.failure_reason)
        with self.lock:
            wait=max(0,self.next_request-time.monotonic())
            self.next_request=max(self.next_request,time.monotonic())+self.settings.translation_interval
        if self.cancelled.wait(wait):
            raise LanguageError('翻译任务已取消')
        try:
            if len(text)>(4000 if provider=='ollama' else 950):
                length=3500 if provider=='ollama' else 900
                parts=[self.translate(text[index:index+length],target,code) for index in range(0,len(text),length)]
                result,detected=''.join(part[0] for part in parts),parts[0][1]
            elif provider=='ollama':
                from .local_translation import translate_local
                result=translate_local(text,target,self.settings.translation_url,self.settings.translation_model,self.settings.translation_timeout,context=instruction(terms))
                detected='ja' if has_kana(text) else 'zh' if re.search('[一-鿿]',text) else 'en'
            elif provider=='bing':
                result,detected=self._bing(text,target)
            else:
                result,detected=self._libre(text,target)
            if not result.strip():
                raise LanguageError('翻译服务返回了空结果')
            result=simplified(result) if target=='zh' else result
            self.db.save_translation_cache(text,target,cache_key,result,detected)
            return result,detected
        except (requests.RequestsError,httpx.HTTPError,OSError,ValueError,KeyError,IndexError,TypeError) as error:
            raise LanguageError('翻译服务连接或响应异常，原文已保留，可重新补全中文') from error

    def _check(self,response):
        if response.status_code != 200:
            message=f'翻译服务返回 HTTP {response.status_code}，原文已保留'
            if response.status_code in {403,429}:
                self.failure_reason=message+'；本次暂停后续在线翻译，可稍后重试或切换本地 LibreTranslate'
                self.unavailable.set()
            raise LanguageError(self.failure_reason or message)

    def _bing(self,text,target):
        session=self._session()
        if not hasattr(self.local,'bing_tokens') or time.monotonic()-self.local.bing_tokens[3]>600:
            response=session.get('https://www.bing.com/translator',timeout=12)
            self._check(response)
            pair=re.search(r'params_AbusePreventionHelper\s*=\s*\[\s*(\d+)\s*,\s*"([^"\n]+)"',response.text)
            ig=re.search(r'IG:"([^"]+)"',response.text) or re.search(r'"IG"\s*:\s*"([^"]+)"',response.text)
            if not pair or not ig:
                self.failure_reason='无法初始化翻译会话，原文已保留；可稍后重试或切换本地 LibreTranslate'
                self.unavailable.set(); raise LanguageError(self.failure_reason)
            self.local.bing_tokens=(pair[1],pair[2],ig[1],time.monotonic())
        key,token,ig,_=self.local.bing_tokens
        response=session.post('https://www.bing.com/ttranslatev3',params={'isVertical':'1','IG':ig,'IID':'translator.5028'},
            data={'fromLang':'auto-detect','to':'zh-Hans' if target=='zh' else 'ja','text':text,'key':key,'token':token},timeout=12)
        self._check(response)
        data=response.json()
        if not isinstance(data,list) or not data:
            if isinstance(data,dict) and data.get('statusCode') in {403,429}:
                self.failure_reason='翻译服务暂时限流，原文已保留；稍后可重新补全中文'; self.unavailable.set()
            raise LanguageError(self.failure_reason or '翻译服务未返回有效译文，原文已保留')
        return data[0]['translations'][0]['text'],data[0].get('detectedLanguage',{}).get('language','')

    def _libre(self,text,target):
        payload={'q':text,'source':'auto','target':target,'format':'text'}
        if self.settings.translation_api_key:
            payload['api_key']=self.settings.translation_api_key
        response=self._session().post(self.settings.translation_url,json=payload,timeout=20)
        self._check(response); data=response.json()
        if data.get('error'):
            raise LanguageError('LibreTranslate 未能完成翻译，请检查语言模型和服务配置')
        return data['translatedText'],data.get('detectedLanguage',{}).get('language','')

    def bilingual(self,code: str,title: str) -> tuple[str,str]:
        text=re.sub(r'^\s*'+re.escape(code)+r'\s*','',title,flags=re.I).strip() or title
        zh,detected=self.translate(text,'zh',code) if self.settings.translation_provider=='ollama' else self.translate(text,'zh')
        if detected.lower().startswith('ja') or (not detected and has_kana(text)):
            ja=text
        else:
            ja,_=self.translate(text,'ja',code) if self.settings.translation_provider=='ollama' else self.translate(text,'ja')
        def prefix(value):
            return value if value.upper().startswith(code.upper()) else code+' '+value
        return prefix(zh),prefix(ja)

    def bilingual_many(self,items: list[dict]) -> dict[str,tuple[str,str]]:
        results={}; pending=[]
        provider=self.settings.translation_provider
        cache_key=self.cache_key()
        def prefix(code,value): return value if value.upper().startswith(code.upper()) else code+' '+value
        for item in items:
            text=re.sub(r'^\s*'+re.escape(item['code'])+r'\s*','',item['title'],flags=re.I).strip() or item['title']
            if self.settings.translation_provider=='ollama':
                from .translation_glossary import cache_key as glossary_key,matching
                key=glossary_key(cache_key,matching(self.db,text,'zh',item['code']))
            else:key=cache_key
            cached=self.db.translation_cache(text,'zh',key)
            if has_kana(text) and cached:
                results[item['code']]=(prefix(item['code'],cached['translated']),prefix(item['code'],text))
            elif key!=cache_key:
                results[item['code']]=self.bilingual(item['code'],item['title'])
            elif has_kana(text) and len(text.encode('utf-16-le'))//2<750 and self.batch_supported:
                pending.append((item,text))
            else:
                results[item['code']]=self.bilingual(item['code'],item['title'])
        while pending:
            batch=[]; size=0
            while pending and len(batch)<self.settings.translation_batch_size:
                item,text=pending[0]; length=len(text.encode('utf-16-le'))//2+18
                if batch and size+length>850: break
                batch.append(pending.pop(0)); size+=length
            if len(batch)==1 or not self.batch_supported:
                for item,_ in batch: results[item['code']]=self.bilingual(item['code'],item['title'])
                continue
            block='\n\n'.join(f'[YK{index:04d}] {text}' for index,(_,text) in enumerate(batch))
            translated,_=self.translate(block,'zh')
            markers=list(re.finditer(r'\[YK(\d{4})\]',translated,re.I))
            valid=len(markers)==len(batch) and [int(marker[1]) for marker in markers]==list(range(len(batch)))
            pieces=[translated[marker.end():markers[index+1].start() if index+1<len(markers) else len(translated)].strip()
                    for index,marker in enumerate(markers)] if valid else []
            if not valid or any(not piece for piece in pieces):
                self.batch_supported=False
                for item,_ in batch: results[item['code']]=self.bilingual(item['code'],item['title'])
                continue
            for (item,text),piece in zip(batch,pieces):
                piece=simplified(piece)
                self.db.save_translation_cache(text,'zh',cache_key,piece,'ja')
                results[item['code']]=(prefix(item['code'],piece),prefix(item['code'],text))
        return results

    def close(self):
        for session in self.sessions: session.close()
