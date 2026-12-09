"""划词即译 - 主程序入口。

用法：
    python main.py                # 后台运行，全局热键 + 托盘
    python main.py --selftest     # 自检模式：无需 GUI 热键，打印链路状态
"""
from __future__ import annotations

import argparse
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox

from core.clipboard import ClipboardManager
from core.config import DEFAULTS, load_config, needs_setup
from core.detect import detect_direction, is_translatable
from core.engine import build_engine
from core.errors import EmptyTextError, TranslateError, TooLongTextError
from core.global_hotkey import HotkeyError, SystemHotkey
from core.hotkey import display_hotkey
from core.single_instance import SingleInstance
from ui.popup import ResultPopup
from ui.settings import SettingsWindow
from ui.tray import TrayIcon

# 热键/托盘回调线程 -> 主线程的安全队列
_events: queue.Queue = queue.Queue()


class App:
    def __init__(self, config: dict) -> None:
        self.config = config
        self._events = _events
        self.clipboard = ClipboardManager()
        self.engine = build_engine(config)
        self.root = tk.Tk()
        self.root.withdraw()  # 隐藏主窗口
        self.popup = ResultPopup(
            self.root,
            on_copy=self._on_copy,
            on_retry=self._on_retry,
            on_close=self._on_close,
            on_settings=self._open_settings_from_ui,
            position=config.get("window_position", "bottom-right"),
        )
        self.settings = SettingsWindow(
            self.root, config, on_saved=self._on_settings_saved,
            on_record_start=self._on_record_start,
            on_record_end=self._on_record_end,
        )
        self.tray = TrayIcon(self._events)
        self._translating = False  # 防止连按热键导致并发冲突
        self._recording = False  # 录制热键时忽略全局热键，避免误触发翻译
        self._hotkey = SystemHotkey(self._on_hotkey_trigger)
        self._register_hotkey(self.config.get("hotkey", DEFAULTS["hotkey"]))

    # ---------- 热键（系统级独占，优先于其他应用） ----------
    def _on_hotkey_trigger(self) -> None:
        # 运行在热键专属线程：只投递事件，不碰 tkinter
        if self._recording:
            return
        self._events.put(("translate", None))

    def _register_hotkey(self, combo: str) -> None:
        """注册热键；若被占用则回退默认组合，并提示用户。"""
        try:
            self._hotkey.register(combo)
            return
        except (HotkeyError, ValueError) as exc:
            reason = exc.message if isinstance(exc, HotkeyError) else str(exc)
        # 用户自定义键被占用：退回默认，保证工具仍可用
        fallback = DEFAULTS["hotkey"]
        try:
            self._hotkey.register(fallback)
            self._events.put((
                "warning",
                f"热键 {display_hotkey(combo)} {reason}，已临时改用默认键 {display_hotkey(fallback)}。请到设置里换一个。",
            ))
        except (HotkeyError, ValueError):
            self._events.put((
                "warning",
                f"热键 {display_hotkey(combo)} {reason}，默认键也被占用。请关闭占用它的程序后重试。",
            ))

    # ---------- 翻译链路 ----------
    def _translate(self) -> None:
        # 正在翻译时忽略新触发，避免多线程同时操作剪贴板导致数据错乱
        if self._translating:
            return
        self._translating = True
        self.root.after(0, lambda: self.popup.show_loading())

        def worker() -> None:
            original = ""
            try:
                try:
                    original = self.clipboard.capture()
                except (EmptyTextError,):
                    self._events.put(("error", ("", "请先选中文本（或手动复制后按热键）", False)))
                    return

                if not is_translatable(original):
                    self._events.put(("error", (original, "选中内容为空或纯符号，无需翻译", False)))
                    return
                if len(original) > self.config["max_chars"]:
                    raise TooLongTextError(self.config["max_chars"])

                source_lang, target_lang = detect_direction(original)
                translated = self.engine.translate(original, source_lang, target_lang)
                self._events.put(("result", (original, translated, source_lang, target_lang)))
            except TranslateError as exc:
                self._events.put(("error", (original, exc.user_message, True)))
            except Exception as exc:  # 兜底：任何异常都不能让工具挂掉
                self._events.put(("error", (original, f"未预期错误：{exc}", True)))
            finally:
                self._translating = False

        threading.Thread(target=worker, daemon=True).start()

    def _on_copy(self, text: str) -> None:
        try:
            self.clipboard.copy_translation(text)
        except TranslateError as exc:
            self._events.put(("error", ("", exc.user_message, False)))

    def _on_retry(self) -> None:
        self._translate()

    def _on_close(self) -> None:
        pass  # 浮窗关闭，主程序继续监听热键

    # ---------- 热键录制 ----------
    def _on_record_start(self) -> None:
        self._recording = True
        # 暂停系统级热键，否则它会截走按键导致录制 Listener 收不到
        self._hotkey.unregister()

    def _on_record_end(self) -> None:
        self._recording = False
        # 用当前配置重建；录制中用户可能按了 Esc 取消，故仍用原热键
        self._register_hotkey(self.config.get("hotkey", DEFAULTS["hotkey"]))

    # ---------- 设置 ----------
    def _open_settings(self) -> None:
        self.root.after(0, self.settings.show)

    def _open_settings_from_ui(self) -> None:
        # 浮窗按钮已在主线程，直接调用
        self.settings.show()

    def _on_settings_saved(self, new_config: dict) -> None:
        """设置保存后：能立即生效的立即生效，其余提示重启。"""
        self.config = new_config
        # 引擎、浮窗位置、超时等可立即生效
        self.engine = build_engine(new_config)
        self.popup._position = new_config.get("window_position", "bottom-right")
        # 热键改动需重新注册；录制时已暂停，这里按新配置恢复
        self._hotkey.unregister()
        self._register_hotkey(new_config.get("hotkey", DEFAULTS["hotkey"]))

    # ---------- 事件循环 ----------
    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                if kind == "translate":
                    self._translate()
                elif kind == "result":
                    self.popup.show_result(*payload)
                elif kind == "error":
                    self.popup.show_error(*payload)
                elif kind == "settings":
                    self._open_settings()
                elif kind == "warning":
                    # 主线程弹提示；messagebox 在此处不会阻塞事件队列太久
                    self.root.after(0, lambda m=payload: messagebox.showwarning("热键提示", m))
                elif kind == "quit":
                    self.stop()
                    return
        except queue.Empty:
            pass
        self.root.after(50, self._poll_events)

    def run(self) -> None:
        self.tray.start()
        self.root.after(50, self._poll_events)
        # 首次运行（还没有保存过配置）自动打开设置面板；保存一次后不再弹出
        if needs_setup():
            self.root.after(300, self.settings.show)
        try:
            self.root.mainloop()
        finally:
            self.stop()

    def stop(self) -> None:
        # 幂等：退出事件与 finally 都会调用，避免重复 stop 托盘/热键
        if getattr(self, "_stopped", False):
            return
        self._stopped = True
        self._hotkey.unregister()
        self.tray.stop()
        try:
            self.root.quit()
        except Exception:
            pass


