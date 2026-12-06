"""统一错误类型与用户可见文案。"""


class TranslateError(Exception):
    """所有可展示给用户的错误基类。"""

    user_message = "翻译失败，请重试"

    def __init__(self, message: str | None = None):
        super().__init__(message or self.user_message)
        self.user_message = message or self.user_message


class ConfigError(TranslateError):
    user_message = "配置错误，请检查 config.json"


class MissingApiKeyError(TranslateError):
    def __init__(self) -> None:
        super().__init__(
            "未配置 DeepL API Key：请在 config.json 填写 deepl_api_key，"
            "或设置环境变量 DEEPL_API_KEY；也可把 engine 改为 mymemory 用免费接口。"
        )


class EmptyTextError(TranslateError):
    user_message = "请先选中文本（或手动复制后按热键）"


class NonTextClipboardError(TranslateError):
    user_message = "当前剪贴板不是可翻译的文本，请选中文本后重试"


class TooLongTextError(TranslateError):
    def __init__(self, limit: int) -> None:
        super().__init__(f"选中文本超过 {limit} 字符，请分段翻译")


class NetworkError(TranslateError):
    user_message = "网络失败，请检查网络后按热键重试"


class TimeoutError(TranslateError):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"翻译超时（{seconds} 秒），请检查网络后重试")


class ApiError(TranslateError):
    pass


class EmptyResultError(TranslateError):
    user_message = "翻译结果为空，请重试"


class CaptureError(TranslateError):
    user_message = "无法捕获选区，请手动复制后按热键"
