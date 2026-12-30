"""Inspect original image pixels without resizing or recompressing user artwork."""
from functools import lru_cache
from pathlib import Path
import io
from PIL import Image

def dimensions(raw):
    with Image.open(io.BytesIO(raw)) as image:
        if image.width*image.height>30_000_000:raise ValueError('封面图片尺寸过大')
        if image.format not in {'JPEG','PNG','WEBP','GIF','AVIF'}:raise ValueError('来源未返回有效封面图片')
        width,height=image.size;image.verify()
    return width,height

def describe(width=0,height=0,revision=''):
    longest=max(width,height);shortest=min(width,height)
    level='missing' if not longest else 'thumbnail' if longest<600 or shortest<300 else 'high' if longest>=1200 and shortest>=600 else 'standard'
    return {'width':width,'height':height,'pixels':width*height,'level':level,'needs_upgrade':level in {'missing','thumbnail'},'revision':revision,
            'label':{'missing':'暂无封面','thumbnail':'低清缩略图','standard':'标准原图','high':'高分辨率原图'}[level]}

@lru_cache(maxsize=4096)
def file_dimensions(path,modified,size):
    try:
        with Image.open(path) as image:
            width,height=image.size
            if width*height>30_000_000:return 0,0
            return width,height
    except (OSError,ValueError,Image.DecompressionBombError):return 0,0

def inspect_file(path):
    path=Path(path)
    try:
        stat=path.stat();return describe(*file_dimensions(str(path),stat.st_mtime_ns,stat.st_size),revision=str(stat.st_mtime_ns))
    except OSError:return describe()

def acceptable(candidate,current,upgrade_only=False):
    if not current.get('pixels'):return True
    width,height=candidate;old_width,old_height=current['width'],current['height']
    if max(width,height)<max(old_width,old_height) or min(width,height)<min(old_width,old_height):return False
    return width*height>=current['pixels']*(1.2 if upgrade_only else 1)

def for_work(db,code):
    import re
    from .images import local_image
    work=db.image_work(code)
    if not work:return describe()
    for kind in ('cover','large'):
        record=db.image_record(work['code'],kind)
        if record and record['status']=='complete':
            cached=local_image(db.data_dir/'images',record['cache_key'])
            if cached:return inspect_file(cached[0])
    return describe()