def selftest(config: dict) -> int:
    """无 GUI 自检：验证配置、判向、引擎、剪贴板模块可用。"""
    print("[1/5] 配置加载 ... OK", f"(engine={config['engine']})")
    cases = [
        ("The build failed due to a missing dependency", ("EN", "ZH")),
        ("构建失败，缺少依赖", ("ZH", "EN")),
        ("中英 mixed text", ("ZH", "EN")),
        ("English text with 2027年1月21日 inside", ("EN", "ZH")),
    ]
    for text, expected in cases:
        actual = detect_direction(text)
        assert actual == expected, f"判向错误: {text} -> {actual}"
    print("[2/5] 中英判向 ... OK")

    engine = build_engine(config)
    result = engine.translate("The build failed", "EN", "ZH")
    assert result, "翻译结果为空"
    print(f"[3/5] 翻译引擎 ... OK ({result[:40]})")

    from core.settings_schema import FIELDS
    assert len(FIELDS) >= 6
    print(f"[4/5] 设置字段定义 ... OK ({len(FIELDS)} 项)")

    from core import autostart
    print(f"[5/5] 开机自启 ... {'已启用' if autostart.is_enabled() else '未启用'}")

    engine_name = config.get("engine")
    if engine_name == "deepl":
        print(f"      DeepL Key ... {'已配置' if config.get('deepl_api_key') else '未配置'}")
    elif engine_name == "mymemory":
        print("      MyMemory ... 免费接口，无需 Key")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="划词即译 - 跨 App 全局翻译工具")
    parser.add_argument("--selftest", action="store_true", help="无 GUI 自检模式")
    args = parser.parse_args()

    try:
        config = load_config()
    except TranslateError as exc:
        print(f"配置错误：{exc.user_message}", file=sys.stderr)
        return 1

    if args.selftest:
        return selftest(config)

    # 单实例：已有实例在跑则直接退出，不弹窗、不注册冲突热键
    instance = SingleInstance()
    if not instance.acquire():
        return 0

    try:
        App(config).run()
    finally:
        instance.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
