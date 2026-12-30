"""Bounded user diagnostics and credential-safe tracebacks for batch tasks."""
import re,sqlite3,traceback,logging

def safe(value):
    text=str(value)
    text=re.sub(r'https?://[^\s\x27\x22<>]+','<来源地址已省略>',text,flags=re.I)
    text=re.sub(r'''(?im)\b(cookie|authorization|proxy-authorization|token|api[_-]?key|password)\b["']?\s*[:=]\s*[^\r\n]+''',r'\1=<已隐藏>',text)
    return re.sub(r'(?i)\bBearer\s+\S+','Bearer <已隐藏>',text)

def failure(error,phase='作品处理',task='',code=''):
    if isinstance(error,sqlite3.Error):
        category='数据库被锁定' if 'locked' in str(error).lower() or 'busy' in str(error).lower() else '数据库写入或连接失败'
    elif isinstance(error,(TimeoutError,)) or getattr(error,'kind','')=='timeout':category='网络请求超时'
    elif getattr(error,'kind','') in {'restricted','rate_limited','source_unavailable','not_found'}:category='数据源请求失败'
    elif isinstance(error,OSError):category='缓存或文件读写失败'
    else:category='任务初始化异常' if phase=='初始化' else '后台处理异常'
    message=f'{category}（{phase} / {type(error).__name__}）：{safe(error)[:300]}'
    logging.getLogger('av.online').error('批量任务异常 task=%s code=%s phase=%s\n%s',task,code,phase,safe(''.join(traceback.format_exception(type(error),error,error.__traceback__))))
    return message

class ItemContext:
    """Nested source progress must never replace the batch's work counters."""
    def __init__(self,parent):self.parent=parent
    def __getattr__(self,name):return getattr(self.parent,name)
    def progress(self,done=None,total=None,message=None,**extra):
        self.parent.progress(message=message,**{k:v for k,v in extra.items() if k=='source_activity'})
