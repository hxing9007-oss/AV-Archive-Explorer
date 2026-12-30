"""按公开艺名查询百科职业资料，复用已验证的头像与许可解析。"""
from urllib.parse import quote, urljoin, urlsplit, unquote
import re
from bs4 import BeautifulSoup
from .base import ActorCredit, SourceError, document
from ..language import match_key, has_kana, clean_actor_name
from ..actor_avatars import wikipedia_portrait, wikimedia_original
from ..studio_common import StudioError


def occupational_links(raw,url,names):
    """Follow published occupation-qualified links, never guess a page suffix.

    Hatnotes/disambiguation pages often point an ASCII stage name at a shop or
    singer first. The target must keep the exact name and declare the profession.
    The linked article still goes through full name/profession verification.
    """
    soup=document(raw);keys={match_key(n) for n in names if n};result=[]
    for a in soup.select('.hatnote a[href],.dablink a[href],.mw-disambig a[href],.mw-parser-output li a[href]'):
        target=urljoin(url,a['href']);parts=urlsplit(target)
        if parts.hostname!=urlsplit(url).hostname or not parts.path.startswith('/wiki/'):continue
        title=unquote(parts.path[6:]).replace('_',' ')
        if not re.search(r'[（(](?:AV女優|女优|女優|演員|演员|pornographic actress|adult film actress)[)）]$',title,re.I):continue
        if match_key(clean_actor_name(title)) not in keys:continue
        if target not in result:result.append(target)
    return result[:3]


def published_aliases(raw):
    """Only explicitly labelled professional aliases in the verified infobox."""
    soup=document(raw);aliases=[]
    for row in soup.select('.infobox tr'):
        label=row.find('th',recursive=False);value=row.find('td',recursive=False)
        if not label or not value or label.get_text('',strip=True).strip(':： ') not in {'別名','别名','別名義','旧名','舊名','曾用名','艺名','藝名','Other names'}:continue
        for note in value.select('sup,.reference'):note.decompose()
        for br in value.select('br'):br.replace_with('\n')
        text=re.sub(r'[（(](?:旧名|舊名|旧芸名|原名|旧名義|formerly)[)）]','',value.get_text(' ',strip=False),flags=re.I)
        for name in re.split(r'[\n、,，;/／]+',text):
            name=re.sub(r'\s+',' ',name).strip(' ・·')
            if name and len(name)<=100 and name not in aliases:aliases.append(name)
    return aliases[:10]


def actor_page(raw, url, names):
    soup=document(raw)
    heading=soup.select_one('#firstHeading')
    title=clean_actor_name(heading.get_text(' ',strip=True)) if heading else ''
    if not title or match_key(title) not in {match_key(n) for n in names}:
        raise SourceError('actor_not_found','百科页面与输入艺名不一致，未合并同名人物')
    paragraphs=soup.select('.mw-parser-output > p,.mw-parser-output > section > p')
    lead=''.join(p.get_text('',strip=True) for p in paragraphs[:8])[:10000]
    if not re.search(r'AV\s*女[優优]|成人(?:影|片)|pornographic actress|adult[- ]film actress',lead,re.I):
        raise SourceError('actor_not_found','百科页面无法确认是目标演员的公开职业资料')
    links=[]
    for a in soup.select('a.interlanguage-link-target[href],link[rel="alternate"][hreflang][href]'):
        target=urljoin(url,a['href']);host=urlsplit(target).hostname
        if host in {'ja.wikipedia.org','zh.wikipedia.org','en.wikipedia.org'} and urlsplit(target).path.startswith('/wiki/'):
            alias=clean_actor_name(unquote(urlsplit(target).path[6:]).replace('_',' '))
            if alias and len(alias)<=100:links.append((target,alias))
    return title,links


