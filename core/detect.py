"""中英判向：含中文 -> 译英，否则 -> 译中。"""
from __future__ import annotations

import re

_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")


def detect_direction(text: str) -> tuple[str, str]:
    """返回 (source_lang, target_lang)，取值为 DeepL 语言码 ZH / EN。"""
    to_english = bool(_CHINESE_RE.search(text))
    return ("ZH", "EN") if to_english else ("EN", "ZH")


def is_translatable(text: str) -> bool:
    """过滤空文本与纯符号（无中英文字数字）。"""
    return bool(re.search(r"[\u4e00-\u9fffA-Za-z0-9]", text))
