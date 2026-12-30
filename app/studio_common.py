from __future__ import annotations
import hashlib,json,math,re
from urllib.parse import urlsplit
from .database import now

class StudioError(Exception):
    def __init__(self,message,status=422):super().__init__(message);self.status=status

def dumps(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def digest(value):return hashlib.sha256(dumps(value).encode()).hexdigest()
def audit(con,action,entity,before=None,after=None):
    con.execute('INSERT INTO audit_log(action,entity,before_json,after_json,created_at) VALUES(?,?,?,?,?)',
                (action,str(entity),dumps(before),dumps(after),now()))
def bounded_text(value,limit=500):
    value=str(value or '').strip()
    if len(value)>limit or any(ord(c)<32 and c not in '\n\t' for c in value):raise StudioError('字段过长或含有无效字符')
    return value
def local_endpoint(value):
    try:p=urlsplit(str(value));port=p.port
    except ValueError:raise StudioError('Ollama 地址格式无效') from None
    if p.scheme!='http' or p.hostname not in {'127.0.0.1','localhost','::1'} or p.username or p.password or p.query or p.fragment or p.path not in {'','/'}:
        raise StudioError('本地 AI 仅接受本机 HTTP 服务地址，禁止云端或带凭据的地址')
    return str(value).rstrip('/')
def finite(value):return isinstance(value,(float,int)) and math.isfinite(value)
def page_values(page,size):
    if not 1<=int(page)<=100000 or not 1<=int(size)<=100:raise StudioError('分页参数无效')
    return int(page),int(size)
def sql_like(value):return '%'+value.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
def require_confirmation(confirmed):
    if not confirmed:raise StudioError('请先核对预览并明确确认，此操作尚未执行',428)