class Wikipedia:
    key='wikipedia';capabilities={'actor'}
    def __init__(self,options,client):
        self.base=options.get('base_url','https://ja.wikipedia.org');self.client=client
        self.names=options.get('_actor_names',[])
    def check_url(self):return self.base+'/wiki/Wikipedia:About'
    def actor_search(self,query,page=1):
        if page>1:return {'actors':[],'has_more':False}
        names=list(dict.fromkeys([query,*self.names]))[:5]
        candidates=[]
        for name in names[:3]:
            language='ja' if has_kana(name) else ('en' if re.fullmatch(r'[A-Za-z .-]+',name) else 'zh')
            candidates.append(('https://'+language+'.wikipedia.org/wiki/'+quote(name,safe=''),names))
        # 汉字日文艺名常与中文完全一致；中文页不存在时再检查日文文章。
        if not has_kana(query):candidates.append(('https://ja.wikipedia.org/wiki/'+quote(query,safe=''),names))
        errors=[];failures=[];visited=set()
        while candidates and len(visited)<8:
            url,expected=candidates.pop(0)
            if url in visited:continue
            visited.add(url)
            try:
                raw,_,final=self.client.get(url)
                try:title,links=actor_page(raw,final,expected)
                except SourceError as error:
                    if error.kind=='actor_not_found':
                        discovered=occupational_links(raw,final,expected)
                        candidates=[(u,expected) for u in discovered if u not in visited]+candidates
                        if any(u not in visited for u in discovered):continue
                    raise
                # 仅沿页面实际公布的跨语言链接识别中文/日文艺名。
                aliases=list(dict.fromkeys([title,query,*published_aliases(raw),*[name for _,name in links]]))
                preferred=next(((u,n) for u,n in links if urlsplit(u).hostname=='ja.wikipedia.org'),None)
                if preferred and preferred[0] not in visited:
                    try:
                        native,_,native_url=self.client.get(preferred[0])
                        native_title,native_links=actor_page(native,native_url,[preferred[1]])
                        raw,final,title=native,native_url,native_title
                        aliases=list(dict.fromkeys([*aliases,title,*published_aliases(raw),*[n for _,n in native_links]]))
                        links=[*links,*native_links]
                    except SourceError as error:errors.append(str(error))
                # A real interlanguage link can supply the source's Chinese stage
                # name. Do not infer it from a translation or a work's title.
                chinese=next(((u,n) for u,n in links if urlsplit(u).hostname=='zh.wikipedia.org'),None)
                if chinese and urlsplit(final).hostname!='zh.wikipedia.org':
                    try:
                        translated,_,translated_url=self.client.get(chinese[0])
                        translated_title,translated_links=actor_page(translated,translated_url,[chinese[1]])
                        aliases=list(dict.fromkeys([*aliases,translated_title,*published_aliases(translated),*[n for _,n in translated_links]]))
                    except SourceError as error:errors.append('跨语言别名暂未补齐：'+str(error))
                image='';attribution='';credit='';license=''
                try:
                    portrait=wikipedia_portrait(raw,final,aliases)
                    file_raw,_,file_url=self.client.get(portrait['attribution_url'])
                    original=wikimedia_original(file_raw,file_url)
                    image=original['image_url'];attribution=file_url;credit=original['credit'];license=original['license']
                except (SourceError,StudioError) as error:errors.append('职业资料已找到，头像暂未获取：'+str(error))
                actor=ActorCredit(name=title,aliases=aliases,avatar_url=image,profile_url=final,external_id=final,source=self.key,
                    avatar_attribution_url=attribution,avatar_credit=credit,avatar_license=license)
                return {'actors':[actor],'has_more':False,'warnings':errors}
            except SourceError as error:
                errors.append(str(error));failures.append(error)
                if error.kind in {'restricted','rate_limited','network_error','timeout'}:
                    candidates=[r for r in candidates if urlsplit(r[0]).hostname!=urlsplit(url).hostname]
        failure=next((e for e in failures if e.kind not in {'not_found','actor_not_found','mismatch'}),None)
        raise SourceError(failure.kind if failure else 'actor_not_found',
                          '；'.join(dict.fromkeys(errors)) or '没有找到该艺名的公开百科职业资料',failure.status if failure else None)
