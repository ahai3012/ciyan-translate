"""翻译引擎：MyMemory（免费无需 Key，默认）+ DeepL API Free + Mock。

HTTP 层用标准库 urllib 实现，避免引入 requests（约 14MB 内存开销）。
"""
from __future__ import annotations

import builtins
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Protocol

from .errors import ApiError, EmptyResultError, MissingApiKeyError, NetworkError, TimeoutError

_USER_AGENT = "ciyan-translate/0.1"


class _Response:
    """轻量响应包装：对齐原 requests.Response 的接口，减小改动面。"""

    def __init__(self, status_code: int, body: bytes) -> None:
        self.status_code = status_code
        self._body = body

    @property
    def text(self) -> str:
        return self._body.decode("utf-8", errors="replace")

    def json(self) -> dict:
        return json.loads(self._body.decode("utf-8"))


class _Session:
    """极简 HTTP 会话：仅支持 GET/POST 表单，够用且不依赖第三方库。"""

    def __init__(self, user_agent: str = _USER_AGENT) -> None:
        self.headers = {"User-Agent": user_agent}

    def _open(self, req: urllib.request.Request, timeout: int) -> _Response:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return _Response(resp.status, resp.read())
        except urllib.error.HTTPError as exc:
            # 交给 _parse_json 按状态码统一处理
            return _Response(exc.code, exc.read())

    def get(self, url: str, params: dict | None = None, timeout: int = 5, **_: object) -> _Response:
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        return self._open(urllib.request.Request(url, headers=self.headers), timeout)

    def post(self, url: str, data: dict | None = None, timeout: int = 5, **_: object) -> _Response:
        body = urllib.parse.urlencode(data).encode("utf-8") if data else None
        req = urllib.request.Request(url, data=body, headers=self.headers)
        return self._open(req, timeout)


_session = _Session()


class Engine(Protocol):
    def translate(self, text: str, source_lang: str, target_lang: str) -> str: ...


def _request_with_retry(request_fn: Callable[[], _Response], timeout: int, retries: int) -> _Response:
    """执行 HTTP 请求，网络类错误重试，业务错误由调用方处理。"""
    last_exc: Exception | None = None
    is_timeout = False
    for attempt in range(retries + 1):
        try:
            return request_fn()
        except (builtins.TimeoutError, socket.timeout) as exc:
            last_exc, is_timeout = exc, True
        except urllib.error.URLError as exc:
            last_exc = exc
            is_timeout = isinstance(exc.reason, (builtins.TimeoutError, socket.timeout))
        if attempt < retries:
            time.sleep(0.4)
    if is_timeout:
        raise TimeoutError(timeout)
    raise NetworkError()


def _parse_json(response: _Response) -> dict:
    if response.status_code != 200:
        raise ApiError(f"翻译服务返回 HTTP {response.status_code}：{response.text[:200]}")
    try:
        data = response.json()
    except ValueError as exc:
        raise ApiError(f"翻译服务响应解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise ApiError("翻译服务响应格式异常")
    return data


class MockEngine:
    """本地模拟：保留原文并标注方向，用于验证全链路。"""

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        return f"[Mock {source_lang}→{target_lang}] {text}"


class MyMemoryEngine:
    """MyMemory 免费翻译接口：无需 Key，匿名额度约 5000 字符/天。

    接口单次请求上限 500 字符，超过会返回 403 + QUERY LENGTH LIMIT EXCEEDED。
    这里自动按换行/句号切成多段分别翻译再拼回，对用户透明。
    """

    API_URL = "https://api.mymemory.translated.net/get"
    MAX_CHARS_PER_REQUEST = 500

    def __init__(self, api_url: str = API_URL, timeout: int = 5, retries: int = 1) -> None:
        self.api_url = api_url
        self.timeout = timeout
        self.retries = retries

    @staticmethod
    def _split_text(text: str, limit: int) -> list[str]:
        """按换行/空格/句号优先切分，每段不超过 limit 字符。"""
        if len(text) <= limit:
            return [text]

        chunks: list[str] = []
        current = ""
        # 按换行逐行处理，保留换行结构
        lines = text.split("\n")
        for index, line in enumerate(lines):
            last_line = index == len(lines) - 1
            segment = line if last_line else line + "\n"
            # 单行就超限：按空格/标点再切，最后才硬切
            while len(segment) > limit:
                head = segment[:limit]
                # 优先在末尾附近的空格/标点处断开，避免切断单词
                cut = max(head.rfind(" "), head.rfind("."), head.rfind(","))
                if cut < limit // 2:
                    cut = limit - 1
                piece, segment = segment[:cut + 1], segment[cut + 1:]
                if current:
                    chunks.append(current)
                    current = ""
                chunks.append(piece)
            if current and len(current) + len(segment) > limit:
                chunks.append(current)
                current = ""
            current += segment
        if current:
            chunks.append(current)
        return chunks

    def _translate_once(self, text: str, langpair: str) -> str:
        response = _request_with_retry(
            lambda: _session.get(
                self.api_url,
                params={"q": text, "langpair": langpair},
                timeout=self.timeout,
            ),
            self.timeout,
            self.retries,
        )
        data = _parse_json(response)
        if data.get("quotaFinished"):
            raise ApiError("免费翻译额度已用完（约 5000 字符/天），请稍后再试")
        status = str(data.get("responseStatus"))
        if status != "200":
            detail = str(data.get("responseDetails") or "")
            if "QUERY LENGTH" in detail.upper():
                raise ApiError("这段文本超过翻译接口单次上限，请缩短后重试")
            if "QUOTA" in detail.upper() or "LIMIT" in detail.upper():
                raise ApiError("免费翻译额度已用完（约 5000 字符/天），请稍后再试")
            raise ApiError(f"翻译服务返回状态 {status}" + (f"：{detail[:120]}" if detail else ""))
        translated = (data.get("responseData") or {}).get("translatedText")
        if not translated:
            raise EmptyResultError()
        return str(translated)

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        langpair = (
            f"{'zh-CN' if source_lang == 'ZH' else 'en'}|"
            f"{'zh-CN' if target_lang == 'ZH' else 'en'}"
        )
        chunks = self._split_text(text, self.MAX_CHARS_PER_REQUEST)
        return "".join(self._translate_once(chunk, langpair) for chunk in chunks)


class DeepLEngine:
    def __init__(self, api_key: str, api_url: str, timeout: int = 5, retries: int = 1) -> None:
        if not api_key:
            raise MissingApiKeyError()
        self.api_key = api_key
        self.api_url = api_url
        self.timeout = timeout
        self.retries = retries

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        payload = {
            "auth_key": self.api_key,
            "text": text,
            "source_lang": source_lang,
            "target_lang": target_lang,
        }
        response = _request_with_retry(
            lambda: _session.post(
                self.api_url,
                data=payload,
                timeout=self.timeout,
            ),
            self.timeout,
            self.retries,
        )
        data = _parse_json(response)
        items = data.get("translations") or []
        if not items or not items[0].get("text"):
            raise EmptyResultError()
        return str(items[0]["text"])


def build_engine(config: dict) -> Engine:
    engine = config.get("engine", "mymemory")
    if engine == "deepl":
        return DeepLEngine(
            api_key=config.get("deepl_api_key", ""),
            api_url=config.get("deepl_api_url", "https://api-free.deepl.com/v2/translate"),
            timeout=config.get("timeout", 5),
        )
    if engine == "mock":
        return MockEngine()
    return MyMemoryEngine(timeout=config.get("timeout", 5))
