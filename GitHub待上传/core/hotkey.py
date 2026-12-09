"""热键录制：用 pynput 捕获按键，生成 GlobalHotKeys 格式的字符串。"""
from __future__ import annotations

_ORDER = {"<ctrl>": 0, "<shift>": 1, "<alt>": 2, "<cmd>": 3}
_MODIFIERS = set(_ORDER)

# pynput Key 对象 -> pynput 键名
# Windows 上 pynput 常把修饰键报告成带左右后缀的名字（如 alt_l / shift_r），
# 这些都要归一到同一个修饰键，否则录制时会把 Alt、Ctrl 等直接丢掉。
_PYNPUT_KEYS = {
    "ctrl": "<ctrl>", "ctrl_l": "<ctrl>", "ctrl_r": "<ctrl>",
    "shift": "<shift>", "shift_l": "<shift>", "shift_r": "<shift>",
    "alt": "<alt>", "alt_l": "<alt>", "alt_r": "<alt>", "alt_gr": "<alt>",
    "cmd": "<cmd>", "cmd_l": "<cmd>", "cmd_r": "<cmd>",
    "space": "<space>", "enter": "<enter>", "tab": "<tab>", "backspace": "<backspace>",
    "delete": "<del>", "esc": "<esc>", "up": "<up>", "down": "<down>",
    "left": "<left>", "right": "<right>", "home": "<home>", "end": "<end>",
    "page_up": "<pageup>", "page_down": "<pagedown>", "insert": "<insert>",
}


def format_hotkey(parts: set[str]) -> str:
    """按固定顺序拼接组合键，保证与 pynput 匹配。"""
    mods = sorted((p for p in parts if p in _MODIFIERS), key=lambda x: _ORDER[x])
    keys = sorted(p for p in parts if p not in _MODIFIERS)
    return "+".join(mods + keys)


def is_modifier(part: str) -> bool:
    """判断一段键名是否为修饰键（用于录制时决定何时收尾）。"""
    return part in _MODIFIERS


def display_hotkey(combo: str) -> str:
    """把 <ctrl>+<shift>+t 显示成 Ctrl + Shift + T。"""
    nice = {
        "<ctrl>": "Ctrl", "<shift>": "Shift", "<alt>": "Alt", "<cmd>": "Win",
        "<space>": "Space", "<enter>": "Enter", "<del>": "Del", "<esc>": "Esc",
    }
    parts = []
    for p in combo.split("+"):
        if p in nice:
            parts.append(nice[p])
        elif p.startswith("<") and p.endswith(">"):
            parts.append(p[1:-1].upper())
        else:
            parts.append(p.upper())
    return " + ".join(parts)


# 常见冲突组合：这些键被系统/主流软件广泛使用，独占后会影响正常操作
_COMMON_CONFLICTS = {
    "<ctrl>+c": "复制", "<ctrl>+v": "粘贴", "<ctrl>+x": "剪切",
    "<ctrl>+a": "全选", "<ctrl>+s": "保存", "<ctrl>+z": "撤销",
    "<ctrl>+y": "重做", "<ctrl>+p": "打印", "<ctrl>+f": "查找",
    "<ctrl>+n": "新建", "<ctrl>+o": "打开", "<ctrl>+w": "关闭窗口/标签页",
    "<ctrl>+q": "退出", "<ctrl>+r": "刷新", "<ctrl>+t": "新建标签页",
    "<ctrl>+d": "收藏/删除", "<ctrl>+h": "历史记录", "<ctrl>+l": "地址栏",
    "<ctrl>+<shift>+t": "重新打开关闭的标签页",
    "<ctrl>+<shift>+n": "无痕窗口", "<ctrl>+<shift>+w": "关闭所有标签页",
    "<alt>+<f4>": "关闭窗口", "<alt>+<tab>": "切换窗口",
    "<cmd>+l": "锁屏（Win+L）", "<cmd>+r": "运行对话框（Win+R）",
    "<ctrl>+<alt>+<del>": "任务管理器/安全选项",
}
_MODIFIERS_SET = _MODIFIERS


def conflict_warning(combo: str) -> str | None:
    """返回冲突提示文字；无风险返回 None。

    独占式热键会把组合键从所有应用手里截走，因此要拦两类高危设置：
    1. 没有修饰键 / 只有 Shift —— 会占掉正常打字；
    2. 系统或主流软件的通用快捷键 —— 会破坏常用操作。
    """
    if not combo:
        return None
    parts = {p.strip().lower() for p in combo.lower().split("+") if p.strip()}
    mods = parts & _MODIFIERS_SET
    key = parts - _MODIFIERS_SET

    if not mods:
        return "这个热键没有 Ctrl/Alt/Shift 之类的修饰键，独占后会影响正常打字。"

    normalized = format_hotkey(parts)
    if normalized in _COMMON_CONFLICTS:
        return f"这是常用快捷键「{_COMMON_CONFLICTS[normalized]}」，独占后在其他软件里将无法使用。"

    # 只有 Shift + 单个字母/数字：等于占掉了大写输入
    if mods == {"<shift>"} and len(key) == 1:
        return "Shift + 字母/数字 会占掉正常的大小写输入（比如打大写字母）。"

    # 只有 Alt + 单个字母：多数软件里是菜单快捷键
    if mods == {"<alt>"} and len(key) == 1:
        return "Alt + 字母通常是软件的菜单快捷键，独占后可能无法打开菜单。"

    return None


def pynput_key_name(key) -> str | None:
    """把 pynput 的 Key / KeyCode 转成热键字符串片段；无法识别返回 None。"""
    name = getattr(key, "name", None)
    if name is not None:
        if name in _PYNPUT_KEYS:
            return _PYNPUT_KEYS[name]
        if name.startswith("f") and name[1:].isdigit():
            return f"<{name}>"
        return None
    char = getattr(key, "char", None)
    if char and char.isprintable() and not char.isspace():
        return char.lower()
    return None
