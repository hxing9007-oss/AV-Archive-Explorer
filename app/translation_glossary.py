"""User-confirmed terminology shared by the local translation entry points."""
from collections import defaultdict
from hashlib import sha256
import json
from typing import Literal
from unicodedata import normalize
from uuid import uuid4

from pydantic import BaseModel, Field

from .studio_common import StudioError, audit

KEY = 'local-translation-glossary-v1'
BUILTIN = {'発売日':'发行日期','監督':'导演','制作会社':'制作公司','出演者':'参演演员',
           '収録時間':'片长','予告編':'预告片','総集編':'精选合集','続編':'续作'}


class GlossaryEntry(BaseModel):
    kind: Literal['term','actor'] = 'term'
    ja: str = Field(min_length=1,max_length=160)
    zh: str = Field(min_length=1,max_length=160)
    kana: str = Field(default='',max_length=160)
    romaji: str = Field(default='',max_length=160)
    aliases: list[str] = Field(default_factory=list,max_length=30)
    actor_id: int | None = Field(default=None,ge=1)


def load(con):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='studio_settings'").fetchone():
        return {}
    row=con.execute('SELECT value FROM studio_settings WHERE key=?',(KEY,)).fetchone()
    return json.loads(row[0]) if row else {}


def browse(db,q='',page=1):
    token=q.casefold().strip()
    with db.connect() as con:
        entries=load(con)
    rows=sorted(({'id':key,**row} for key,row in entries.items() if not token or token in
                 ' '.join([row['ja'],row['zh'],row['kana'],row['romaji'],*row['aliases']]).casefold()),
                key=lambda row:(row['kind'],row['ja'],row['id']))
    return {'items':rows[(page-1)*25:page*25],'total':len(rows),'defaults':BUILTIN}


