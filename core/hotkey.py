"""热键录制：用 pynput 捕获按键，生成 GlobalHotKeys 格式的字符串。"""
from __future__ import annotations

_ORDER = {"<ctrl>": 0, "<shift>": 1, "<alt>": 2, "<cmd>": 3}
_MODIFIERS = set(_ORDER)

# pynput Key 对象 -> pynput 键名
_PYNPUT_KEYS = {
    "ctrl": "<ctrl>", "shift": "<shift>", "alt": "<alt>", "cmd": "<cmd>",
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
