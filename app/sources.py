from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from .models import Listing, Profile, Work,LookupResult,category_flags
from .code_aliases import canonical


class CrawlError(RuntimeError):
    pass


class ChallengeError(CrawlError):
    pass


class HTTPStatusError(CrawlError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class Cancelled(CrawlError):
    pass


def http_url(value: str, base: str) -> str:
    url = urljoin(base, value or '')
    return url if urlsplit(url).scheme in {'http', 'https'} else ''


def name_key(value: str) -> str:
    return re.sub(r'[\s・·]', '', unicodedata.normalize('NFKC', value)).casefold()


def extract_code(*values: str) -> str:
    for value in values:
        value = unquote(value or '').strip()
        match = re.search(r'(?<![a-z0-9])FC2[-_ ]?(?:PPV[-_ ]?)?(\d{5,10})(?!\d)', value, re.I)
        if match:
            return 'FC2-PPV-' + match[1]
        match = re.search(r'(?<![a-z0-9])((?=[a-z0-9]*[a-z])[a-z0-9]{2,20})[-_ ](\d{2,10})(?!\d)', value, re.I)
        if match:
            return canonical(match[1].upper() + '-' + match[2])
        match = re.search(r'(?<!\d)(\d{6})[-_](\d{2,4})(?!\d)', value)
        if match:
            return match[1] + '-' + match[2]
        if re.fullmatch(r'[a-z]{2,12}\d{2,10}', value, re.I):
            return canonical(value)
    return ''


def normalize_code(value: str) -> str:
    value=canonical(value)
    if re.fullmatch(r'HEYZO[-_ ]?\d{1,4}',value):return 'HEYZO-'+re.sub(r'\D','',value).zfill(4)
    tokyo=re.fullmatch(r'([NK])[-_ ]?(\d{3,5})',value)
    if tokyo:return tokyo[1]+'-'+tokyo[2]
    if not re.fullmatch(r'[A-Z0-9_\s-]{3,50}',value):
        raise ValueError('请输入完整作品编号，例如 ABC-123')
    code=extract_code(value)
    if '-' not in code:
        match=re.fullmatch(r'([A-Z]{2,15})(\d{2,10})',code)
        if match: code=match[1]+'-'+match[2]
    if not code or not re.fullmatch(r'[A-Z0-9]+(?:-[A-Z0-9]+)+',code):
        raise ValueError('无法识别作品编号，请使用原站编号并保留连接号')
    return code


def cast_profiles(scope,url: str,source: str) -> list[Profile]:
    found={}
    route=r'/star/[^/]+/?$' if source=='javbus' else r'/actors/[^/]+/?$'
    selector='a[href*="/star/"]' if source=='javbus' else 'a[href*="/actors/"]'
    for anchor in scope.select(selector):
        target=http_url(anchor.get('href',''),url)
        if urlsplit(target).hostname!=urlsplit(url).hostname or not re.search(route,urlsplit(target).path): continue
        name=anchor.get_text('\n',strip=True).split('\n')[0] or anchor.get('title','')
        if not name: continue
        # JavDB 会在演员链接后标注性别；明确为男性的链接不加入女优候选。
        sibling=anchor.next_sibling
        male=False
        for _ in range(4):
            if sibling is None or getattr(sibling,'name',None)=='a': break
            text=sibling.get_text(' ',strip=True) if hasattr(sibling,'get_text') else str(sibling)
            classes=sibling.get('class',[]) if hasattr(sibling,'get') else []
            if '♂' in text or ('male' in classes and 'female' not in classes): male=True; break
            if '♀' in text: break
            sibling=sibling.next_sibling
        if not male: found[target]=Profile(name,target,source)
    return list(found.values())


def cast_count(scope,url: str,source: str) -> int | None:
    route=r'/(?:uncensored/)?star/[^/]+/?$' if source=='javbus' else r'/actors/[^/]+/?$'
    identities=set()
    for anchor in scope.select('a[href]'):
        target=urlsplit(http_url(anchor['href'],url))
        if target.hostname==urlsplit(url).hostname and re.search(route,target.path):
            identities.add(target.path.rstrip('/'))
    return len(identities) if identities else None


def date_value(value: str) -> str:
    match = re.search(r'((?:19|20)\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})', value or '')
    if not match:
        return ''
    from datetime import date
    try:
        return date(*map(int, match.groups())).isoformat()
    except ValueError:
        return ''


def image_url(node, base: str) -> str:
    if node is None:
        return ''
    raw = node.get('data-src') or node.get('data-original') or node.get('src', '')
    if not raw or raw.startswith('data:'):
        srcset = node.get('data-srcset') or node.get('srcset', '')
        raw = srcset.split(',')[-1].strip().split(' ')[0] if srcset else ''
    return http_url(raw, base) if raw and not raw.startswith('data:') else ''


def is_empty(soup) -> bool:
    text = soup.get_text(' ', strip=True)
    return bool(re.search(r'没有找到|沒有找到|沒有搜尋到|没有搜索到|無搜尋結果|无搜索结果|(?:暫無|暂无)(?:資料|资料|作品|影片|記錄|记录|結果|结果)|no (?:results|movies|videos|records)|no matching', text, re.I))


def next_page(soup, url: str, page: int, source: str) -> tuple[str | None, int]:
    def page_number(link: str) -> int:
        if source == 'javbus':
            match = re.search(r'/star/[^/]+/(\d+)/?$', urlsplit(link).path)
            return int(match[1]) if match else 1
        try:
            return int(parse_qs(urlsplit(link).query).get('page', ['1'])[0])
        except ValueError:
            return 0

    candidates = []
    total = page
    for anchor in soup.select('.pagination a[href], #next[href], a[rel="next"][href], a.pagination-next[href]'):
        if anchor.get('aria-disabled') == 'true' or 'disabled' in (anchor.get('class') or []) or (anchor.parent and 'disabled' in (anchor.parent.get('class') or [])):
            continue
        href = http_url(anchor['href'], url)
        if not href or anchor['href'].startswith(('#', 'javascript:')) or urlsplit(href).hostname != urlsplit(url).hostname:
            continue
        number = page_number(href)
        total = max(total, number)
        if number > page:
            label = anchor.get('aria-label', '') + ' ' + anchor.get_text(' ', strip=True)
            explicit = anchor.get('id') == 'next' or 'next' in anchor.get('rel', []) or 'pagination-next' in (anchor.get('class') or []) or bool(re.search('next|下一|下頁|下页', label, re.I))
            candidates.append((not explicit, number, href))
    if not candidates:
        return None, total
    candidates.sort()
    _, number, href = candidates[0]
    if number != page + 1:
        raise CrawlError('分页不连续，未将该页当作最后一页；请重试')
    return href, total


def select_profiles(profiles: list[Profile], name: str) -> list[Profile]:
    unique = {profile.url: profile for profile in profiles}
    profiles = list(unique.values())
    exact = []
    for profile in profiles:
        aliases = re.split(r'[()（）,，/、\n]', profile.name)
        if any(name_key(alias) == name_key(name) for alias in aliases):
            exact.append(profile)
    if exact:
        return exact
    if len(profiles) == 1:
        return profiles
    if profiles:
        raise CrawlError('演员搜索有多个候选，请使用网站上的完整姓名：' + '、'.join(p.name for p in profiles[:8]))
    raise CrawlError('未找到演员主页，请使用原站姓名或在演员资料中绑定主页地址')


class JavBus:
    key = 'javbus'

    def __init__(self, base: str, client):
        self.base = base.rstrip('/')
        self.client = client

    def resolve(self, name: str) -> list[Profile]:
        try:
            html, url = self.client.fetch(self.base + '/searchstar/' + quote(name, safe=''))
        except HTTPStatusError as error:
            if error.status_code == 404:
                raise CrawlError(f'JavBus 未搜索到姓名“{name}”（HTTP 404）；中文译名可能与原站日文名不同，请使用原站姓名或绑定演员主页') from error
            raise
        return self.parse_profiles(html, url, name)

    @classmethod
    def parse_profiles(cls, html: str, url: str, name: str) -> list[Profile]:
        soup = BeautifulSoup(html, 'html.parser')
        profiles = []
        if re.search(r'/star/[^/]+/?$', urlsplit(url).path):
            return [Profile(name, url, cls.key)]
        for anchor in soup.select('a.avatar-box[href], a[href*="/star/"]'):
            href = http_url(anchor['href'], url)
            if not re.search(r'/(?:uncensored/)?star/[^/]+/?$', urlsplit(href).path):
                continue
            label = anchor.select_one('.photo-info span') or anchor.select_one('.actor-name') or anchor.select_one('.photo-info')
            text = label.get_text('\n', strip=True).split('\n')[0] if label else anchor.get_text('\n', strip=True).split('\n')[0]
            text = text or anchor.get('title', '')
            if text and urlsplit(href).hostname == urlsplit(url).hostname:
                profiles.append(Profile(text, href, cls.key))
        return select_profiles(profiles, name)

    @staticmethod
    def first_page(url: str) -> str:
        return re.sub(r'(/star/[^/?#]+)(?:/\d+)?/?(?:\?.*)?$', r'\1/1', url)

    def listing(self, url: str, page: int) -> Listing:
        html, final = self.client.fetch(url)
        return self.parse_listing(html, final, page)

    @classmethod
    def parse_listing(cls, html: str, url: str, page: int) -> Listing:
        soup = BeautifulSoup(html, 'html.parser')
        works = {}
        for anchor in soup.select('a.movie-box[href]'):
            photo = anchor.select_one('img')
            info = anchor.select_one('.photo-info')
            dates = [node.get_text(' ', strip=True) for node in anchor.select('date')]
            code = extract_code(*(dates[:1]), urlsplit(anchor['href']).path.rsplit('/', 1)[-1])
            if not code:
                raise CrawlError('列表出现无法识别编号的作品，未跳过该作品；请检查站点结构')
            title_node = info.select_one('span') if info else None
            if title_node:
                title_node = BeautifulSoup(str(title_node), 'html.parser')
                for node in title_node.select('date,br'):
                    node.decompose()
                title = title_node.get_text(' ', strip=True)
            else:
                title = ''
            title = title or (photo.get('title') or photo.get('alt', '') if photo else '') or code
            href = http_url(anchor['href'], url)
            if urlsplit(href).hostname != urlsplit(url).hostname:
                raise CrawlError('作品链接跳转到非资料源域名，已停止解析')
            works[code] = Work(code, title, image_url(photo, url), href, cls.key,
                               next((date_value(value) for value in dates if date_value(value)), ''))
        if not works and not is_empty(soup):
            raise CrawlError('JavBus 列表结构无法识别，未标记为完整扫描')
        following, total = next_page(soup, url, page, cls.key)
        return Listing(list(works.values()), following, total)

    def detail(self, work: Work) -> Work:
        html, url = self.client.fetch(work.detail_url)
        return self.parse_detail(html, url, work)

    def lookup(self,code: str) -> LookupResult:
        url=self.base+'/'+quote(code,safe='-')
        try:
            html,final=self.client.fetch(url)
        except HTTPStatusError as error:
            if error.status_code!=404: raise
            html,final=self.client.fetch(self.base+'/search/'+quote(code,safe='-'))
            listing=self.parse_listing(html,final,1)
            match=next((work for work in listing.works if work.code==code),None)
            if not match: raise CrawlError('JavBus 没有找到编号完全匹配的作品')
            html,final=self.client.fetch(match.detail_url)
        return self.parse_lookup(html,final,code)

    @classmethod
    def parse_lookup(cls,html: str,url: str,code: str) -> LookupResult:
        work=cls.parse_detail(html,url,Work(code,code,'',url,source=cls.key))
        scope=BeautifulSoup(html,'html.parser').select_one('.info')
        actors=cast_profiles(scope,url,cls.key) if scope else []
        if not actors: raise CrawlError('JavBus 该作品详情未列出可识别的女优主页')
        return LookupResult(work,actors)

    @staticmethod
    def parse_detail(html: str, url: str, work: Work) -> Work:
        soup = BeautifulSoup(html, 'html.parser')
        info = soup.select_one('.info')
        if info is None:
            raise CrawlError(f'{work.code}：JavBus 详情信息区缺失')
        fields = {}
        for node in info.select('p'):
            label = node.select_one('.header')
            if label:
                key = re.sub(r'[:：\s]', '', label.get_text(' ', strip=True))
                fields[key] = node.get_text(' ', strip=True).replace(label.get_text(' ', strip=True), '', 1).strip()
        detail_code = extract_code(fields.get('識別碼', ''), fields.get('识别码', ''))
        if detail_code != work.code:
            raise CrawlError(f'{work.code}：详情编号不匹配，未标记详情完成')
        genres = list(dict.fromkeys(a.get_text(' ', strip=True) for a in info.select('a[href*="/genre/"]') if a.get_text(strip=True)))
        studio = info.select_one('a[href*="/studio/"]')
        series = info.select_one('a[href*="/series/"]')
        big = soup.select_one('a.bigImage[href]')
        title_node = soup.select_one('.container h3, h3')
        cover = big.select_one('img') if big else None
        return replace(work, title=title_node.get_text(' ', strip=True) if title_node else work.title,
                       cover_url=work.cover_url or image_url(cover,url),
                       release_date=date_value(fields.get('發行日期', '') or fields.get('发行日期', '')) or work.release_date,
                       duration=fields.get('長度', '') or fields.get('长度', '') or work.duration,
                       large_cover_url=http_url(big['href'], url) if big else image_url(cover, url),
                       series=series.get_text(' ', strip=True) if series else fields.get('系列', ''),
                       studio=studio.get_text(' ', strip=True) if studio else fields.get('製作商', '') or fields.get('制作商', ''),
                       genres=genres, detail_complete=True,cast_count=cast_count(info,url,'javbus'),
                       director=fields.get('導演','') or fields.get('导演',''),
                       publisher=fields.get('發行商','') or fields.get('发行商',''),
                       performers=list(dict.fromkeys(a.get_text(' ',strip=True) for a in info.select('a[href*="/star/"]') if a.get_text(strip=True))),
                       description=(soup.select_one('[itemprop="description"], .movie-description, #description').get_text(' ',strip=True) if soup.select_one('[itemprop="description"], .movie-description, #description') else ''),
                       has_solo_tag=category_flags(genres)[0],has_compilation_tag=category_flags(genres)[1])


class JavDB:
    key = 'javdb'

    def __init__(self, base: str, client):
        self.base = base.rstrip('/')
        self.client = client

    def resolve(self, name: str) -> list[Profile]:
        html, url = self.client.fetch(self.base + '/search?' + urlencode({'q': name, 'f': 'actor'}))
        return self.parse_profiles(html, url, name)

    @classmethod
    def parse_profiles(cls, html: str, url: str, name: str) -> list[Profile]:
        soup = BeautifulSoup(html, 'html.parser')
        if re.search(r'/actors/[^/]+/?$', urlsplit(url).path):
            return [Profile(name, url, cls.key)]
        profiles = []
        for anchor in soup.select('a[href*="/actors/"]'):
            href = http_url(anchor['href'], url)
            if not re.search(r'/actors/[^/]+/?$', urlsplit(href).path) or urlsplit(href).hostname != urlsplit(url).hostname:
                continue
            label = anchor.select_one('.actor-name, .name, strong')
            text = label.get_text(' ', strip=True) if label else anchor.get_text(' ', strip=True)
            image = anchor.select_one('img')
            text = text or (image.get('alt', '') if image else '')
            if text:
                profiles.append(Profile(text, href, cls.key))
        return select_profiles(profiles, name)

    @staticmethod
    def first_page(url: str) -> str:
        from urllib.parse import urlunsplit
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True)
        query['page'] = ['1']
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), ''))

    def listing(self, url: str, page: int) -> Listing:
        html, final = self.client.fetch(url)
        return self.parse_listing(html, final, page)

    @classmethod
    def parse_listing(cls, html: str, url: str, page: int) -> Listing:
        soup = BeautifulSoup(html, 'html.parser')
        works = {}
        for card in soup.select('.movie-list .item, .movie-list .video-item'):
            anchor = card.select_one('a[href*="/v/"]')
            if not anchor:
                continue
            label = card.select_one('.video-title strong, .video-title .uid, .uid')
            title = card.select_one('.video-title')
            code = extract_code(label.get_text(' ', strip=True) if label else title.get_text(' ', strip=True) if title else '')
            if not code:
                raise CrawlError('JavDB 列表出现无法识别编号的作品，未静默跳过')
            meta = card.select_one('.meta, .video-meta')
            href = http_url(anchor['href'], url)
            if urlsplit(href).hostname != urlsplit(url).hostname:
                raise CrawlError('作品链接域名与资料源不一致')
            works[code] = Work(code, title.get_text(' ', strip=True) if title else code,
                               image_url(card.select_one('img'), url), href, cls.key,
                               date_value(meta.get_text(' ', strip=True)) if meta else '')
        if not works and not is_empty(soup):
            raise CrawlError('JavDB 列表结构无法识别，可能需要验证或登录')
        following, total = next_page(soup, url, page, cls.key)
        return Listing(list(works.values()), following, total)

    def detail(self, work: Work) -> Work:
        html, url = self.client.fetch(work.detail_url)
        return self.parse_detail(html, url, work)

    def lookup(self,code: str) -> LookupResult:
        html,url=self.client.fetch(self.base+'/search?'+urlencode({'q':code,'f':'all'}))
        if not re.search(r'/v/[^/]+/?$',urlsplit(url).path):
            listing=self.parse_listing(html,url,1)
            work=next((item for item in listing.works if item.code==code),None)
            if not work: raise CrawlError('JavDB 没有找到编号完全匹配的作品')
            html,url=self.client.fetch(work.detail_url)
        return self.parse_lookup(html,url,code)

    @classmethod
    def parse_lookup(cls,html: str,url: str,code: str) -> LookupResult:
        work=cls.parse_detail(html,url,Work(code,code,'',url,source=cls.key))
        scope=BeautifulSoup(html,'html.parser').select_one('.movie-panel-info, .video-meta-panel')
        actors=cast_profiles(scope,url,cls.key) if scope else []
        if not actors: raise CrawlError('JavDB 该作品详情未列出可识别的女优主页')
        return LookupResult(work,actors)

    @staticmethod
    def parse_detail(html: str, url: str, work: Work) -> Work:
        soup = BeautifulSoup(html, 'html.parser')
        panel = soup.select_one('.movie-panel-info, .video-meta-panel')
        if panel is None:
            raise CrawlError(f'{work.code}：JavDB 详情信息区缺失或需要登录')
        values, blocks = {}, {}
        for node in panel.select('.panel-block'):
            strong = node.select_one('strong')
            if not strong:
                continue
            key = re.sub(r'[:：\s]', '', strong.get_text(' ', strip=True))
            value = node.select_one('.value')
            blocks[key] = value or node
            values[key] = value.get_text(' ', strip=True) if value else node.get_text(' ', strip=True).replace(strong.get_text(' ', strip=True), '', 1).strip()
        code = extract_code(values.get('番號', ''), values.get('番号', ''), values.get('識別碼', ''))
        if code != work.code:
            raise CrawlError(f'{work.code}：JavDB 详情编号不匹配')
        genre_block = next((blocks[k] for k in ['類別', '类别', '類型', '类型', 'Genres'] if k in blocks), None)
        genres = [node.get_text(' ', strip=True) for node in genre_block.select('a') if node.get_text(strip=True)] if genre_block else []
        if genre_block and not genres:
            genres = [v.strip() for v in re.split('[,，、]', genre_block.get_text(' ', strip=True)) if v.strip()]
        title = soup.select_one('h2.title, h1.title, .video-title h2')
        cover = soup.select_one('img.video-cover, .video-cover img, .column-video-cover img')
        return replace(work, title=title.get_text(' ', strip=True) if title else work.title,
                       cover_url=work.cover_url or image_url(cover,url),
                       release_date=date_value(values.get('日期', '') or values.get('發行日期', '') or values.get('发行日期', '')) or work.release_date,
                       duration=values.get('時長', '') or values.get('时长', '') or work.duration,
                       studio=values.get('片商', '') or values.get('製作商', '') or values.get('制作商', ''),
                       series=values.get('系列', ''), large_cover_url=image_url(cover, url),
                       genres=list(dict.fromkeys(genres)), detail_complete=True,
                       director=values.get('導演','') or values.get('导演',''),
                       publisher=values.get('發行','') or values.get('發行商','') or values.get('发行商','') or values.get('賣家',''),
                       performers=list(dict.fromkeys(a.get_text(' ',strip=True) for a in panel.select('a[href*="/actors/"]') if a.get_text(strip=True))),
                       description=(soup.select_one('[itemprop="description"], .movie-description, .video-description').get_text(' ',strip=True) if soup.select_one('[itemprop="description"], .movie-description, .video-description') else ''),
                       cast_count=cast_count(next((blocks[key] for key in ['演員','演员','出演者','Actors','Cast'] if key in blocks),panel),url,'javdb'),
                       has_solo_tag=category_flags(genres)[0],has_compilation_tag=category_flags(genres)[1])


ADAPTERS = {'javbus': JavBus, 'javdb': JavDB}
