"""Resolve the manufacturer of a work without guessing from a prefix alone."""
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from .cinema_mappings import folded, read_prefix, source_stamp
from .manufacturer_analysis import ManufacturerAnalysis
from .sample_identity import display_matches
from .studio_common import StudioError

# Discovery candidates only. A candidate needs a reviewed adapter and a successful
# work lookup on the current source configuration before it can receive traffic.
MAKERS = {
    'ideapocket': ('Idea Pocket', 'https://ideapocket.com', 'IPX IPZZ', 'アイデアポケット'),
    's1': ('S1 No. 1 Style', 'https://s1s1s1.com', 'SSIS SONE SSNI SOE SNOS', 'エスワン ナンバーワンスタイル'),
    'moodyz': ('MOODYZ', 'https://moodyz.com', 'MIDV MIDE MIAA MIDA', 'ムーディーズ'),
    'madonna': ('Madonna', 'https://www.madonna-av.com', 'JUQ JUR JUL JUX', 'マドンナ'),
    'attackers': ('Attackers', 'http://www.attackers.net', 'ATID ADN SHKD RBD', 'アタッカーズ'),
    'kawaii': ('kawaii*', 'https://kawaiikawaii.jp', 'CAWD KAVR', 'カワイイ'),
    'das': ('DAS!', 'https://dasdas.jp', 'DASS DASD', 'ダスッ'),
    'wanz': ('Wanz Factory', 'http://www.wanz-factory.com', 'WAAA WANZ', 'ワンズファクトリー'),
    'fitch': ('Fitch', 'https://fitch-av.com', 'JUFE JUFD', 'フィッチ'),
    'ebody': ('E-BODY', 'https://av-e-body.com', 'EBOD', ''),
    'premium': ('PREMIUM', 'https://premium-beauty.com', 'PRED', 'プレミアム'),
    'honnaka': ('Honnaka', 'https://honnaka.jp', 'HMN HND', '本中'),
    'muku': ('Muku', 'https://muku.tv', 'MUDR MUKD', '無垢'),
    'tameike': ('Tameike Goro', 'https://tameikegoro.jp', 'MEYD', '溜池ゴロー'),
    'prestige': ('PRESTIGE', 'https://www.prestige-av.com', 'ABW ABP ABF', 'プレステージ'),
    'sod': ('SOD Create', 'https://www.sod.co.jp', 'STARS SDAB SDNM SDJS', 'ＳＯＤクリエイト'),
    'kmp': ('KM Produce', 'https://www.km-produce.com', 'MDBK MKMP REAL MILD', 'ケイ・エム・プロデュース'),
    'faleno': ('FALENO', 'https://falenogroup.com', 'FSDSS FADSS', ''),
    'alice': ('Alice Japan', '', 'DV DVAJ', 'アリスJAPAN'),
    'dogma': ('Dogma', '', 'DDT DMDG', 'ドグマ'),
    'oppai': ('OPPAI', 'https://oppai-av.com', 'PPPE', ''),
    'maxa': ('MAX-A', 'https://www.max-a.co.jp', 'XVSR', 'マックス・エー'),
}


def name_key(value):
    return ''.join(c for c in folded(value or '') if c.isalnum())


ALIASES = {name_key(name): key for key, (english, _, _, japanese) in MAKERS.items()
           for name in (english, japanese) if name}
ALIASES.update({'kmp':'kmp', 's1':'s1', 'sodクリエイト':'sod', 's1no1style':'s1'})

# Successful full-code detail parsing, through the shared access-rule checker.
# Keep these as built-in evidence, separate from personal source settings.
CHECKED_AT='2026-11-25'
OFFICIAL_CHECKS={
    's1':('SSIS-001','https://s1s1s1.com'), 'ideapocket':('IPX-916','https://ideapocket.com'),
    'moodyz':('MIDV-011','https://moodyz.com'), 'madonna':('JUQ-001','https://madonna-av.com'),
    'kawaii':('CAWD-001','https://kawaiikawaii.jp'), 'das':('DASS-001','https://dasdas.jp'),
    'wanz':('WAAA-001','https://wanz-factory.com'), 'fitch':('JUFE-001','https://fitch-av.com'),
    'ebody':('EBOD-001','https://av-e-body.com'), 'premium':('PRED-001','https://premium-beauty.com'),
    'honnaka':('HMN-001','https://honnaka.jp'), 'muku':('MUDR-001','https://muku.tv'),
    'tameike':('MEYD-001','https://tameikegoro.jp'), 'oppai':('PPPE-001','https://oppai-av.com'),
}
PUBLIC_CHECKS={'jav321':'https://www.jav321.com','avgood':'https://avgood.com','r18dev':'https://r18.dev','seesaa':'https://seesaawiki.jp'}
UNVERIFIED_CHECKS={
    'attackers':('restricted','访问规则核验受限，未发送作品请求'),
    'prestige':('unsupported','首页可读取，未核实可用的番号详情接口'),
    'sod':('unsupported','首页可读取，未核实可用的番号详情接口'),
    'kmp':('tls_error','证书或 TLS 握手失败'),
    'faleno':('unsupported','集团站点可读取，未核实可用的番号详情接口'),
    'maxa':('unsupported','首页可读取，未核实可用的番号详情接口'),
}

OFFICIAL_HOSTS={(urlsplit(site).hostname or '').removeprefix('www.'):key
                for key,(_,site,_,_) in MAKERS.items() if site}


def official_host(url):
    return OFFICIAL_HOSTS.get((urlsplit(url).hostname or '').removeprefix('www.'))


