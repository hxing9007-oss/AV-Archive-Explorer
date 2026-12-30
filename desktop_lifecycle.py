"""Windows 后端进程归属：桌面进程退出后由操作系统回收自己的服务。"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import os


class _BasicLimits(ctypes.Structure):
    _fields_=[('PerProcessUserTimeLimit',ctypes.c_int64),('PerJobUserTimeLimit',ctypes.c_int64),
              ('LimitFlags',wintypes.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),
              ('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',wintypes.DWORD),
              ('Affinity',ctypes.c_size_t),('PriorityClass',wintypes.DWORD),('SchedulingClass',wintypes.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_=[(name,ctypes.c_uint64) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]


class _ExtendedLimits(ctypes.Structure):
    _fields_=[('BasicLimitInformation',_BasicLimits),('IoInfo',_IoCounters),
              ('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),
              ('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]


class BackendJob:
    def __init__(self):
        if os.name!='nt':raise RuntimeError('桌面后端进程管理需要 Windows')
        self.kernel=ctypes.WinDLL('kernel32',use_last_error=True);self.handle=None
        for name,args,result in (
            ('CreateJobObjectW',[ctypes.c_void_p,wintypes.LPCWSTR],wintypes.HANDLE),
            ('SetInformationJobObject',[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD],wintypes.BOOL),
            ('AssignProcessToJobObject',[wintypes.HANDLE,wintypes.HANDLE],wintypes.BOOL),
            ('IsProcessInJob',[wintypes.HANDLE,wintypes.HANDLE,ctypes.POINTER(wintypes.BOOL)],wintypes.BOOL),
            ('OpenProcess',[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD],wintypes.HANDLE),
            ('CloseHandle',[wintypes.HANDLE],wintypes.BOOL)):
            fn=getattr(self.kernel,name);fn.argtypes=args;fn.restype=result
        handle=self.kernel.CreateJobObjectW(None,None)
        if not handle:raise ctypes.WinError(ctypes.get_last_error())
        info=_ExtendedLimits()
        # 后端及其 Python 启动器属于同一个组；不涉及已经运行的迅雷或其他应用。
        info.BasicLimitInformation.LimitFlags=0x2000
        if not self.kernel.SetInformationJobObject(handle,9,ctypes.byref(info),ctypes.sizeof(info)):
            error=ctypes.get_last_error();self.kernel.CloseHandle(handle);raise ctypes.WinError(error)
        self.handle=handle
    def attach(self,pid):
        if not self.handle:raise RuntimeError('后端进程组已经关闭')
        process=self.kernel.OpenProcess(0x0100|0x0001|0x1000,False,int(pid))
        if not process:raise ctypes.WinError(ctypes.get_last_error())
        try:
            attached=wintypes.BOOL()
            if self.kernel.IsProcessInJob(process,self.handle,ctypes.byref(attached)) and attached.value:return
            if not self.kernel.AssignProcessToJobObject(self.handle,process):raise ctypes.WinError(ctypes.get_last_error())
        finally:self.kernel.CloseHandle(process)
    def close(self):
        handle=self.handle;self.handle=None
        if handle:self.kernel.CloseHandle(handle)
