"""Coordinate short R18 reader sessions and crash-safe database replacement."""
from contextlib import contextmanager
from pathlib import Path
from threading import Condition
import os,time

_condition=Condition();_readers=0;_writing=False

@contextmanager
def access(exclusive=False,timeout=30):
    global _readers,_writing
    end=time.monotonic()+timeout
    with _condition:
        while _writing or exclusive and _readers:
            left=end-time.monotonic()
            if left<=0:raise TimeoutError('R18 数据库仍被读取，请稍后重试更新')
            _condition.wait(min(left,.2))
        if exclusive:_writing=True
        else:_readers+=1
    try:yield
    finally:
        with _condition:
            if exclusive:_writing=False
            else:_readers-=1
            _condition.notify_all()

@contextmanager
def process_lock(path):
    """OS releases this lock on process exit, including abnormal shutdown."""
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0,2)
        if not handle.tell():handle.write(b'0');handle.flush()
        handle.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise RuntimeError('另一个进程正在更新 R18 数据库') from None
        try:yield
        finally:
            handle.seek(0)
            if os.name=='nt':msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle,fcntl.LOCK_UN)
