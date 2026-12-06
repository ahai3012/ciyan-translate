"""配置加载：本地 config.json + 环境变量覆盖 Key。

开发模式：配置文件在项目目录；打包模式：配置文件在 %APPDATA%/CiyanTranslate，
不再写在 exe 所在目录（避免 exe 放桌面时污染桌面）。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from .errors import ConfigError


def _app_dir() -> Path:
    """返回程序目录：打包后为 exe 所在目录，开发时为脚本上级目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


APP_DIR = _app_dir()


def _data_dir() -> Path:
    """用户数据目录：打包后用 %APPDATA%/CiyanTranslate，避免配置散落在桌面。"""
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            return Path(appdata) / "CiyanTranslate"
        # 极端情况下 APPDATA 缺失，退回用户主目录下的隐藏目录
        return Path.home() / ".ciyan-translate"
    return APP_DIR


DATA_DIR = _data_dir()
CONFIG_PATH = DATA_DIR / "config.json"
EXAMPLE_PATH = APP_DIR / "config.example.json"
# 旧版本位置：exe 同目录。仅用于一次性迁移，不再读写。
LEGACY_CONFIG_PATH = APP_DIR / "config.json"


def _migrate_legacy_config() -> None:
    """把旧版写在 exe 同目录的配置复制到用户数据目录。

    只在首次运行（新位置不存在）时执行；复制而非移动，不擅自删除桌面文件。
    任何失败都静默跳过，绝不阻断程序启动。
    """
    if not getattr(sys, "frozen", False):
        return
    if CONFIG_PATH == LEGACY_CONFIG_PATH:
        return
    if CONFIG_PATH.exists() or not LEGACY_CONFIG_PATH.exists():
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LEGACY_CONFIG_PATH, CONFIG_PATH)
    except OSError:
        pass


DEFAULTS: dict[str, Any] = {
    "hotkey": "<ctrl>+<shift>+t",
    "engine": "mymemory",
    "deepl_api_key": "",
    "deepl_api_url": "https://api-free.deepl.com/v2/translate",
    "timeout": 5,
    "max_chars": 5000,
    "window_position": "bottom-right",
    "autostart": False,
}


def needs_setup(path: Path | None = None) -> bool:
    """首次运行（尚无用户保存过的配置）需要自动弹出设置面板。"""
    target = path or CONFIG_PATH
    return not target.exists()


def load_config(path: Path | None = None) -> dict[str, Any]:
    """读取配置；缺少 config.json 时回退默认值，环境变量优先覆盖 API Key。"""
    _migrate_legacy_config()
    target = path or CONFIG_PATH
    config = dict(DEFAULTS)
    if target.exists():
        try:
            with target.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                config.update({k: v for k, v in data.items() if not k.startswith("_")})
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"配置文件 {target} 读取失败：{exc}") from exc

    env_key = os.environ.get("DEEPL_API_KEY", "").strip()
    if env_key:
        config["deepl_api_key"] = env_key

    config["timeout"] = max(1, int(config.get("timeout", 5)))
    config["max_chars"] = max(1, int(config.get("max_chars", 5000)))
    if config.get("engine") not in ("mock", "deepl", "mymemory"):
        config["engine"] = "mymemory"
    return config


def save_config(config: dict[str, Any], path: Path | None = None) -> None:
    """保存配置到 JSON（排除下划线开头的说明字段），必要时自动创建目录。"""
    target = path or CONFIG_PATH
    data = {k: v for k, v in config.items() if not k.startswith("_")}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as exc:
        raise ConfigError(f"配置文件 {target} 保存失败：{exc}") from exc
