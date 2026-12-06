"""可视化设置面板：按 FIELDS 定义自动生成控件。

新增设置项只需改 core/settings_schema.py，本文件无需改动。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable

from pynput import keyboard

from core import autostart
from core.config import save_config
from core.hotkey import conflict_warning, display_hotkey, format_hotkey, pynput_key_name
from core.settings_schema import FIELDS, Spec

LIGHT_BG = "#F7F8FA"
CARD_BG = "#FFFFFF"
DARK_TEXT = "#1A1A1A"
MUTED_TEXT = "#666666"
ACCENT = "#2563EB"


class SettingsWindow:
    def __init__(
        self,
        root: tk.Tk,
        config: dict[str, Any],
        on_saved: Callable[[dict[str, Any]], None],
        on_record_start: Callable[[], None] | None = None,
        on_record_end: Callable[[], None] | None = None,
    ) -> None:
        self.root = root
        self.config = config
        self.on_saved = on_saved
        self._vars: dict[str, tk.Variable] = {}
        self._display_vars: dict[str, tk.StringVar] = {}  # choice 的显示文本变量
        self._hotkey_buttons: dict[str, ttk.Button] = {}
        self._recording_key: str | None = None
        self._record_parts: set[str] = set()
        self._record_listener: keyboard.Listener | None = None
        self._on_record_start = on_record_start
        self._on_record_end = on_record_end
        self._restart_needed = False

        self.window = tk.Toplevel(root)
        self.window.title("划词即译 - 设置")
        self.window.geometry("540x640")
        self.window.minsize(460, 420)
        self.window.resizable(True, True)
        self.window.configure(bg=LIGHT_BG)
        # 不使用 transient：主窗口是 withdraw 状态，transient 会导致本窗口也无法显示
        self.window.withdraw()
        self.window.protocol("WM_DELETE_WINDOW", self.hide)  # 点 ✕ 只隐藏，不退出程序

        # 标题栏（标准窗口装饰由系统提供；这里是品牌条）
        header = tk.Frame(self.window, bg=ACCENT, height=48)
        header.pack(side=tk.TOP, fill=tk.X)
        header.pack_propagate(False)
        tk.Label(
            header, text="划词即译 · 设置", fg="#FFFFFF", bg=ACCENT,
            font=("Microsoft YaHei UI", 13, "bold"),
        ).pack(side=tk.LEFT, padx=16)

        # 底部操作栏：先 pack 到底部，保证固定可见、不被滚动区覆盖
        footer = tk.Frame(self.window, bg=LIGHT_BG, pady=12, padx=16)
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        self.status_label = tk.Label(
            footer, text="", fg=MUTED_TEXT, bg=LIGHT_BG,
            font=("Microsoft YaHei UI", 9), anchor=tk.W,
        )
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(footer, text="取消", command=self.hide).pack(side=tk.RIGHT, padx=6)
        self.save_btn = ttk.Button(footer, text="保存", command=self._save)
        self.save_btn.pack(side=tk.RIGHT)

        # 滚动容器：占据 header 与 footer 之间的空间
        container = tk.Frame(self.window, bg=LIGHT_BG)
        container.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(container, bg=LIGHT_BG, highlightthickness=0)
        self.canvas = canvas
        scrollbar = ttk.Scrollbar(container, orient=tk.VERTICAL, command=canvas.yview)
        self.form = tk.Frame(canvas, bg=LIGHT_BG, padx=16, pady=12)
        self.form.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.form, anchor=tk.NW)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._build_fields()
        self._bind_mousewheel()
        self.window.bind("<Escape>", lambda e: self.hide())

    # ---------- 滚轮滚动 ----------
    def _bind_mousewheel(self) -> None:
        """让设置面板支持鼠标滚轮（Windows 用 delta，Linux 用 Button-4/5）。"""
        def on_wheel(event: tk.Event) -> str:
            delta = getattr(event, "delta", 0)
            if delta:
                steps = -1 if delta > 0 else 1
            else:
                steps = -1 if event.num == 4 else 1
            self.canvas.yview_scroll(steps, "units")
            return "break"  # 阻止 Combobox 等控件把滚轮当成改值操作

        # 绑定到顶层窗口，覆盖窗口内所有子控件（含输入框、下拉框）
        self.window.bind("<MouseWheel>", on_wheel)
        self.window.bind("<Button-4>", on_wheel)
        self.window.bind("<Button-5>", on_wheel)

    # ---------- 热键录制 ----------
    def _start_record(self, key: str) -> None:
        """点击按钮后进入录制态：用全局 Listener 捕获按键，不受焦点影响。"""
        if self._recording_key is not None:
            self._stop_record()
        self._recording_key = key
        self._record_parts = set()
        btn = self._hotkey_buttons[key]
        btn.configure(text="请按下组合键…（Esc 取消）")
        if self._on_record_start is not None:
            self._on_record_start()

        listener = keyboard.Listener(
            on_press=self._on_record_press,
            on_release=self._on_record_release,
        )
        self._record_listener = listener
        listener.start()

    def _on_record_press(self, raw_key) -> None:
        """pynput 回调线程：累积按键，非修饰键按下即完成。"""
        if self._recording_key is None:
            return
        part = pynput_key_name(raw_key)
        if part is None:
            return
        if part == "<esc>":
            self.root.after(0, lambda: self._finish_record(None))
            return
        self._record_parts.add(part)
        if part not in {k for k in ("<ctrl>", "<shift>", "<alt>", "<cmd>")}:
            combo = format_hotkey(self._record_parts)
            self.root.after(0, lambda c=combo: self._finish_record(c))

    def _on_record_release(self, raw_key) -> None:
        pass  # 组合键在按下时即完成，无需等待松开

    def _finish_record(self, combo: str | None) -> None:
        """主线程：更新界面与变量（所有 tkinter 操作必须在主线程）。"""
        if self._recording_key is None:
            return
        key = self._recording_key
        self._stop_record()
        if combo is None:
            self._hotkey_buttons[key].configure(text=display_hotkey(self._vars[key].get()))
        else:
            self._vars[key].set(combo)
            self._hotkey_buttons[key].configure(text=display_hotkey(combo))

    def _stop_record(self) -> None:
        if self._recording_key is None:
            return
        self._recording_key = None
        if self._record_listener is not None:
            try:
                self._record_listener.stop()
            except Exception:
                pass
            self._record_listener = None
        if self._on_record_end is not None:
            self._on_record_end()

    # ---------- 字段生成 ----------
    def _build_fields(self) -> None:
        for spec in FIELDS:
            card = tk.Frame(self.form, bg=CARD_BG, padx=12, pady=10)
            card.pack(fill=tk.X, pady=4)

            top = tk.Frame(card, bg=CARD_BG)
            top.pack(fill=tk.X)
            tk.Label(
                top, text=spec.label, fg=DARK_TEXT, bg=CARD_BG,
                font=("Microsoft YaHei UI", 10, "bold"),
            ).pack(side=tk.LEFT)
            if spec.kind == "toggle":
                var = tk.BooleanVar(value=bool(self.config.get(spec.key, spec.default)))
                ttk.Checkbutton(top, variable=var).pack(side=tk.RIGHT)
            elif spec.kind == "hotkey":
                var = tk.StringVar(value=str(self.config.get(spec.key, spec.default)))
                btn = ttk.Button(
                    card, text=display_hotkey(var.get()), command=lambda k=spec.key: self._start_record(k)
                )
                btn.pack(fill=tk.X, pady=(6, 0))
                self._hotkey_buttons[spec.key] = btn
            elif spec.kind == "choice":
                var = tk.StringVar(value=str(self.config.get(spec.key, spec.default)))
                values = [v for v, _ in spec.options]
                labels = {v: label for v, label in spec.options}
                display = tk.StringVar(value=labels.get(var.get(), var.get()))
                combo = ttk.Combobox(
                    card, textvariable=display, values=[label for _, label in spec.options],
                    state="readonly",
                )
                combo.pack(fill=tk.X, pady=(6, 0))
                combo.bind(
                    "<<ComboboxSelected>>",
                    lambda e, v=var, d=display, m=labels: v.set(
                        next((key for key, text in m.items() if text == d.get()), v.get())
                    ),
                )
            elif spec.kind == "number":
                var = tk.StringVar(value=str(self.config.get(spec.key, spec.default)))
                ttk.Entry(card, textvariable=var).pack(fill=tk.X, pady=(6, 0))
            else:  # text / password
                var = tk.StringVar(value=str(self.config.get(spec.key, spec.default)))
                ttk.Entry(
                    card, textvariable=var,
                    show="*" if spec.kind == "password" else None,
                ).pack(fill=tk.X, pady=(6, 0))

            self._vars[spec.key] = var
            if spec.kind == "choice":
                self._display_vars[spec.key] = display
            if spec.hint:
                tk.Label(
                    card, text=spec.hint, fg=MUTED_TEXT, bg=CARD_BG,
                    font=("Microsoft YaHei UI", 8), wraplength=460, justify=tk.LEFT,
                ).pack(fill=tk.X, pady=(4, 0))

    # ---------- 保存 ----------
    def _save(self) -> None:
        updated = dict(self.config)
        for spec in FIELDS:
            var = self._vars[spec.key]
            raw = var.get()
            if spec.kind == "number":
                try:
                    value = int(raw)
                except ValueError:
                    messagebox.showerror("输入错误", f"{spec.label} 必须是数字", parent=self.window)
                    return
            elif spec.kind == "toggle":
                value = bool(raw)
            else:
                value = str(raw).strip()
            if updated.get(spec.key) != value and spec.restart_required:
                self._restart_needed = True
            updated[spec.key] = value

        # 独占式热键会截走组合键：仅当热键被改动时才提示冲突，不打扰未改动的用户
        new_hotkey = updated.get("hotkey", "")
        if new_hotkey != self.config.get("hotkey", ""):
            warning = conflict_warning(new_hotkey)
            if warning and not messagebox.askyesno(
                "热键冲突提醒",
                f"{warning}\n\n本工具会独占这个组合键。仍要保存吗？",
                parent=self.window,
            ):
                return

        # 开机自启：Toggle 复选框直接改注册表
        try:
            autostart.set_enabled(bool(self._vars["autostart"].get()))
        except RuntimeError as exc:
            messagebox.showerror("设置失败", str(exc), parent=self.window)
            return

        try:
            save_config(updated)
        except Exception as exc:
            messagebox.showerror("保存失败", f"无法保存配置：{exc}", parent=self.window)
            return

        self.config = updated
        self.on_saved(updated)
        # 即时反馈：底部状态栏提示，不弹窗打断；保留窗口让用户继续调整
        need_restart = self._restart_needed
        self._restart_needed = False
        msg = "✓ 已保存 · 部分设置需重启程序生效" if need_restart else "✓ 已保存 · 设置已生效"
        self.status_label.configure(text=msg, fg="#16A34A")
        self.window.after(4000, lambda: self.status_label.configure(text="", fg=MUTED_TEXT))

    def show(self) -> None:
        # 刷新字段值（外部可能改过配置）
        for spec in FIELDS:
            var = self._vars.get(spec.key)
            if var is None:
                continue
            value = self.config.get(spec.key, spec.default)
            if spec.kind == "choice":
                # value var 存实际值，display var 存下拉显示文本
                var.set(str(value))
                display_var = self._display_vars.get(spec.key)
                if display_var is not None:
                    labels = {v: label for v, label in spec.options}
                    display_var.set(labels.get(str(value), str(value)))
            else:
                var.set(value)
            if spec.kind == "hotkey":
                self._hotkey_buttons[spec.key].configure(text=display_hotkey(str(value)))

        first_open = not bool(self.window.winfo_ismapped())
        if first_open:
            # 首次打开：居中显示
            self.window.update_idletasks()
            w, h = self.window.winfo_width(), self.window.winfo_height()
            x = (self.window.winfo_screenwidth() - w) // 2
            y = (self.window.winfo_screenheight() - h) // 2
            self.window.geometry(f"+{max(0, x)}+{max(0, y)}")

        self.window.deiconify()
        self.window.lift()
        self.window.attributes("-topmost", True)  # 保持置顶，避免沉到其他窗口底下
        self.window.focus_force()  # 主动抢焦点，用户立刻能操作

    def hide(self) -> None:
        self._stop_record()
        self.window.withdraw()
