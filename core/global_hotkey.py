"""Windows 系统级全局热键（RegisterHotKey）。

与 pynput 的被动监听不同：注册成功后系统会在把按键投递给前台窗口之前
先处理本热键，不会同时触发浏览器等程序里的同名快捷键（相当于"权重最高"）。
若组合键已被其他程序注册，RegisterHotKey 会失败，据此向用户提示冲突。

仅在 Windows 下可用；非 Windows 导入不会报错，但 register() 返回明确失败。
"""
from __future__ import annotations

import ctypes
import threading
import uuid
from ctypes import wintypes
from typing import Callable

# --- Win32 常量 ---
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000  # 长按不重复触发
WM_HOTKEY = 0x0312
WM_DESTROY = 0x0002
WM_QUIT = 0x0012
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

_IS_WINDOWS = hasattr(ctypes, "windll")

if _IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WNDPROC = ctypes.WINFUNCTYPE(
        wintypes.LPARAM, wintypes.HWND, wintypes.UINT,
        wintypes.WPARAM, wintypes.LPARAM,
    )

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", ctypes.c_void_p),
            ("hIcon", ctypes.c_void_p),
            ("hCursor", ctypes.c_void_p),
            ("hbrBackground", ctypes.c_void_p),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", wintypes.WPARAM),
            ("lParam", wintypes.LPARAM),
            ("time", wintypes.DWORD),
            ("pt", wintypes.POINT),
        ]

    # 64 位下句柄/指针必须声明类型，否则会被 ctypes 默认 c_int 截断
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, ctypes.c_void_p, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.LONG
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = wintypes.LPARAM
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]


# pynput 风格键名 -> 虚拟键码
_MOD_KEYS = {
    "<ctrl>": MOD_CONTROL,
    "<shift>": MOD_SHIFT,
    "<alt>": MOD_ALT,
    "<cmd>": MOD_WIN,
}
_VK_KEYS = {
    "<space>": 0x20, "<enter>": 0x0D, "<tab>": 0x09,
    "<backspace>": 0x08, "<del>": 0x2E, "<esc>": 0x1B,
    "<insert>": 0x2D, "<home>": 0x24, "<end>": 0x23,
    "<pageup>": 0x21, "<pagedown>": 0x22,
    "<up>": 0x26, "<down>": 0x28, "<left>": 0x25, "<right>": 0x27,
}


def parse_combo(combo: str) -> tuple[int, int]:
    """把 '<ctrl>+<shift>+t' 解析成 (修饰键标志, 虚拟键码)。

    无法识别的键抛 ValueError，交由调用方提示用户。
    """
    if not isinstance(combo, str) or not combo.strip():
        raise ValueError("热键为空")

    mods = 0
    vk = 0
    for raw in combo.lower().split("+"):
        part = raw.strip()
        if not part:
            continue
        if part in _MOD_KEYS:
            mods |= _MOD_KEYS[part]
        elif part in _VK_KEYS:
            vk = _VK_KEYS[part]
        elif len(part) == 1 and part.isascii() and part.isalnum():
            vk = ord(part.upper())  # a-z / 0-9 的 VK 就是大写 ASCII 码
        elif part.startswith("<f") and part.endswith(">") and part[2:-1].isdigit():
            n = int(part[2:-1])
            if 1 <= n <= 12:
                vk = 0x70 + n - 1
        else:
            raise ValueError(f"不支持的按键：{part}")

    if not vk:
        raise ValueError("热键缺少主键（至少要有字母、数字或功能键）")
    return mods | MOD_NOREPEAT, vk


