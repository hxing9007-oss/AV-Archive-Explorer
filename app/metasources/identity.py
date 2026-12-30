"""只归一化番号书写差异，不根据猜测建立不同作品或 CID 的关系。"""
import re,unicodedata
from ..sources import normalize_code
from ..code_aliases import canonical

def code_identity(value):
    text=canonical(value)
    text=re.sub(r'[‐‑‒–—−_\s]','-',text)
    fc2=re.fullmatch(r'FC2-?(?:PPV-?)?(\d{5,10})',text)
    if fc2:return ('FC2-PPV',int(fc2[1]))
    match=re.fullmatch(r'([A-Z]{2,10})-?(\d{1,8})',text)
    if match:return (match[1],int(match[2]))
    return (re.sub(r'[^A-Z0-9]','',text),)

def same_code(a,b):return bool(a and b and code_identity(a)==code_identity(b))

def query_code(value):
    value=canonical(unicodedata.normalize('NFKC',str(value)).replace('–','-').replace('—','-').replace('−','-').strip())
    if re.fullmatch(r'\d{4}',value):return 'HEYZO-'+value
    heyzo=re.fullmatch(r'HEYZO[-_\s]*(\d{1,4})',value,re.I)
    if heyzo:return 'HEYZO-'+heyzo[1].zfill(4)
    tokyo=re.fullmatch(r'([NK])[-_\s]?(\d{3,5})',value,re.I)
    if tokyo:return tokyo[1].upper()+'-'+tokyo[2]
    amateur=re.fullmatch(r'(\d+[A-Za-z]{2,15})[-_\s]*(\d{2,8})',value)
    if amateur:return amateur[1].upper()+'-'+amateur[2]
    simple=re.fullmatch(r'([A-Za-z]{2,10})[-_\s]*(\d{1,8})',value)
    if simple:return simple[1].upper()+'-'+str(int(simple[2])).zfill(3)
    return normalize_code(value)
