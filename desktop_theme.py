"""Keep the native Windows frame aligned with the library's dark palette."""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import logging
import os

log=logging.getLogger(__name__)


def colorref(hex_color):
    value=hex_color.lstrip('#')
    red,green,blue=(int(value[i:i+2],16) for i in (0,2,4))
    return red|(green<<8)|(blue<<16)


class WindowFrameTheme:
    def __init__(self,window):
        self.window=window;self.hwnd=None;self.native=None;self.system_events=None
        self.closed=False;self.dwm=None;self.results={};self.bindings=[]

    def attach(self,*_):
        if self.closed or os.name!='nt':return
        try:
            native=self.window.native
            self.hwnd=int(native.Handle.ToInt64())
            if self.dwm is None:
                self.dwm=ctypes.WinDLL('dwmapi',use_last_error=True)
                self.dwm.DwmSetWindowAttribute.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
                self.dwm.DwmSetWindowAttribute.restype=ctypes.c_long
            self.apply()
            if self.native is not None:return
            self.native=native
            # pywebview follows the OS theme. Reapply our app-specific palette
            # after its handler, without altering the user's Windows settings.
            from Microsoft.Win32 import SystemEvents
            self.system_events=SystemEvents
            for owner,event,handler in ((native,'Activated',self.apply),(native,'HandleCreated',self.attach),(SystemEvents,'UserPreferenceChanged',self.apply)):
                try:
                    getattr(owner,event).__iadd__(handler)
                    self.bindings.append((owner,event,handler))
                except Exception:log.debug('Native theme event unavailable: %s',event)
        except Exception:
            log.warning('Native window theme could not be applied',exc_info=True)

    def apply(self,*_):
        if self.closed or not self.hwnd or self.dwm is None:return
        values={20:1,34:colorref('#304044'),35:colorref('#141d20'),36:colorref('#e9efed')}
        for attribute,number in values.items():
            value=wintypes.DWORD(number)
            try:self.results[attribute]=self.dwm.DwmSetWindowAttribute(self.hwnd,attribute,ctypes.byref(value),ctypes.sizeof(value))==0
            except (OSError,ValueError):self.results[attribute]=False

    def close(self,*_):
        if self.closed:return
        self.closed=True
        for owner,event,handler in reversed(self.bindings):
            try:getattr(owner,event).__isub__(handler)
            except Exception:pass
        self.bindings.clear();self.native=None;self.system_events=None;self.hwnd=None
