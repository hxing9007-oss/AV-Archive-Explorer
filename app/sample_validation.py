"""Content-based gallery validation, with per-image evidence and precise failure kinds."""
import hashlib,io,re
from PIL import Image,UnidentifiedImageError
from .studio_common import StudioError

MAX_BYTES=15*1024*1024
MIN_SIDE=16
MAX_PIXELS=30_000_000
LABELS={'download_failed':'下载失败','invalid_url':'无效 URL','not_found':'图片地址失效','timeout':'网络超时','restricted':'访问受限',
        'html':'返回 HTML 页面','unsupported_format':'格式不支持','damaged':'无法解码','too_small':'图片尺寸过小',
        'too_large':'超过安全限制','placeholder':'无效占位图片','duplicate':'重复图片','unmatched':'无法确认作品匹配','legacy_unknown':'旧版未记录准确原因'}
LABELS['identity_pending']='归属待确认'
LABELS['cooldown']='图片服务器冷却中，稍后可重试'

class SampleError(StudioError):
    def __init__(self,kind,message,diagnostics=None,status=422):
        super().__init__(message,status);self.kind=kind;self.diagnostics=diagnostics or {}


def validate(raw,diagnostics=None,matched=True):
    d=diagnostics if diagnostics is not None else {}
    d.update(download_bytes=len(raw),actual_format=None,width=None,height=None,pillow_decoded=False,
             thresholds={'min_side':MIN_SIDE,'max_pixels':MAX_PIXELS,'max_bytes':MAX_BYTES,'low_resolution_below':[480,300]})
    def reject(kind,reason):
        d.update(failure_kind=kind,reason=reason)
        raise SampleError(kind,reason,d)
    if not raw:reject('download_failed','响应内容为空，未收到图片数据')
    if len(raw)>MAX_BYTES:reject('too_large','图片超过 15 MB 安全限制')
    if raw.lstrip().lower().startswith((b'<!doctype html',b'<html',b'<head',b'<body')):
        reject('html','返回 HTML 页面，并非图片')
    try:
        with Image.open(io.BytesIO(raw)) as image:
            fmt=image.format;w,h=image.size;d.update(actual_format=fmt,width=w,height=h)
            if w*h>MAX_PIXELS:reject('too_large',f'图片 {w}×{h} 超过 3000 万像素安全限制，未执行解码')
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image.seek(0);image.load();d['pillow_decoded']=True
            pixels=hashlib.sha256(f'{w}:{h}:'.encode()+image.convert('RGB').tobytes()).hexdigest()
        if fmt not in {'JPEG','PNG','WEBP','GIF','AVIF','BMP','TIFF'}:
            reject('unsupported_format',f'实际格式 {fmt} 不在安全预览格式清单中')
        if min(w,h)<MIN_SIDE:reject('too_small',f'图片 {w}×{h} 小于最低短边 {MIN_SIDE} 像素，可能是图标或跟踪像素')
        if not matched:reject('unmatched','图片内容可解码，但来源地址不能确认属于当前作品')
        low=w<480 or h<300
        d.update(failure_kind='',reason='低清晰度图片，保留展示' if low else '图片验证通过',quality='low' if low else 'normal')
        return Image.MIME.get(fmt,'image/png'),w,h,pixels
    except SampleError:raise
    except Image.DecompressionBombError:reject('too_large','Pillow 拒绝解码异常大图')
    except UnidentifiedImageError:
        known=raw.startswith((b'\xff\xd8',b'\x89PNG',b'GIF8',b'RIFF',b'BM',b'II*',b'MM\x00*'))
        reject('damaged' if known else 'unsupported_format','图片头存在但内容损坏，Pillow 无法识别' if known else '响应不是当前 Pillow 可识别的图片格式')
    except (OSError,SyntaxError,ValueError,EOFError):reject('damaged','图片无法完整解码，内容可能截断或损坏')


def static_preview(raw,fmt):
    if fmt in {'GIF','BMP','TIFF'}:
        with Image.open(io.BytesIO(raw)) as image:
            image.seek(0);image.load();buf=io.BytesIO();image.convert('RGBA').save(buf,'PNG');return buf.getvalue(),'image/png'
    return raw,None


def network_failure(error):
    status=getattr(error,'status',None);kind=getattr(error,'kind','')
    if isinstance(error,SampleError):return error.kind
    if kind=='cooldown':return 'cooldown'
    if status==404 or kind=='not_found':return 'not_found'
    if status==504 or kind=='timeout':return 'timeout'
    if status in {401,403,429} or kind in {'restricted','rate_limited'}:return 'restricted'
    if kind=='invalid_request':return 'invalid_url'
    return 'download_failed'
