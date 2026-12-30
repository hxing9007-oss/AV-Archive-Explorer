"""Canonical series recognition; original source identifiers remain available for lookup."""
import json,re,sys,unicodedata
from pathlib import Path
from functools import lru_cache

@lru_cache(maxsize=1)
def configuration():
    path=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))/'config/code_prefix_aliases.json'
    return json.loads(path.read_text('utf-8'))

@lru_cache(maxsize=1)
def aliases():
    value=configuration()['aliases']
    return {k:v for k,v in value.items() if re.fullmatch('[A-Z0-9]{2,20}',k) and re.fullmatch('[A-Z]{2,15}',v) and k!=v}

@lru_cache(maxsize=1)
def standard_prefixes():
    return frozenset(aliases().values())|frozenset(configuration().get('standard_prefixes',[]))|frozenset(configuration().get('numeric_vendor_prefixes',[]))

@lru_cache(maxsize=1)
def suffixes():
    return tuple(sorted((p for p in standard_prefixes() if len(p)>=3),key=lambda p:(-len(p),p)))

@lru_cache(maxsize=4096)
def canonical_prefix(value):
    text=re.sub(r'[-_\s]','',unicodedata.normalize('NFKC',str(value or '')).strip().upper())
    if text in aliases():return aliases()[text]
    if text in standard_prefixes() or text in configuration().get('protected_prefixes',[]):return text
    # Rental/vendor identifiers also occur before two-letter series (e.g. 4RB).
    # Only accept an established complete series, preserving numbered amateur
    # series and unknown identifiers rather than guessing from their spelling.
    numeric=re.fullmatch(r'\d{1,4}([A-Z]{2,15})',text)
    if numeric and numeric[1] in standard_prefixes():return numeric[1]
    # Only remove decoration before an established complete series; never truncate
    # the end of a prefix or reinterpret a known independent series.
    for target in suffixes():
        if len(text)<=len(target) or not text.endswith(target):continue
        decoration=text[:-len(target)]
        if re.fullmatch(r'(?:\d{1,4}K?|TK|K9)',decoration) or target in configuration().get('standard_prefixes',[]):return target
    return text

def canonical(value):
    text=unicodedata.normalize('NFKC',str(value or '')).strip().upper()
    match=re.fullmatch(r'([A-Z0-9][A-Z0-9 _-]*[A-Z])[-_\s]*(\d{1,10})',text)
    if not match:return text
    raw=re.sub(r'[-_\s]','',match[1]);target=canonical_prefix(raw)
    return target+'-'+match[2] if raw!=target else text

def variants(value):
    text=canonical(value);match=re.fullmatch(r'([A-Z0-9]*[A-Z])[-_\s]?(\d{1,10})',text)
    if not match:return [text]
    original=unicodedata.normalize('NFKC',str(value or '')).strip().upper()
    extra=[p+match[1]+'-'+match[2] for p in configuration().get('lookup_decorations',[]) if match[1] in standard_prefixes()]
    return list(dict.fromkeys([text,original,*[p+'-'+match[2] for p,target in aliases().items() if target==match[1]],*extra]))

def prefix(value):
    text=canonical(value)
    return text.rsplit('-',1)[0]+'-' if '-' in text and text.rsplit('-',1)[1].isdigit() else text+'-'
