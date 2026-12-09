"""中英判向：按主导语言判断，避免英文里夹个中文日期就被带偏。"""
from __future__ import annotations

import re

_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")
_ENGLISH_WORD_RE = re.compile(r"[A-Za-z]+")


def detect_direction(text: str) -> tuple[str, str]:
    """返回 (source_lang, target_lang)，取值为 DeepL 语言码 ZH / EN。

    中文一个字的信息量约等于英文一个单词，因此按「中文字符数 vs 英文单词数」
    判断主导语言。英文里夹少量汉字（如日期 2027年1月21日）不会误判。
    平局时中文优先，兼容「构建 failed」这类中英混合输入。
    """
    chinese_count = len(_CHINESE_RE.findall(text))
    english_words = len(_ENGLISH_WORD_RE.findall(text))
    to_english = chinese_count >= english_words and chinese_count > 0
    return ("ZH", "EN") if to_english else ("EN", "ZH")


def is_translatable(text: str) -> bool:
    """过滤空文本与纯符号（无中英文字数字）。"""
    return bool(re.search(r"[\u4e00-\u9fffA-Za-z0-9]", text))
