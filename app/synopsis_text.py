"""作品简介清洗与内容校验；不会从标题生成简介。"""
import html,re,unicodedata
from bs4 import BeautifulSoup

# Match complete storefront notices, including versions appended to the plot.
# Generic phrases such as “详情请参见此处” are removed only with a notice.
_STORE_NOTICE = re.compile(
    r'(?:[「『“"]?\s*(?:予約商品の価格保証|コンビニ受取)\s*[」』”"]?\s*(?:の)?対象商品です[。．.]'
    r'|(?:这|此|该)\s*(?:是|为|属于|在)?\s*[“”"「『]?\s*(?:预约|預約|预订)(?:商品)?(?:的)?价格保证\s*[”"」』]?\s*(?:范围内的商品|范围内|的适用商品|适用商品|对象商品)[。．.]'
    r'|(?:this|the) (?:product|item) (?:is eligible for|is covered by) (?:the )?["“]?pre[- ]?order price guarantee["”]?\s*\.)'
    r'(?:\s*(?:詳しくは\s*こちら\s*をご覧ください|详情\s*请\s*(?:参见|查看|见)\s*此处|(?:see|click) here for (?:more )?details)[。．.]?)?',
    re.IGNORECASE,
)

def strip_store_notices(text):
    if not text:return text
    if not any(marker in text for marker in ('予約商品の価格保証','コンビニ受取','价格保证')) and 'price guarantee' not in text.lower():
        return text
    cleaned,count=_STORE_NOTICE.subn('',text)
    return cleaned.strip() if count else text

def clean(text):
    raw=str(text or '')
    if '<' in raw or '&' in raw:
        soup=BeautifulSoup(raw,'html.parser')
        for node in soup.select('script,style,nav,header,footer,aside,form,iframe'):node.decompose()
        for node in soup.find_all('br'):node.replace_with('\n')
        for node in soup.find_all(['p','div','li','blockquote']):node.append('\n')
        raw=html.unescape(soup.get_text(' ',strip=False))
    raw=strip_store_notices(raw)
    lines=[]
    for line in raw.splitlines():
        line=re.sub(r'[\s\u200b\ufeff]+',' ',line).strip()
        if not line:continue
        if not lines or line!=lines[-1]:lines.append(line)
    return '\n'.join(lines)[:30000]

def language(text):
    kana=len(re.findall('[ぁ-ヿ]',text));han=len(re.findall('[一-鿿]',text));latin=len(re.findall('[A-Za-z]',text))
    if kana and latin<=2*(kana+han):return 'ja'
    if latin>2*(kana+han):return 'en'
    if han:return 'zh'
    return 'und'

def invalid_reason(text,title='',code=''):
    text=clean(text)
    if not text:return '简介清洗后为空'
    if text.casefold().strip(' .。…-') in {'mitei','未定','tbd','n/a','null','none','undefined','coming soon','暂无简介','暂无','準備中','データなし','no description','not available'}:return '无效占位简介'
    normal=lambda s:re.sub(r'[\s\W_]+','',unicodedata.normalize('NFKC',clean(s))).casefold()
    candidate=normal(text);heading=normal(title)
    if heading and candidate in {heading,normal(code)+heading}:return '来源仅返回作品标题，不是独立简介'
    if code and candidate==normal(code):return '来源仅返回作品番号'
    if re.match(r'^(?:Access denied|Just a moment|Internal Server Error|Fatal error|Too Many Requests)',text,re.I):return '来源返回错误页面文字'
    return ''
