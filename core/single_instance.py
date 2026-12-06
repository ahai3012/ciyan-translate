"""单实例锁：确保同一时间只有一个程序实例运行。

基于 Windows 命名 Mutex，进程退出时系统自动释放，不会留下锁文件。
"""
from __future__ import annotations

import win32api
import win32event
import winerror

# Local\\ 前缀表示仅当前会话可见；版本号便于以后强制区分新旧实例
_MUTEX_NAME = r"Local\CiyanTranslate_SingleInstance_v1"


class SingleInstance:
    def __init__(self, name: str = _MUTEX_NAME) -> None:
        self._name = name
        self._handle: int | None = None

    def acquire(self) -> bool:
        """获取锁。返回 True 表示本进程是唯一实例。"""
        handle = win32event.CreateMutex(None, True, self._name)
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            # 已有实例持有：关闭刚拿到的句柄，不当所有者
            try:
                win32api.CloseHandle(handle)
            except Exception:
                pass
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            win32event.ReleaseMutex(self._handle)
        except Exception:
            pass
        try:
            win32api.CloseHandle(self._handle)
        except Exception:
            pass
        self._handle = None