def verified(multi,provider):
    key=provider['id'];options=provider['options'];url=options.get('base_url','').rstrip('/')
    if provider.get('reviewed') and OFFICIAL_CHECKS.get(key,('',None))[1]==url:return True
    if key in MAKERS and OFFICIAL_CHECKS.get(key,('',None))[1]!=url:return False
    test=multi.query_tests(key,options).get('code',{})
    if not test and options.get('_group'):
        configured=multi.configuration()['sources'].get(key)
        if configured=={k:v for k,v in options.items() if k!='_group'}:
            test=multi.query_tests(key,configured).get('code',{})
    if test.get('success'):return True
    if test.get('status') in {'restricted','robots_forbidden','rate_limited','timeout','network_error','server_error','parse_error','tls_error'}:return False
    return (OFFICIAL_CHECKS.get(key,('',None))[1] or PUBLIC_CHECKS.get(key))==url


def official_provider(key,config,global_config,multi=None):
    if (key not in OFFICIAL_CHECKS or key in global_config.get('deleted_sources',())
            or global_config.get('official_sites',{}).get(key) is False
            or not global_config.get('groups',{}).get(config.get('active_group'),{}).get('enabled',True)):
        return None
    _,url=OFFICIAL_CHECKS[key]
    configured=config['sources'].get(key,global_config.get('sources',{}).get(key,{}))
    if not configured.get('enabled',True):return None
    if configured and official_host(configured.get('base_url',''))!=key:return None
    from .request_manager import get_manager, health_entry, health_key, service_key
    manager=get_manager()
    states={entry['site']:entry for entry in manager.status()['sites']}
    policy=manager.config()
    _,health=health_entry(url,states,policy['aliases'],manager.clock())
    forbidden=any(policy['sites'].get(site,{}).get('enabled') is False for site in (health_key(url),service_key(url,policy['aliases'])))
    test=multi.query_tests(key,{'base_url':url,'_official':True}).get('code',{}) if multi else {}
    paused=forbidden or health.get('manual_required') or health.get('cooldown_until',0)>manager.clock()
    paused=paused or test.get('status') in {'restricted','robots_forbidden','rate_limited','timeout','network_error','server_error','parse_error','tls_error'}
    return {'id':key,'name':MAKERS[key][0]+' 官方作品介绍','options':{'base_url':url},'order':0,
            'fields':['title_ja','summary_original','summary_ja'],'reviewed':True,'private':False,
            'verified_at':CHECKED_AT,
            'health':health,'paused':bool(paused)}

def manufacturer(*names):
    keys = {ALIASES[name_key(name)] for name in names if name_key(name) in ALIASES}
    return next(iter(keys)) if len(keys) == 1 else None


@lru_cache(maxsize=2)
def prefix_index(path, modified, size):
    report = ManufacturerAnalysis.load(path, ('items',), reference=True) or {}
    index = {}
    for maker in report.get('items', {}).values():
        for prefix, count in maker['prefixes']:
            index.setdefault(prefix, []).append((maker, count))
    return report.get('source'), index


def identify(code, records, data_dir, options, year=''):
    official_match=next((key for key,(sample,_) in OFFICIAL_CHECKS.items() if display_matches(code,sample)),None)
    if records:
        keys = {manufacturer(row.studio or row.publisher,(row.sample_identity or {}).get('maker_en'))
                for row in records if row.studio or row.publisher}
        if len(keys) == 1 and None not in keys:
            return keys.pop(), 'R18 完整番号匹配，使用作品厂商'
        if official_match in keys:
            return official_match, 'R18 存在多个版本；已验证的官网详情明确列出该完整番号'
        if any(row.studio for row in records):
            return None, 'R18 已匹配作品，但厂商没有已确认官网或存在版本冲突'
    prefix = read_prefix(code)
    report = Path(data_dir)/'cinema_r18_analysis.json'
    source = options.get('database_path')
    if not prefix or not source:
        return None, '缺少前缀或 R18 官方归属证据'
    try:
        stat = report.stat()
        stamp, index = prefix_index(report, stat.st_mtime_ns, stat.st_size)
        if stamp != source_stamp(Path(source)):
            return None, '厂商统计与当前 R18 版本不同'
    except (OSError,StudioError):
        return None, '尚无当前 R18 版本的厂商统计'
    return prefix_choice(prefix,index.get(prefix,()),year,official_match)


def prefix_choice(prefix,items,year='',official_match=None):
    candidates = sorted(items, key=lambda row:(-row[1],str(row[0]['id'])))
    if not candidates:
        return None, 'R18 没有该前缀的统计'
    if official_match and any(manufacturer(m['name'],m['name_en'])==official_match for m,_ in candidates):
        return official_match, '已核对该完整番号的官网详情，并与 R18 前缀厂商统计交叉验证'
    maker, count = candidates[0]
    total = sum(n for _,n in candidates)
    purity = count / total
    key = manufacturer(maker['name'], maker['name_en'])
    competing = [(m,n) for m,n in candidates[1:] if n >= 3]
    era = str(year)[:3]
    alternate_era = era.isdecimal() and any(
        m.get('prefix_decades', {}).get(prefix, {}).get(era, 0) >= 3 for m,_ in competing)
    if key and count >= 12 and purity >= .97 and not alternate_era and prefix in MAKERS[key][2].split():
        return key, f'R18 历史样本 {count}/{total}，归属纯度 {purity:.1%}，与厂商候选一致'
    return None, f'厂商归属待核对（{count}/{total}，纯度 {purity:.1%}），跳过官网查询'
