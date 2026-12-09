"""剪贴板管理：捕获选区文本 + 保存/还原原剪贴板（不破坏用户数据）。

核心链路（P0-1）：
1. 触发热键 -> 读当前剪贴板的格式列表（不读大对象数据）
2. 总是模拟 Ctrl+C 取当前选区
3. 取到文本后，还原用户原剪贴板
4. 翻译完成，用户主动点"复制译文"才覆盖剪贴板

性能与安全：
- 只读文本格式的数据，图片/文件等非文本格式只识别类型、不读取内容
- 文本快照只保存纯文本，避免大对象占用内存
- 非文本剪贴板（图片/文件）不模拟 Ctrl+C，避免破坏用户数据
"""
from __future__ import annotations

import time

import win32api
import win32clipboard as clip
import win32con
from pynput.keyboard import Controller as KeyController
from pynput.keyboard import Key

from .errors import CaptureError, EmptyTextError, NonTextClipboardError

# 按优先级排序：优先 Unicode 文本
_TEXT_FORMATS = (win32con.CF_UNICODETEXT, win32con.CF_TEXT, win32con.CF_OEMTEXT)
_NON_TEXT_FORMATS = {
    win32con.CF_BITMAP: "图片",
    win32con.CF_DIB: "图片",          # 截图工具最常见格式
    win32con.CF_DIBV5: "图片",
    win32con.CF_TIFF: "图片",
    win32con.CF_METAFILEPICT: "图片",
    win32con.CF_ENHMETAFILE: "增强图元文件",  # 14，注意不是 15
    win32con.CF_HDROP: "文件",        # 15
    win32con.CF_DSPBITMAP: "图片",    # 130
    0x0009: "图片",  # CF_PALETTE，位图调色板，通常伴随图片出现
}
# 超过此长度的文本不读取，避免超大剪贴板卡死
_MAX_TEXT_CHARS = 200_000


class ClipboardManager:
    def __init__(self) -> None:
        self._keyboard = KeyController()
        self._snapshot: dict[int, str | bytes] | None = None

    # ---------- 底层读写 ----------

    @staticmethod
    def _open() -> None:
        for _ in range(5):
            try:
                clip.OpenClipboard()
                return
            except Exception:
                time.sleep(0.05)
        raise CaptureError()

    @staticmethod
    def _close() -> None:
        try:
            clip.CloseClipboard()
        except Exception:
            pass

    @staticmethod
    def _sequence() -> int:
        try:
            return win32api.GetClipboardSequenceNumber()
        except Exception:
            return -1

    def _read_formats(self) -> set[int]:
        """只枚举格式编号，不读取任何数据（性能关键）。"""
        self._open()
        try:
            result: set[int] = set()
            fmt = 0
            while True:
                fmt = clip.EnumClipboardFormats(fmt)
                if fmt == 0:
                    break
                result.add(fmt)
            return result
        finally:
            self._close()

    def _read_text(self, formats: set[int]) -> str | None:
        """只读取文本格式的数据，并限制最大长度。"""
        self._open()
        try:
            for fmt in _TEXT_FORMATS:
                if fmt not in formats:
                    continue
                try:
                    data = clip.GetClipboardData(fmt)
                except Exception:
                    continue
                if isinstance(data, str):
                    if data.strip():
                        return data[:_MAX_TEXT_CHARS]
                elif isinstance(data, bytes):
                    try:
                        decoded = data.decode(
                            "utf-8" if fmt != win32con.CF_TEXT else "gbk", errors="replace"
                        )
                        if decoded.strip():
                            return decoded[:_MAX_TEXT_CHARS]
                    except Exception:
                        continue
            return None
        finally:
            self._close()

    @staticmethod
    def _non_text_kind(formats: set[int]) -> str | None:
        for fmt in _NON_TEXT_FORMATS:
            if fmt in formats:
                return _NON_TEXT_FORMATS[fmt]
        return None

    def _save_text_snapshot(self, formats: set[int]) -> None:
        """只保存文本数据用于还原，不保存图片/文件等大对象。"""
        snapshot: dict[int, str | bytes] = {}
        self._open()
        try:
            for fmt in _TEXT_FORMATS:
                if fmt not in formats:
                    continue
                try:
                    data = clip.GetClipboardData(fmt)
                except Exception:
                    continue
                if isinstance(data, (str, bytes)):
                    snapshot[fmt] = data
        finally:
            self._close()
        self._snapshot = snapshot or None

    def _restore_snapshot(self) -> None:
        """尽力还原原剪贴板文本。"""
        if self._snapshot is None:
            return
        try:
            self._open()
            try:
                clip.EmptyClipboard()
                for fmt, data in self._snapshot.items():
                    try:
                        clip.SetClipboardData(fmt, data)
                    except Exception:
                        continue
            finally:
                self._close()
        except Exception:
            pass  # 还原失败不影响主流程
        finally:
            self._snapshot = None

    def _simulate_copy(self) -> bool:
        """模拟 Ctrl+C，返回剪贴板是否发生变化。"""
        before = self._sequence()
        try:
            self._keyboard.press(Key.ctrl)
            self._keyboard.press("c")
            self._keyboard.release("c")
            self._keyboard.release(Key.ctrl)
        except Exception as exc:
            raise CaptureError(f"模拟复制失败：{exc}") from exc

        for _ in range(20):  # 最多等 1 秒
            time.sleep(0.05)
            if self._sequence() != before:
                return True
        return False

    # ---------- 对外接口 ----------

    def capture(self) -> str:
        """捕获当前选区/剪贴板文本，并立即还原用户原剪贴板。

        核心链路：总是先模拟 Ctrl+C 取当前选区（用户按热键的典型场景）。
        仅当 Ctrl+C 未改变剪贴板（无选区 / App 不支持复制）时，
        才回退使用剪贴板原有文本（用户手动复制后按热键的场景）。
        """
        formats = self._read_formats()

        # 非文本剪贴板：不模拟 Ctrl+C，避免覆盖后无法还原图片/文件
        kind = self._non_text_kind(formats)
        if kind:
            raise NonTextClipboardError()

        self._save_text_snapshot(formats)
        clipboard_text = self._read_text(formats)  # 回退用，绝不当作首选

        try:
            changed = self._simulate_copy()
        except CaptureError:
            self._restore_snapshot()
            raise

        if changed:
            # Ctrl+C 改变了剪贴板 => 拿到的就是当前选区
            new_formats = self._read_formats()
            selected_text = self._read_text(new_formats)
            if selected_text is None:
                self._restore_snapshot()
                new_kind = self._non_text_kind(new_formats)
                if new_kind:
                    raise NonTextClipboardError()
                raise EmptyTextError()
            result = selected_text
        else:
            # 无选区或 App 不支持复制 => 回退到用户手动复制的剪贴板内容
            result = clipboard_text

        self._restore_snapshot()

        if result is None:
            raise EmptyTextError()

        return result

    def copy_translation(self, text: str) -> None:
        """用户主动复制译文：此时允许覆盖剪贴板。"""
        try:
            self._open()
            try:
                clip.EmptyClipboard()
                clip.SetClipboardData(win32con.CF_UNICODETEXT, text)
            finally:
                self._close()
        except Exception as exc:
            raise CaptureError(f"复制译文失败：{exc}") from exc
