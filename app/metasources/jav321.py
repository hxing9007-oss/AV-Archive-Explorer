"""Jav321 公开搜索表单与详情页；以页面明确列出的番号核对身份。"""
import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin,urlsplit,urlunsplit
from .base import Adapter,ActorCredit,SourceRecord,SourceError,document
from .identity import same_code
from .sample_images import html_gallery


class Jav321(Adapter):
    key='jav321';name='Jav321';capabilities={'code'}

    def lookup(self,code):
        raw,_,url=self.client.post(self.base+'/search',{'sn':code})
        return self.parse(raw,url,code).validated(code)

    def lookup_samples(self,code):
        record=self.lookup(code)
        if not record.sample_images:raise SourceError('no_samples','Jav321 已找到作品，但公开详情页没有可确认归属的剧照图片元素')
        return record

    @staticmethod
    def section(label):
        pieces=[]
        for node in label.next_siblings:
            if getattr(node,'name',None)=='br':break
            pieces.append(str(node))
        return BeautifulSoup(''.join(pieces),'html.parser')

    def parse(self,raw,url,code):
        if re.search(r'Fatal error.*(?:mysqli_sql_exception|Stack trace)|Malformed file type header',raw.decode('utf-8',errors='replace')[:6000] if isinstance(raw,bytes) else raw,re.I|re.S):
            raise SourceError('server_error','Jav321 返回网站数据库故障页，非番号不存在；已切换其他来源',502)
        soup=document(raw)
        labels={n.get_text(' ',strip=True).strip(':： '):n for n in soup.select('b,strong,dt')}
        number=labels.get('品番') or labels.get('番号')
        if not number:raise SourceError('not_found' if urlsplit(url).path.rstrip('/')=='/search' else 'parse_error','Jav321 未返回可核对的作品番号')
        identity=self.section(number).get_text(' ',strip=True).strip(':： ')
        if not same_code(identity,code):raise SourceError('mismatch','Jav321 详情页番号与请求不一致，未导入')
        panel=number.find_parent(class_='panel') or soup
        heading=panel.select_one('h3,h1')
        if not heading:raise SourceError('parse_error','Jav321 详情页缺少作品标题')
        title=heading.get_text(' ',strip=True)
        def value(*keys):
            node=next((labels[k] for k in keys if k in labels),None)
            return self.section(node).get_text(' ',strip=True).strip(':： ') if node else ''
        actor_label=labels.get('出演者') or labels.get('女優')
        actors=[]
        if actor_label:
            for link in self.section(actor_label).select('a[href]'):
                name=link.get_text(' ',strip=True);profile=urljoin(url,link['href']);match=re.fullmatch(r'/star/(\d+)/(?:1/?|$)',urlsplit(profile).path)
                if name and match:actors.append(ActorCredit(name,source=self.key,external_id=match[1],profile_url=profile))
        genres=[]
        for key in ('ジャンル','カテゴリ','カテゴリー','類別','类别','分類'):
            if key in labels:genres.extend(a.get_text(' ',strip=True) for a in self.section(labels[key]).select('a'))
        genres.extend(a.get_text(' ',strip=True) for a in panel.select('a[href^="/genre/"],a[href^="/tag/"]'))
        cid=urlsplit(url).path.rstrip('/').rsplit('/',1)[-1]
        candidates=[n.get('poster','') for n in soup.select('video[poster]')]+[n.get('src','') for n in soup.select('img[src]')]
        matches=[urljoin(url,v) for v in candidates if v and '/'+cid+'/' in urlsplit(urljoin(url,v)).path and not re.search(r'jp-\d+\.',v)]
        cover=next(iter(sorted(matches,key=lambda v:0 if re.search(r'pl\.(?:jpg|png|webp)',v,re.I) else 1)),'')
        if cover:
            p=urlsplit(cover)
            # 只将已由页面提供的 DMM 公共图片地址升级为 HTTPS，不猜测 CID 或图片文件名。
            cover=urlunsplit(('https' if p.hostname and p.hostname.endswith('.dmm.co.jp') else p.scheme,p.netloc,re.sub('/{2,}','/',p.path),p.query,p.fragment))
        fallbacks=[]
        for image in soup.select('img[onerror]'):
            match=re.search(r'''this\.src\s*=\s*['"]([^'"]+)['"]''',image['onerror'])
            if match:
                candidate=urljoin(url,match[1]);p=urlsplit(candidate)
                if p.hostname==urlsplit(self.base).hostname and '/'+cid+'/' in p.path and not re.search(r'jp-\d+\.',p.path):fallbacks.append(urlunsplit((p.scheme,p.netloc,re.sub('/{2,}','/',p.path),p.query,p.fragment)))
        fallback=next(iter(sorted(fallbacks,key=lambda v:0 if re.search(r'pl\.(?:jpg|png|webp)',v,re.I) else 1)),'')
        samples=html_gallery(soup,url,self.key,identity,record_cid=cid)
        evidence={'input_code':code,'source':self.key,'record_code':identity,'record_cid':cid,'record_id':url,'sample_urls':samples,
                  'identity_basis':'详情页明确声明番号，且剧照位于该番号的 gallery/snapshot 图片元素；未请求 snapshot 页面'}
        title_node=BeautifulSoup(str(heading),'html.parser')
        for small in title_node.select('small'):small.decompose()
        evidence['corroboration']={'title_ja':title_node.get_text(' ',strip=True),'duration':value('収録時間','再生時間'),
             'studio':value('メーカー'),'actors':[a.get_text(' ',strip=True) for a in self.section(actor_label).select('a')] if actor_label else []}
        if actor_label and not evidence['corroboration']['actors']:
            evidence['corroboration']['actors']=[n.strip() for n in re.split(r'[,、/]',self.section(actor_label).get_text(' ',strip=True).strip(':： ')) if n.strip()]
        return SourceRecord(code=identity,sample_identity=evidence,title=title,cover_url=fallback or cover,large_cover_url=cover,release_date=value('配信開始日','発売日','発売日期'),
            duration=value('収録時間','再生時間'),studio=value('メーカー'),publisher=value('レーベル'),series=value('シリーズ'),director=value('監督'),
            actors=actors,genres=list(dict.fromkeys(g for g in genres if g)),sample_images=samples,source=self.key,source_url=url)
