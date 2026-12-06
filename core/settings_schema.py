"""设置面板字段定义（数据驱动）。

新增一个设置项 = 在 FIELDS 里加一条 Spec，UI 自动生成控件，无需改界面代码。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Spec:
    key: str
    label: str
    kind: str  # text | password | number | choice | toggle | hotkey
    default: Any = ""
    options: tuple[tuple[str, str], ...] = ()  # choice 用：(值, 显示文本)
    hint: str = ""
    action: Callable[[bool], None] | None = None  # toggle 用：开关回调
    restart_required: bool = False  # 改动后是否需重启生效


FIELDS: tuple[Spec, ...] = (
    Spec(
        key="hotkey",
        label="翻译热键",
        kind="hotkey",
        default="<ctrl>+<shift>+t",
        hint="点击按钮后按下组合键（Esc 取消）",
        restart_required=True,
    ),
    Spec(
        key="engine",
        label="翻译引擎",
        kind="choice",
        default="mymemory",
        options=(
            ("mymemory", "MyMemory（免费，无需 Key）"),
            ("deepl", "DeepL API Free（需 Key）"),
            ("mock", "Mock（仅测试）"),
        ),
        restart_required=True,
    ),
    Spec(
        key="deepl_api_key",
        label="DeepL API Key",
        kind="password",
        default="",
        hint="切换 DeepL 时填写；也可用环境变量 DEEPL_API_KEY",
        restart_required=True,
    ),
    Spec(
        key="timeout",
        label="请求超时（秒）",
        kind="number",
        default=5,
        restart_required=True,
    ),
    Spec(
        key="max_chars",
        label="最大字符数",
        kind="number",
        default=5000,
        hint="超过此长度不发送请求",
        restart_required=True,
    ),
    Spec(
        key="window_position",
        label="浮窗初始位置",
        kind="choice",
        default="bottom-right",
        options=(("bottom-right", "右下角"), ("center", "屏幕中央")),
    ),
    Spec(
        key="autostart",
        label="开机自动启动",
        kind="toggle",
        default=False,
        hint="登录 Windows 后自动运行",
    ),
)
