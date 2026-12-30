"""Authentication for the local OpenList API. Passwords are DPAPI-protected."""
from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import json
import os
from tempfile import NamedTemporaryFile
import time
from dataclasses import dataclass

import httpx
from fastapi import HTTPException


def atomic_write(path, value):
    with NamedTemporaryFile(dir=path.parent, prefix=path.name+'.', suffix='.tmp', delete=False) as stream:
        temporary=path.parent/stream.name
        try:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temporary,path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def dpapi(data, protect):
    if os.name!='nt':
        raise OSError('Windows DPAPI is unavailable')

    class Blob(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('data',ctypes.c_void_p)]

    crypt=ctypes.WinDLL('Crypt32',use_last_error=True)
    kernel=ctypes.WinDLL('Kernel32',use_last_error=True)
    convert=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    convert.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.POINTER(Blob),ctypes.c_void_p,
                      ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    convert.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p]
    kernel.LocalFree.restype=ctypes.c_void_p
    buffer=ctypes.create_string_buffer(data)
    source=Blob(len(data),ctypes.addressof(buffer))
    output=Blob()
    try:
        if not convert(ctypes.byref(source),None,None,None,None,1,ctypes.byref(output)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(output.data,output.size)
    finally:
        ctypes.memset(buffer,0,len(data))
        if output.data:
            ctypes.memset(output.data,0,output.size)
            kernel.LocalFree(output.data)


def sms_required(message):
    message=message.casefold()
    return any(flag in message for flag in ('短信','手机验证','sms verification','sms code','sms captcha','phone verification'))


def valid_token(value):
    return isinstance(value,str) and bool(value) and len(value)<=16384 and all('!'<=c<='~' for c in value)


def token_failure(status,message):
    return status==401 or (status==403 and 'token' in message and any(word in message for word in ('expired','invalid')))


@dataclass
class Renewal:
    available: bool=True


class OpenListAuth:
    def __init__(self,directory):
        self.config_path=directory/'openlist.local.json'
        self.vault=directory/'.openlist.dpapi'
        self.lock=asyncio.Lock()
        self.failure_until=0
        self.failure=None
        self.connection={'state':'unchecked','message':'尚未检查 OpenList 连接'}

    def config(self):
        try:
            saved=json.loads(self.config_path.read_text(encoding='utf-8-sig')) if self.config_path.is_file() else {}
            if not isinstance(saved,dict) or not isinstance(saved.get('path_password',''),str):
                raise ValueError
            token=saved.get('token','') or os.environ.get('AV_OPENLIST_TOKEN','')
            if token and not valid_token(token):raise ValueError
        except (OSError,ValueError,TypeError):
            raise HTTPException(503,'本机 OpenList 配置无法读取，请检查 openlist.local.json') from None
        return saved,token

    def status(self):
        return {**self.connection,'credentials_saved':self.vault.is_file()}

    def read_credentials(self):
        try:
            encrypted=self.vault.read_bytes()
            return json.loads(dpapi(encrypted,False))
        except FileNotFoundError:
            raise HTTPException(401,'OpenList Token 缺失或失效，请在映藏设置中保存 OpenList 凭据') from None
        except (OSError,ValueError):
            raise HTTPException(503,'无法读取此 Windows 用户的 OpenList 凭据，请重新输入账号和密码') from None

    def persist_token(self, token):
        settings,_=self.config()
        settings['token']=token
        try:
            atomic_write(self.config_path,(json.dumps(settings,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
        except OSError:
            raise HTTPException(503,'无法原子更新 OpenList 配置，请检查文件权限后重试') from None

    async def request(self,client,method,path,token='',payload=None):
        headers={'Authorization':token} if token else {}
        try:
            response=await client.request(method,path,headers=headers,json=payload,timeout=httpx.Timeout(12,connect=3))
        except httpx.ConnectTimeout:
            raise HTTPException(504,'连接 OpenList API 超时，请检查本机 5244 端口') from None
        except httpx.ConnectError:
            raise HTTPException(503,'无法连接 OpenList，请确认本机 5244 端口的 OpenList Desktop 已启动') from None
        except httpx.TimeoutException:
            raise HTTPException(504,'OpenList 请求超时，请检查本机服务和云盘挂载状态') from None
        except httpx.HTTPError:
            raise HTTPException(502,'OpenList API 连接中断，请检查本机服务') from None
        try:
            reply=response.json()
            status=int(reply.get('code',response.status_code)) if response.status_code==200 else response.status_code
            message=str(reply.get('message','')).casefold()
            return status,message,reply.get('data')
        except (ValueError,AttributeError,TypeError):
            raise HTTPException(502,'OpenList API 未返回有效响应') from None

    async def verify(self,client,token):
        return await self.request(client,'GET','/api/me',token)

    async def login(self,client,credentials):
        status,message,data=await self.request(client,'POST','/api/auth/login',payload=credentials)
        if any(flag in message for flag in ('2fa','otp','two-factor','二步','两步')):
            raise HTTPException(401,'OpenList 账号需要二步验证。请在 OpenList 完成人工验证，并使用受支持的 API Token')
        if status==429 or 'too many' in message:
            raise HTTPException(429,'OpenList 暂时限制登录次数，请稍后再测试')
        if status in {400,401,403}:
            raise HTTPException(401,'OpenList 管理员账号或密码不正确，请重新输入')
        token=data.get('token') if isinstance(data,dict) else None
        if status!=200 or not valid_token(token):
            raise HTTPException(502,'OpenList 登录未返回有效 Token，请检查服务状态')
        checked,_,profile=await self.verify(client,token)
        if checked!=200 or not isinstance(profile,dict):
            raise HTTPException(401,'OpenList 拒绝了新 Token，请检查账号状态并重新输入凭据')
        return token

    async def renew(self,client,rejected):
        async with self.lock:
            _,current=self.config()
            if current and current!=rejected:return current
            if self.failure and time.monotonic()<self.failure_until:
                raise HTTPException(*self.failure)
            try:
                token=await self.login(client,self.read_credentials())
                self.persist_token(token)
            except HTTPException as error:
                self.failure=(error.status_code,error.detail)
                self.failure_until=time.monotonic()+30
                raise
            self.failure=None
            return token

    async def authenticated(self,client,method,path,payload=None,renewal=None):
        config,token=self.config()
        if payload is not None:payload={**payload,'password':config.get('path_password','')}
        renewal=renewal if renewal is not None else Renewal()
        if not token and self.vault.is_file() and renewal.available:
            renewal.available=False
            token=await self.renew(client,token)
        response=await self.request(client,method,path,token,payload)
        if token_failure(*response[:2]) and not sms_required(response[1]):
            if renewal.available:
                renewal.available=False
                token=await self.renew(client,token)
                response=await self.request(client,method,path,token,payload)
            if token_failure(*response[:2]):
                error=(401,'OpenList 仍拒绝新 Token，请在设置中重新保存管理员凭据')
                if self.config()[1]==token:
                    self.failure=error
                    self.failure_until=time.monotonic()+30
                raise HTTPException(*error)
        return response

    async def check(self,client):
        self.connection={'state':'checking','message':'正在检查 OpenList 连接'}
        try:
            status,_,profile=await self.authenticated(client,'GET','/api/me')
            if status!=200 or not isinstance(profile,dict):
                raise HTTPException(403,'OpenList 账号无法读取个人资料，请检查访问权限')
            if profile.get('role')==1:
                raise HTTPException(401,'OpenList 当前为访客，请保存管理员凭据以读取私人挂载')
            self.connection={'state':'connected','message':'OpenList 已连接'}
        except HTTPException as error:
            self.connection={'state':'error','message':error.detail}
        return self.status()

    async def save(self,client,username,password):
        credentials={'username':username,'password':password}
        async with self.lock:
            try:
                encrypted=dpapi(json.dumps(credentials,ensure_ascii=False).encode('utf-8'),True)
                previous=self.vault.read_bytes() if self.vault.is_file() else None
            except OSError:
                raise HTTPException(503,'无法用 Windows DPAPI 保存凭据，请检查当前系统和目录权限') from None
            token=await self.login(client,credentials)
            try:
                atomic_write(self.vault,encrypted)
                try:self.persist_token(token)
                except HTTPException:
                    if previous is None:self.vault.unlink(missing_ok=True)
                    else:atomic_write(self.vault,previous)
                    raise
            except OSError:
                raise HTTPException(503,'无法写入 OpenList 凭据，请检查本机目录权限') from None
            self.failure=None
            self.connection={'state':'connected','message':'凭据已加密保存，OpenList 已连接'}
            return self.status()

    async def delete(self):
        async with self.lock:
            self.persist_token('')
            try:self.vault.unlink(missing_ok=True)
            except OSError:
                raise HTTPException(503,'Windows 凭据文件暂时无法删除，请关闭占用后重试') from None
            self.failure=None
            self.connection={'state':'unchecked','message':'本机保存的 OpenList 凭据和 Token 已移除'}
            return self.status()
