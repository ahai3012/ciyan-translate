"""置顶可拖动浮窗：展示原文/译文，支持滚动、复制、关闭、Esc、错误重试。"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

LIGHT_BG = "#FFFFFF"
DARK_TEXT = "#1A1A1A"
MUTED_TEXT = "#666666"
ACCENT = "#2563EB"
ERROR_COLOR = "#DC2626"


class ResultPopup:
    """始终置顶的结果浮窗。所有 UI 更新必须在主线程调用。"""

    def __init__(
        self,
        root: tk.Tk,
        on_copy: Callable[[str], None],
        on_retry: Callable[[], None],
        on_close: Callable[[], None],
        on_settings: Callable[[], None] | None = None,
        position: str = "bottom-right",
    ) -> None:
        self.root = root
        self.on_copy = on_copy
        self.on_retry = on_retry
        self.on_close = on_close
        self.on_settings = on_settings
        self._translated = ""
        self._is_error = False
        self._visible = False

        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)  # 无边框，轻量浮窗
        self.window.attributes("-topmost", True)
        self.window.configure(bg=LIGHT_BG)
        self._position = position

        # 标题栏（拖动区）
        self.titlebar = tk.Frame(self.window, bg=ACCENT, height=32)
        self.titlebar.pack(fill=tk.X)
        self.titlebar.pack_propagate(False)
        self.title_label = tk.Label(
            self.titlebar, text="划词即译", fg="#FFFFFF", bg=ACCENT,
            font=("Microsoft YaHei UI", 10, "bold"), padx=10,
        )
        self.title_label.pack(side=tk.LEFT)
        close_btn = tk.Label(
            self.titlebar, text="✕", fg="#FFFFFF", bg=ACCENT,
            font=("Segoe UI", 12), padx=10, cursor="hand2",
        )
        close_btn.pack(side=tk.RIGHT)
        close_btn.bind("<Button-1>", lambda _: self.hide())
        self.titlebar.bind("<ButtonPress-1>", self._start_drag)
        self.titlebar.bind("<B1-Motion>", self._do_drag)

        # 方向标签
        self.direction = tk.Label(
            self.window, text="", fg=MUTED_TEXT, bg=LIGHT_BG,
            font=("Microsoft YaHei UI", 9), anchor=tk.W, padx=14,
        )
        self.direction.pack(fill=tk.X, pady=(8, 0))

        # 译文（可滚动）
        text_frame = tk.Frame(self.window, bg=LIGHT_BG, padx=14, pady=6)
        text_frame.pack(fill=tk.BOTH, expand=True)
        self.text = tk.Text(
            text_frame, wrap=tk.WORD, bg=LIGHT_BG, fg=DARK_TEXT,
            font=("Microsoft YaHei UI", 11), relief=tk.FLAT,
            height=6, width=42, spacing1=2, spacing3=2,
        )
        scrollbar = ttk.Scrollbar(text_frame, orient=tk.VERTICAL, command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.text.configure(state=tk.DISABLED)
        self._bind_mousewheel()

        # 底部操作栏
        action_bar = tk.Frame(self.window, bg=LIGHT_BG, pady=8)
        action_bar.pack(fill=tk.X, padx=14)
        self.retry_btn = ttk.Button(action_bar, text="重试", command=self._retry)
        self.copy_btn = ttk.Button(action_bar, text="复制译文", command=self._copy)
        self.copy_btn.pack(side=tk.LEFT)
        if on_settings is not None:
            self.settings_btn = ttk.Button(action_bar, text="设置", command=self._open_settings)
            self.settings_btn.pack(side=tk.RIGHT)

        self.window.bind("<Escape>", lambda _: self.hide())

    # ---------- 滚轮滚动 ----------
    def _bind_mousewheel(self) -> None:
        """译文区域及整个浮窗都支持滚轮滚动（Windows 用 delta，Linux 用 Button-4/5）。"""
        def on_wheel(event: tk.Event) -> str:
            delta = getattr(event, "delta", 0)
            if delta:
                steps = -1 if delta > 0 else 1
            else:
                steps = -1 if event.num == 4 else 1
            self.text.yview_scroll(steps, "units")
            return "break"

        self.text.bind("<MouseWheel>", on_wheel)
        self.text.bind("<Button-4>", on_wheel)
        self.text.bind("<Button-5>", on_wheel)
        # 鼠标停在标题栏/方向标签/按钮上时也能滚动译文
        self.window.bind("<MouseWheel>", on_wheel)
        self.window.bind("<Button-4>", on_wheel)
        self.window.bind("<Button-5>", on_wheel)

    # ---------- 拖动 ----------
    def _start_drag(self, event: tk.Event) -> None:
        self._drag_x = event.x
        self._drag_y = event.y

    def _do_drag(self, event: tk.Event) -> None:
        x = self.window.winfo_x() + event.x - self._drag_x
        y = self.window.winfo_y() + event.y - self._drag_y
        self.window.geometry(f"+{x}+{y}")

    # ---------- 按钮 ----------
    def _copy(self) -> None:
        if self._translated and not self._is_error:
            self.on_copy(self._translated)
            self.copy_btn.configure(text="已复制 ✓")
            self.window.after(1500, lambda: self.copy_btn.configure(text="复制译文"))

    def _retry(self) -> None:
        self.hide()
        self.on_retry()

    def _open_settings(self) -> None:
        if self.on_settings is not None:
            self.on_settings()

    def _set_text(self, content: str) -> None:
        self.text.configure(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.text.insert("1.0", content)
        self.text.configure(state=tk.DISABLED)

    # ---------- 对外接口 ----------
    def show_result(self, original: str, translated: str, source_lang: str, target_lang: str) -> None:
        self._translated = translated
        self._is_error = False
        self.direction.configure(text=f"{source_lang} → {target_lang}", fg=MUTED_TEXT)
        self.direction.pack(fill=tk.X)
        self.retry_btn.pack_forget()
        self.copy_btn.configure(text="复制译文")
        self.copy_btn.pack(side=tk.LEFT)
        self._set_text(translated)
        self._show_window()

    def show_error(self, original: str, message: str, can_retry: bool = True) -> None:
        self._translated = ""
        self._is_error = True
        self.direction.configure(text="翻译失败", fg=ERROR_COLOR)
        self._set_text(f"原文：{original}\n\n错误：{message}")
        self.copy_btn.pack_forget()
        if can_retry:
            self.retry_btn.pack(side=tk.LEFT)
        self._show_window()

    def show_loading(self) -> None:
        self._is_error = False
        self.direction.configure(text="翻译中…", fg=MUTED_TEXT)
        self._set_text("正在翻译，请稍候…")
        self.copy_btn.pack_forget()
        self.retry_btn.pack_forget()
        self._show_window()

    def _show_window(self) -> None:
        self.window.update_idletasks()
        w = self.window.winfo_width()
        h = self.window.winfo_height()
        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        if self._position == "bottom-right":
            x, y = screen_w - w - 24, screen_h - h - 48
        else:
            x, y = screen_w // 2 - w // 2, screen_h // 2 - h // 2
        if not self._visible:
            self.window.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.window.deiconify()
        self.window.lift()
        self.window.attributes("-topmost", True)
        self._visible = True

    def hide(self) -> None:
        self.window.withdraw()
        self._visible = False
        self.on_close()
