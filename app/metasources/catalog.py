"""Source capabilities and reviewed Javinizer providers; optional providers stay disabled."""
from .quality import FIELDS

PRESETS={
 'moodyz':{'name':'MOODYZ 官方作品介绍','base_url':'https://moodyz.com'},
 'seesaa':{'name':'Seesaa 作品説明资料','base_url':'https://seesaawiki.jp'},
 'libredmm':{'name':'LibreDMM','base_url':'https://www.libredmm.com'},
 'javlibrary':{'name':'JavLibrary','base_url':'https://www.javlibrary.com'},
 'javdb':{'name':'JavDB','base_url':'https://javdb.com'},
 'javbus':{'name':'JavBus','base_url':'https://www.javbus.com'},
 'tokyohot':{'name':'Tokyo-Hot','base_url':'https://www.tokyo-hot.com'},
 'aventertainment':{'name':'AVEntertainment','base_url':'https://www.aventertainments.com'},
 'dlgetchu':{'name':'DLGetchu','base_url':'http://dl.getchu.com'},
 'javstash':{'name':'JAVStash','base_url':'https://javstash.org/graphql'}}
SPECIAL={
 'moodyz':{'title','description'},'seesaa':{'title','description'},
 'wikipedia':set(),'fc2':{'title','cover_url','release_date','publisher','description','genres'},
 'javstash':set(FIELDS)-{'cover_url','publisher','series'},
 'dlgetchu':{'title','cover_url','release_date','studio','description','genres'},
 'javlibrary':set(FIELDS)-{'series','description'},'libredmm':set(FIELDS)-{'series'}}
def supported(key):return SPECIAL.get(key,set(FIELDS))
def kind(key,options):return '本地 SQLite' if options.get('private') else 'API / JSON' if key in {'r18dev','libredmm','javstash','dmm','javinfo','onepondo','caribbean'} or options.get('kind')=='json' else 'HTML'
def needs_auth(key):return key in {'javstash','dmm','javinfo'}

def site_key(value):
    from urllib.parse import urlsplit
    p=urlsplit(value);host=(p.hostname or '').lower().removeprefix('www.')
    aliases={'avsox.click':'avsox.host','jp.jav321.com':'jav321.com','dmm.co.jp':'dmm.com','www.dmm.co.jp':'dmm.com'}
    return aliases.get(host,host)
