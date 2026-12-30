"""Constrained streaming client for the official public R18 dump distribution."""
from datetime import date
import hashlib
import os
import re
import time
from urllib.parse import unquote, urljoin, urlsplit

import httpx

LATEST = 'https://r18.dev/dumps/latest'
HOSTS = {'r18.dev', 'r18dotdev.s3.eu-west-1.wasabisys.com'}
ARCHIVE = re.compile(r'r18dotdev_dump_(\d{4}-\d{2}-\d{2})\.(?:sql|db|sqlite3?)(?:\.gz)?',re.I)
LIMIT = 4*1024**3
TRANSIENT = {500,502,503,504}


def approved(url):
    value=urlsplit(str(url))
    if (value.scheme!='https' or value.hostname not in HOSTS or value.port not in (None,443)
            or value.username is not None or value.password is not None):
        raise ValueError('R18 下载跳转指向未批准的地址')
    return value


def archive_details(response):
    url=approved(response.url)
    names=[unquote(url.path.rsplit('/',1)[-1])]
    disposition=response.headers.get('content-disposition','')
    if match:=re.search(r'filename(?:\*=UTF-8\'\'|=)"?([^";]+)',disposition,re.I):
        names.append(unquote(match[1].strip()))
    for filename in names:
        if match:=ARCHIVE.fullmatch(filename):
            version=date.fromisoformat(match[1]).isoformat()
            break
    else:raise ValueError('官方响应未提供可验证版本的 R18 数据包')
    if any(value in response.headers.get('content-type','').lower() for value in ('text/html','application/json')):
        raise ValueError('官方地址返回了网页或错误信息')
    length=response.headers.get('content-length','')
    if length and (not length.isdecimal() or not 0<int(length)<=LIMIT):
        raise ValueError('官方数据包大小无效或超过限制')
    return {'version':version,'filename':filename,'size_bytes':int(length or 0)}


class OfficialDump:
    def __init__(self,proxy='',transport=None):
        self.proxy=proxy
        self.transport=transport

    def client(self):
        return httpx.Client(proxy=self.proxy or None,transport=self.transport,trust_env=False,
                            timeout=httpx.Timeout(30,connect=6),headers={'Accept-Encoding':'identity'})

    def follow(self,client,method):
        url=LATEST
        for _ in range(6):
            approved(url)
            response=client.send(client.build_request(method,url),stream=True)
            if not response.is_redirect:
                return response
            try:
                if not response.headers.get('location'):
                    raise ValueError('官方跳转缺少目标地址')
                url=urljoin(url,response.headers['location'])
            finally:
                response.close()
        raise ValueError('官方数据包跳转次数过多')

    @staticmethod
    def check_status(response):
        if response.status_code!=200:
            raise httpx.HTTPStatusError(f'R18 官方数据包返回 HTTP {response.status_code}',
                                        request=response.request,response=response)

    def check(self):
        with self.client() as client:
            response=self.follow(client,'HEAD')
            try:
                if response.status_code not in (405,501):
                    self.check_status(response)
                    return archive_details(response)
            finally:
                response.close()
            response=self.follow(client,'GET')
            try:
                self.check_status(response)
                return archive_details(response)
            finally:
                response.close()

    def download(self,directory,expected,checkpoint,progress,space):
        for attempt in range(3):
            temporary=directory/'official.part'
            try:
                checkpoint()
                with self.client() as client:
                    response=self.follow(client,'GET')
                    try:
                        self.check_status(response)
                        info=archive_details(response)
                        if info['version']!=expected['version'] or info['filename']!=expected['filename']:
                            raise ValueError('检查后官方版本已变化，请重试更新')
                        space(info['size_bytes'])
                        received=0;digest=hashlib.sha256()
                        with temporary.open('xb') as file:
                            for chunk in response.iter_raw(1024**2):
                                checkpoint()
                                received+=len(chunk)
                                if received>LIMIT:
                                    raise ValueError('下载文件超过安全大小限制')
                                file.write(chunk);digest.update(chunk)
                                progress('downloading','正在下载 R18 官方数据包',received,info['size_bytes'])
                            file.flush();os.fsync(file.fileno())
                        if not received or info['size_bytes'] and received!=info['size_bytes']:
                            raise httpx.ReadError('R18 数据包下载不完整')
                        with temporary.open('rb') as file:
                            magic=file.read(16)
                        if not (magic.startswith(b'\x1f\x8b') if info['filename'].endswith('.gz') else
                                magic.startswith((b'SQLite format 3\0',b'--'))):
                            raise ValueError('官方数据包文件头与声明格式不一致')
                        archive=directory/info['filename'];temporary.rename(archive)
                        return archive,digest.hexdigest()
                    finally:
                        response.close()
            except (httpx.TransportError,httpx.HTTPStatusError) as error:
                if attempt==2 or isinstance(error,httpx.HTTPStatusError) and error.response.status_code not in TRANSIENT:
                    raise
                progress('retrying',f'下载连接中断，准备第 {attempt+2} 次尝试')
                for _ in range(4*(attempt+1)):
                    checkpoint();time.sleep(.25)
            finally:
                temporary.unlink(missing_ok=True)