class HotkeyError(Exception):
    """热键注册失败，携带可直接展示给用户的说明。"""

    def __init__(self, message: str, code: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class SystemHotkey:
    """系统级独占热键。register() 成功后按键不再传给其他应用。

    回调运行在热键专属线程，请勿在其中直接操作 tkinter；
    主程序应把事件放进队列，由主线程消费。
    """

    def __init__(self, on_trigger: Callable[[], None]) -> None:
        self._on_trigger = on_trigger
        self._thread: threading.Thread | None = None
        self._hwnd: wintypes.HWND | None = None
        self._ready = threading.Event()
        self._error: HotkeyError | None = None
        self._stop_flag = threading.Event()
        self._class_name = ""
        self._wndproc_ref = None  # 保持回调引用，防止被 GC 回收

    @property
    def hwnd(self) -> int:
        return int(self._hwnd or 0)

    def register(self, combo: str) -> None:
        """注册热键；失败抛 HotkeyError。重复调用前须先 unregister()。"""
        if not _IS_WINDOWS:
            raise HotkeyError("系统级热键仅支持 Windows")
        if self._thread is not None and self._thread.is_alive():
            raise HotkeyError("热键已注册，请先注销")

        mods, vk = parse_combo(combo)  # 非法组合直接抛 ValueError
        self._ready.clear()
        self._error = None
        self._stop_flag.clear()
        self._class_name = f"CiyanHotkey_{uuid.uuid4().hex}"

        self._thread = threading.Thread(
            target=self._run, args=(mods, vk), name="ciyan-hotkey", daemon=True,
        )
        self._thread.start()
        self._ready.wait(timeout=5)
        if self._error is not None:
            err = self._error
            self._thread = None
            raise err

    def unregister(self) -> None:
        """注销热键并结束消息循环；幂等。"""
        if self._hwnd is not None and _IS_WINDOWS:
            try:
                user32.UnregisterHotKey(self._hwnd, 1)
            except Exception:
                pass
            try:
                user32.PostMessageW(self._hwnd, WM_DESTROY, 0, 0)
            except Exception:
                pass
        self._stop_flag.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2)
        self._thread = None
        self._hwnd = None

    # ---------- 热键线程内部 ----------
    def _run(self, mods: int, vk: int) -> None:
        try:
            wndclass = WNDCLASSW()
            wndclass.style = 0
            wndclass.lpfnWndProc = WNDPROC(self._wndproc)
            wndclass.cbClsExtra = 0
            wndclass.cbWndExtra = 0
            wndclass.hInstance = kernel32.GetModuleHandleW(None)
            wndclass.hIcon = None
            wndclass.hCursor = None
            wndclass.hbrBackground = None
            wndclass.lpszMenuName = None
            wndclass.lpszClassName = self._class_name
            self._wndproc_ref = wndclass.lpfnWndProc
            user32.RegisterClassW(ctypes.byref(wndclass))

            hwnd = user32.CreateWindowExW(
                0, self._class_name, "ciyan-hotkey", 0,
                0, 0, 0, 0, 0, 0, wndclass.hInstance, None,
            )
            if not hwnd:
                raise HotkeyError("创建热键窗口失败")
            self._hwnd = hwnd

            if not user32.RegisterHotKey(hwnd, 1, mods, vk):
                code = ctypes.get_last_error()
                if code == ERROR_HOTKEY_ALREADY_REGISTERED:
                    raise HotkeyError("这个组合键已被其他程序占用，请换一个", code)
                raise HotkeyError(f"热键注册失败（错误码 {code}）", code)

            self._ready.set()
            self._message_loop()
        except HotkeyError as exc:
            self._error = exc
            self._ready.set()
        except Exception as exc:
            self._error = HotkeyError(f"热键初始化失败：{exc}")
            self._ready.set()
        finally:
            if self._hwnd is not None:
                try:
                    user32.DestroyWindow(self._hwnd)
                except Exception:
                    pass

    def _message_loop(self) -> None:
        msg = MSG()
        while not self._stop_flag.is_set():
            got = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if got <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_HOTKEY:
            if not self._stop_flag.is_set():
                try:
                    self._on_trigger()
                except Exception:
                    pass  # 回调异常绝不能打断系统消息循环
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
