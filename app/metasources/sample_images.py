"""Only declared product sample images; never enumerate/probe guessed image paths."""
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from ..metadata import public_url, MetadataError

MAX_SAMPLES = 100


def image_urls(values, base=''):
    result = []
    if not isinstance(values, (list, tuple)):
        return result
    for value in values:
        if not isinstance(value, str) or not value.strip():
            continue
        try:
            value = public_url(urljoin(base, value.strip()))
            p = urlsplit(value)
            if p.hostname in {'pics.dmm.co.jp', 'pics.dmm.com'}:
                value = urlunsplit(('https', p.netloc, p.path, p.query, ''))
            if re.search(r'placeholder|nowprinting|no[-_]?image', p.path, re.I):
                continue
        except (MetadataError, ValueError):
            continue
        if value not in result:
            result.append(value)
        if len(result) >= MAX_SAMPLES:
            break
    return result


def r18_gallery(data):
    gallery = data.get('gallery')
    values = [row.get('image_full') or row.get('image_thumb') for row in gallery if isinstance(row, dict)] if isinstance(gallery, list) else []
    if not any(values):
        images = data.get('images')
        values = images.get('sample_images', []) if isinstance(images, dict) else []
    return image_urls(values)


def r18_range(first, last):
    """Expand only the bounded interval explicitly declared by the offline dump."""
    if not first or not last:
        return image_urls([first or last])
    a = re.fullmatch(r'(.*?)(\d+)(\.[a-zA-Z0-9]+)?', first)
    b = re.fullmatch(r'(.*?)(\d+)(\.[a-zA-Z0-9]+)?', last)
    if not a or not b or (a[1], a[3]) != (b[1], b[3]):
        return image_urls([first, last])
    start, end = int(a[2]), int(b[2])
    if not 0 <= start <= end < start + MAX_SAMPLES:
        return image_urls([first, last])
    padded = len(a[2]) if a[2].startswith('0') else 0
    return image_urls([a[1] + str(i).zfill(padded) + (a[3] or '') for i in range(start, end + 1)])


def local_gallery(row):
    return next(iter(local_galleries(row)),[])


def local_galleries(row):
    from .r18local import image_url
    keys=set(row.keys())
    galleries=[]
    for prefix in ('gallery_full','gallery_thumb'):
        endpoints=[image_url(row[key]) if key in keys else '' for key in (prefix+'_first',prefix+'_last')]
        urls=r18_range(*endpoints)
        if urls and urls not in galleries:galleries.append(urls)
    return galleries


def html_gallery(soup, url, source, code='', record_cid=''):
    if source=='jav321' and code:
        # The public product page declares sample <img> elements inside /snapshot/
        # anchors. We read the image directly; never request robots-disallowed snapshots.
        from ..sample_identity import display_matches
        page=re.fullmatch(r'/video/([^/]+)/?',urlsplit(url).path)
        if not page or (page[1]!=record_cid if record_cid else not display_matches(page[1],code)):return []
        values=[]
        for link in soup.select('a[href*="/snapshot/"]'):
            target=urlsplit(urljoin(url,link['href']))
            match=re.fullmatch(r'/snapshot/([^/]+)/(\d+)/(\d+)/?',target.path)
            declared_cid=bool(record_cid and urlsplit(url).path.rstrip('/')=='/video/'+record_cid)
            if target.netloc!=urlsplit(url).netloc or not match or not (display_matches(match[1],code) or declared_cid and match[1]==record_cid):continue
            image=link.select_one('img[src],img[data-original],img[data-src]')
            if not image:continue
            value=image.get('data-original') or image.get('data-src') or image.get('src') or ''
            p=urlsplit(urljoin(url,value));path=re.sub('/{2,}','/',p.path)
            # Cover/back-cover are not scene samples; only the explicitly numbered
            # frame image supplied by this product's gallery is accepted.
            cap=re.fullmatch(r'/images/prestige/([a-z]+)/([0-9]+)/cap_e_\d+_([^/]+)\.(?:jpe?g|png|webp)',path,re.I)
            if cap and display_matches(cap[3],code) and display_matches(cap[1]+'-'+cap[2],code):
                values.append(urlunsplit((p.scheme,p.netloc,path,p.query,'')))
                continue
            # A verified detail page may publish a maker-prefixed CID such as
            # 1stars00444. Only that page's declared CID and sample number count.
            cid=record_cid if declared_cid else match[1]
            frame=re.fullmatch(r'/digital/(video|amateur)/([^/]+)/([^/]+)jp-(\d+)\.(jpe?g|png|webp)',path,re.I)
            if not frame or frame[2]!=cid or frame[3]!=cid or int(frame[4])!=int(match[3]):continue
            if p.hostname not in {'pics.dmm.co.jp','pics.dmm.com',urlsplit(url).hostname}:continue
            image_address=urlunsplit((p.scheme,p.netloc,path,p.query,''))
            # Read a literal fallback published by this exact image element.
            # Never execute JavaScript or invent mirrors/sample addresses.
            fallback=re.search(r'''(?:^|;)\s*this\.src\s*=\s*['"]([^'"\r\n]+)['"]\s*;?\s*$''',image.get('onerror',''))
            if fallback:
                alternative=urlsplit(urljoin(url,fallback[1]))
                if alternative.scheme in {'http','https'} and alternative.netloc==urlsplit(url).netloc and alternative.path==path and not alternative.query and not alternative.fragment:
                    image_address=urlunsplit((alternative.scheme,alternative.netloc,alternative.path,'',''))
            values.append(image_address)
        if values:return image_urls(values)
    selectors = {
        'jav321': 'a[href] > img[src*="jp-"], img[src*="jp-"]',
        'javbus': '#sample-waterfall a.sample-box[href]',
        'avsox': '#sample-waterfall a.sample-box[href]',
        'avgood': 'a.sample-box[href]',
        'javdb': '.preview-images a.tile-item[href]',
        'mgstage': 'a.sample_image[href], .sample_image a[href]',
        'aventertainment': '#sample_images a[href], .sample-images a[href], a.lightbox[href], a[data-lightbox][href]',
        'heyzo': '.sample-images a[href], .sample-image a[href], a[rel="gallery"][href]',
    }
    selector = selectors.get(source)
    if not selector:
        return []
    values = []
    for node in soup.select(selector):
        parent = node.find_parent('a') if node.name == 'img' else None
        value = node.get('href') if node.name == 'a' else (parent.get('href') if parent and re.search(r'\.(?:jpe?g|png|webp)(?:\?|$)',parent.get('href',''),re.I) else None) or node.get('data-src') or node.get('src')
        if not value:
            continue
        target = urljoin(url, value)
        if source=='avgood' and urlsplit(target).hostname!=urlsplit(url).hostname:continue
        if source == 'jav321' and not re.search(r'jp-\d+\.(?:jpe?g|png|webp)(?:\?|$)', target, re.I):
            continue
        if source=='jav321':
            from ..sample_identity import display_matches,image_cid
            p=urlsplit(target)
            cid=image_cid(target)
            if not cid and p.hostname==urlsplit(url).hostname:
                m=re.fullmatch(r'/digital/(?:video|amateur)/([^/]+)/[^/]+',p.path)
                cid=m[1] if m else ''
            declared=bool(record_cid and urlsplit(url).path.rstrip('/')=='/video/'+record_cid and cid==record_cid)
            if not declared and not display_matches(cid,code):continue
        values.append(target)
    return image_urls(values)
