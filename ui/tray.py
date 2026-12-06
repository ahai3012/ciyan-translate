"""系统托盘图标：右键菜单「打开设置 / 退出」。

pystray 在独立线程运行，菜单回调通过 queue 通知主线程操作 tkinter。
"""
from __future__ import annotations

import queue
import threading

import pystray
from PIL import Image, ImageDraw
from pystray import MenuItem, Menu


def _make_icon() -> Image.Image:
    """生成一个简易图标：蓝底白字「译」。"""
    size = 64
    image = Image.new("RGBA", (size, size), (37, 99, 235, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, size - 3, size - 3), radius=12, fill=(37, 99, 235, 255))
    # 用简单几何图形表示「翻译」：两个箭头
    draw.line((16, 24, 44, 24), fill="white", width=4)
    draw.polygon([(44, 24), (38, 18), (38, 30)], fill="white")
    draw.line((48, 42, 20, 42), fill="white", width=4)
    draw.polygon([(20, 42), (26, 36), (26, 48)], fill="white")
    return image


class TrayIcon:
    def __init__(self, events: queue.Queue) -> None:
        self.events = events
        self._icon: pystray.Icon | None = None
        self._thread: threading.Thread | None = None

    def _on_settings(self, icon=None, item=None) -> None:
        self.events.put(("settings", None))

    def _on_quit(self, icon=None, item=None) -> None:
        self.events.put(("quit", None))

    def start(self) -> None:
        menu = Menu(
            MenuItem("打开设置", self._on_settings, default=True),  # Windows 单击图标即触发
            MenuItem("退出", self._on_quit),
        )
        self._icon = pystray.Icon(
            "ciyan-translate", _make_icon(), "划词即译（单击打开设置）", menu
        )

        def run() -> None:
            if self._icon is not None:
                self._icon.run()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
