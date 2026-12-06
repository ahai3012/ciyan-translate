"""开机自启：读写 Windows 注册表 Run 键。

打包后启动命令为 exe 路径；开发模式为 pythonw + 脚本路径（无黑窗口）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import winreg

_APP_NAME = "CiyanTranslate"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'
    # 开发模式：用 pythonw.exe 避免黑窗口
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else Path(sys.executable)
    script = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{interpreter}" "{script}"'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, _APP_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def enable() -> None:
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, _APP_NAME, 0, winreg.REG_SZ, _launch_command())
    except OSError as exc:
        raise RuntimeError(f"设置开机自启失败：{exc}") from exc


def disable() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, _APP_NAME)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise RuntimeError(f"取消开机自启失败：{exc}") from exc


def set_enabled(enabled: bool) -> None:
    if enabled:
        enable()
    else:
        disable()