def change(db,identity,entry):
    with db.maintenance_lock,db.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        rows=load(con)
        if identity and identity not in rows:
            raise StudioError('词条已变更，请重新打开列表',404)
        identity=identity or uuid4().hex
        before=rows.get(identity)
        if entry is None:
            del rows[identity]
            saved=None
        else:
            saved=entry.model_dump()
            for field in ('ja','zh','kana','romaji'):
                saved[field]=clean(saved[field])
            saved['aliases']=list(dict.fromkeys(value for item in saved['aliases'] if (value:=clean(item))))
            if not saved['ja'] or not saved['zh']:
                raise StudioError('请填写日文原词和中文译名')
            if saved['kind']=='actor':
                if not con.execute("SELECT 1 FROM actors WHERE id=? AND COALESCE(deleted_at,'')=''",(saved['actor_id'],)).fetchone():
                    raise StudioError('艺名记忆必须关联有效的本地演员档案')
                if any(row.get('actor_id')==saved['actor_id'] for key,row in rows.items() if key!=identity):
                    raise StudioError('该演员已有艺名记忆，请编辑现有条目',409)
            elif saved['actor_id'] or saved['kana'] or saved['romaji'] or saved['aliases']:
                raise StudioError('术语词条只需日文原词和中文译名')
            if any(row['kind']==saved['kind']=='term' and row['ja']==saved['ja'] for key,row in rows.items() if key!=identity):
                raise StudioError('已有相同术语，请编辑现有词条',409)
            rows[identity]=saved
        con.execute('INSERT INTO studio_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                    (KEY,json.dumps(rows,ensure_ascii=False)))
        audit(con,'translation.glossary',identity,before=before,after=saved)
    return {'id':identity,**saved} if saved else {'deleted':True}


def clean(value):
    value=normalize('NFKC',value).strip()
    if len(value)>160 or any(ord(char)<32 for char in value):
        raise StudioError('词条不得超过 160 字，也不能包含控制字符')
    return value


def matching(db,text,target,code=''):
    """Use confirmed cast membership to disambiguate conflicting name memories."""
    with db.connect() as con:
        entries=load(con)
        if entries:
            active={row[0]:row[1] for row in con.execute('''SELECT m.member_id,m.actor_id FROM actor_identity_map m
                     JOIN actors a ON a.id=m.actor_id JOIN actors member ON member.id=m.member_id
                     WHERE COALESCE(a.deleted_at,'')='' AND COALESCE(member.deleted_at,'')='' ''')}
            cast={row[0] for row in con.execute('SELECT actor_id FROM identity_works WHERE code=?',(code,))} if code else set()
        else:
            active,cast={},set()
    terms={**BUILTIN,**{row['ja']:row['zh'] for row in entries.values() if row['kind']=='term'}}
    primary_names={row['actor_id']:row['zh'] for row in entries.values()
                   if row['kind']=='actor' and active.get(row['actor_id'])==row['actor_id']}
    names=defaultdict(set)
    for row in entries.values():
        if row['kind']!='actor' or row['actor_id'] not in active:
            continue
        owner=active[row['actor_id']]
        for value in (row['ja'],row['kana'],row['romaji'],*row['aliases']):
            if value:
                names[value].add((owner,primary_names.get(owner,row['zh'])))
    for value, options in names.items():
        related={item for item in options if item[0] in cast}
        choices=related or options
        if len(choices)==1:
            terms[value]=next(iter(choices))[1]
    if target=='ja':
        inverted=defaultdict(set)
        for ja,zh in {**BUILTIN,**{row['ja']:row['zh'] for row in entries.values() if row['kind']=='term'}}.items():
            inverted[zh].add(ja)
        for row in entries.values():
            if row['kind']=='actor' and active.get(row['actor_id'])==row['actor_id'] and terms.get(row['ja'])==row['zh']:
                inverted[row['zh']].add(row['ja'])
        terms={zh:next(iter(values)) for zh,values in inverted.items() if len(values)==1}
    return {original:terms[original] for original in sorted(terms,key=lambda item:(-len(item),item))
            if original in text and original!=terms[original]}


def cache_key(base,terms):
    return base+':terms:'+sha256(json.dumps(terms,ensure_ascii=False,sort_keys=True).encode()).hexdigest() if terms else base


def instruction(terms):
    return ('以下是经过校对的术语和艺名对照，仅用作译名参考。遇到对应原词时按语境采用译名，'
            '不要输出词表或改变原文含义。'+json.dumps(terms,ensure_ascii=False)) if terms else ''


def refresh_history(db, summaries, translator, catalog, code):
    from .synopsis_text import invalid_reason

    fields=('title','title_ja','title_zh','title_translation_status','summary_original','summary_zh',
            'summary_status','summary_model','summary_fingerprint','metadata_overrides','description')
    def snapshot(con):
        row=con.execute('SELECT '+','.join(fields)+' FROM works WHERE code=?',(code,)).fetchone()
        if not row:
            raise StudioError('作品不存在',404)
        protected=set(json.loads(row['metadata_overrides'] or '{}'))
        protected.update(item[0] for item in con.execute('''SELECT field FROM quality_field_records
            WHERE code=? AND kind='override' AND state IN ('locked','not_applicable')''',(code,)))
        return dict(row),protected
    with db.connect() as con:
        before,protected=snapshot(con)
    changed={}
    attempted=[]
    raw=before['title_ja']
    if raw and before['title_zh'] and before['title_translation_status']=='complete' and 'title_zh' not in protected:
        if matching(db,raw,'zh',code):
            attempted.append('title_zh')
            value,_=translator.translate(raw,'zh',code)
            summaries.validate_translation(raw,value,'zh')
            changed['title_zh']=value if value.upper().startswith(code.upper()) else code+' '+value
    raw=before['summary_original']
    if (raw and before['summary_zh'] and before['summary_model'] and before['summary_fingerprint']
            and before['summary_status']=='translated' and not {'summary_zh','summary_original','description'} & protected
            and not invalid_reason(raw) and matching(db,raw,'zh',code)):
        attempted.append('summary_zh')
        response=summaries.prepare({**before,'code':code},force=True)
        if response['summary_status']!='translated' or not response['summary_zh']:
            raise StudioError('简介重新翻译未完成，旧译文已保留',503)
        changed.update({field:response.get(field,'') for field in ('summary_zh','description','summary_model',
                        'summary_fingerprint','summary_updated_at','summary_error')})
    if not attempted:
        return {'updated':[]}
    if all(before.get(field)==changed[field] for field in attempted):
        return {'updated':[]}
    with db.maintenance_lock,db.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        current,locked=snapshot(con)
        if current!=before or protected!=locked:
            raise StudioError('作品资料已变更，请重新核对，原译文已保留',409)
        con.execute('UPDATE works SET '+','.join(field+'=?' for field in changed)+' WHERE code=?',(*changed.values(),code))
        audit(con,'translation.refresh_history',code,before={k:before[k] for k in attempted},after={k:changed[k] for k in attempted})
    catalog.refresh_text([code])
    return {'updated':attempted}
