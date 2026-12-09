"""核心逻辑单元测试（无需 GUI / 网络）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import win32con

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config as config_module
from core.clipboard import ClipboardManager
from core.config import load_config, needs_setup, save_config
from core.detect import detect_direction, is_translatable
from core.engine import DeepLEngine, MockEngine, MyMemoryEngine, build_engine
from core.errors import (
    ApiError,
    EmptyResultError,
    MissingApiKeyError,
    NetworkError,
    TimeoutError,
    TooLongTextError,
)
from core.hotkey import (
    conflict_warning, display_hotkey, format_hotkey, is_modifier, pynput_key_name,
)


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        cfg = load_config(Path("nonexistent.json"))
        self.assertEqual(cfg["engine"], "mymemory")
        self.assertEqual(cfg["hotkey"], "<ctrl>+<shift>+t")
        self.assertEqual(cfg["max_chars"], 5000)

    def test_dev_config_stays_in_project(self):
        """开发模式配置仍在项目目录，不写桌面。"""
        p = config_module.CONFIG_PATH
        self.assertEqual(p.name, "config.json")
        self.assertEqual(p.parent.name, "ciyan-translate")

    def test_save_creates_parent_dir(self):
        """保存到不存在的目录时自动创建父目录。"""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "config.json"
            save_config({"hotkey": "<shift>+z"}, target)
            self.assertTrue(target.exists())
            self.assertEqual(load_config(target)["hotkey"], "<shift>+z")

    def test_needs_setup_only_before_first_save(self):
        """首次运行需要弹设置，保存一次配置后不再弹。"""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            self.assertTrue(needs_setup(target))
            save_config({"hotkey": "<shift>+z"}, target)
            self.assertFalse(needs_setup(target))

    def test_migrate_legacy_config_preserves_settings(self):
        """打包后首次运行：旧 exe 旁配置搬到 APPDATA，设置不丢、原文件保留。"""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            legacy = base / "desktop" / "config.json"
            legacy.parent.mkdir(parents=True)
            legacy.write_text('{"hotkey": "<shift>+z", "engine": "mymemory"}', encoding="utf-8")
            new_dir = base / "appdata" / "CiyanTranslate"
            new = new_dir / "config.json"

            old_paths = (
                config_module.CONFIG_PATH,
                config_module.LEGACY_CONFIG_PATH,
                config_module.DATA_DIR,
            )
            had_frozen = hasattr(sys, "frozen")
            old_frozen = getattr(sys, "frozen", False)
            config_module.CONFIG_PATH = new
            config_module.LEGACY_CONFIG_PATH = legacy
            config_module.DATA_DIR = new_dir
            sys.frozen = True
            try:
                cfg = load_config()
                self.assertEqual(cfg["hotkey"], "<shift>+z")
                self.assertTrue(new.exists(), "配置应已迁移到新位置")
                self.assertTrue(legacy.exists(), "不应擅自删除桌面旧文件")
                # 第二版读取不重复迁移，用户改过的新配置不被覆盖
                new.write_text('{"hotkey": "<ctrl>+a"}', encoding="utf-8")
                self.assertEqual(load_config()["hotkey"], "<ctrl>+a")
            finally:
                if had_frozen:
                    sys.frozen = old_frozen
                else:
                    delattr(sys, "frozen")
                (config_module.CONFIG_PATH,
                 config_module.LEGACY_CONFIG_PATH,
                 config_module.DATA_DIR) = old_paths


class TestDetect(unittest.TestCase):
    def test_english_to_chinese(self):
        self.assertEqual(detect_direction("The build failed"), ("EN", "ZH"))

    def test_chinese_to_english(self):
        self.assertEqual(detect_direction("构建失败，缺少依赖"), ("ZH", "EN"))

    def test_mixed_defaults_to_english_target(self):
        self.assertEqual(detect_direction("构建 failed"), ("ZH", "EN"))

    def test_english_with_chinese_date_not_misdetected(self):
        """回归：英文里夹 2027年1月21日 曾因含汉字被误判为中翻英。"""
        text = (
            "to enable two-factor authentication as an additional security measure. "
            "Your activity on GitHub includes you in this requirement. You will need "
            "to enable two-factor authentication on your account before2027年1月21日, "
            "or be restricted from account actions."
        )
        self.assertEqual(detect_direction(text), ("EN", "ZH"))

    def test_short_english_with_chinese_word(self):
        self.assertEqual(detect_direction("Please use 中文 mode"), ("EN", "ZH"))

    def test_translatable_filter(self):
        self.assertTrue(is_translatable("hello"))
        self.assertTrue(is_translatable("中文"))
        self.assertFalse(is_translatable("!!! ???"))
        self.assertFalse(is_translatable("   "))


class TestEngine(unittest.TestCase):
    def test_split_text_short_unchanged(self):
        self.assertEqual(MyMemoryEngine._split_text("hello world", 500), ["hello world"])

    def test_split_text_preserves_content_and_respects_limit(self):
        text = "line one is here\n" + "a" * 600 + "\nlast line"
        chunks = MyMemoryEngine._split_text(text, 500)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 500 for c in chunks))
        self.assertEqual("".join(chunks), text)  # 一个字符都不能丢

    def test_split_text_breaks_at_space(self):
        text = ("word " * 150).strip()
        chunks = MyMemoryEngine._split_text(text, 100)
        self.assertTrue(all(len(c) <= 100 for c in chunks))
        self.assertEqual("".join(chunks).replace(" ", ""), text.replace(" ", ""))

    def test_mymemory_chunked_translation(self):
        """长文本必须分多次请求，并把各段译文按顺序拼回。"""
        from unittest.mock import patch

        eng = MyMemoryEngine(timeout=5)
        text = ("a" * 400 + "\n") * 3  # 约 1200 字符，切 3 段
        seen: list[str] = []

        def fake_once(chunk: str, langpair: str) -> str:
            seen.append(chunk)
            return f"[{len(chunk)}]"

        with patch.object(eng, "_translate_once", side_effect=fake_once):
            result = eng.translate(text, "EN", "ZH")

        self.assertEqual(len(seen), 3)
        self.assertTrue(all(len(c) <= eng.MAX_CHARS_PER_REQUEST for c in seen))
        self.assertEqual(result, "".join(f"[{len(c)}]" for c in seen))

    def test_mymemory_length_error_is_human_readable(self):
        """接口 403 + QUERY LENGTH 必须转成用户能看懂的提示。"""
        from unittest.mock import MagicMock, patch

        eng = MyMemoryEngine(timeout=5)
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            "responseStatus": "403",
            "responseDetails": "QUERY LENGTH LIMIT EXCEEDED. MAX ALLOWED QUERY : 500 CHARS",
            "responseData": {},
        }
        with patch("core.engine._request_with_retry", return_value=resp):
            with self.assertRaises(ApiError) as ctx:
                eng.translate("hello", "EN", "ZH")
        self.assertIn("超过翻译接口单次上限", str(ctx.exception))
        self.assertNotIn("403", str(ctx.exception))

    def test_mock(self):
        result = MockEngine().translate("hello", "EN", "ZH")
        self.assertIn("EN→ZH", result)
        self.assertIn("hello", result)

    def test_build_engine_mock(self):
        self.assertIsInstance(build_engine({"engine": "mock"}), MockEngine)

    def test_build_engine_mymemory_default(self):
        self.assertIsInstance(build_engine({}), MyMemoryEngine)

    def test_mymemory_success(self):
        from unittest.mock import MagicMock, patch

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "responseData": {"translatedText": "构建失败"},
            "responseStatus": 200,
            "quotaFinished": False,
        }
        with patch("core.engine._session.get", return_value=mock_resp) as mocked_get:
            result = MyMemoryEngine().translate("The build failed", "EN", "ZH")
        self.assertEqual(result, "构建失败")
        self.assertEqual(mocked_get.call_args.kwargs["params"]["langpair"], "en|zh-CN")

    def test_mymemory_zh_to_en(self):
        from unittest.mock import MagicMock, patch

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "responseData": {"translatedText": "Build failed"},
            "responseStatus": 200,
        }
        with patch("core.engine._session.get", return_value=mock_resp) as mocked_get:
            MyMemoryEngine().translate("构建失败", "ZH", "EN")
        self.assertEqual(mocked_get.call_args.kwargs["params"]["langpair"], "zh-CN|en")

    def test_mymemory_quota_exceeded(self):
        from unittest.mock import MagicMock, patch

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"quotaFinished": True, "responseStatus": 200}
        with patch("core.engine._session.get", return_value=mock_resp):
            with self.assertRaises(ApiError):
                MyMemoryEngine().translate("hello", "EN", "ZH")

    def test_deepl_requires_key(self):
        with self.assertRaises(MissingApiKeyError):
            DeepLEngine("", "https://api-free.deepl.com/v2/translate")

    def test_deepl_success(self):
        from unittest.mock import MagicMock, patch

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"translations": [{"text": "你好"}]}
        with patch("core.engine._session.post", return_value=mock_resp):
            engine = DeepLEngine("fake-key", "https://example.com")
            result = engine.translate("hello", "EN", "ZH")
        self.assertEqual(result, "你好")

    def test_deepl_empty_result(self):
        from unittest.mock import MagicMock, patch

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"translations": []}
        with patch("core.engine._session.post", return_value=mock_resp):
            with self.assertRaises(EmptyResultError):
                DeepLEngine("fake-key", "https://example.com").translate("hi", "EN", "ZH")

    def test_deepl_timeout_and_retry(self):
        from unittest.mock import patch
        import socket

        with patch("core.engine._session.post", side_effect=socket.timeout("timeout")):
            with self.assertRaises(TimeoutError):
                engine = DeepLEngine("fake-key", "https://example.com", timeout=5, retries=1)
                engine.translate("hi", "EN", "ZH")

    def test_deepl_network_error(self):
        from unittest.mock import patch
        import urllib.error

        with patch("core.engine._session.post", side_effect=urllib.error.URLError("network down")):
            with self.assertRaises(NetworkError):
                engine = DeepLEngine("fake-key", "https://example.com", retries=0)
                engine.translate("hi", "EN", "ZH")


class TestHotkey(unittest.TestCase):
    def test_format_order_independent(self):
        self.assertEqual(format_hotkey({"t", "<ctrl>", "<shift>"}), "<ctrl>+<shift>+t")
        self.assertEqual(format_hotkey({"<alt>", "f", "<ctrl>"}), "<ctrl>+<alt>+f")

    def test_display(self):
        self.assertEqual(display_hotkey("<ctrl>+<shift>+t"), "Ctrl + Shift + T")
        self.assertEqual(display_hotkey("<ctrl>+<alt>+f5"), "Ctrl + Alt + F5")

    def test_pynput_key_name_sided_modifiers(self):
        """Windows 上 pynput 常把修饰键报告成 alt_l/shift_l 等，必须归一。"""
        class Key:
            def __init__(self, name=None, char=None):
                self.name, self.char = name, char

        for name in ("alt", "alt_l", "alt_r", "alt_gr"):
            self.assertEqual(pynput_key_name(Key(name=name)), "<alt>")
        for name in ("shift", "shift_l", "shift_r"):
            self.assertEqual(pynput_key_name(Key(name=name)), "<shift>")
        for name in ("ctrl", "ctrl_l", "ctrl_r"):
            self.assertEqual(pynput_key_name(Key(name=name)), "<ctrl>")
        for name in ("cmd", "cmd_l", "cmd_r"):
            self.assertEqual(pynput_key_name(Key(name=name)), "<cmd>")

        self.assertEqual(pynput_key_name(Key(char="Z")), "z")
        self.assertEqual(pynput_key_name(Key(name="f5")), "<f5>")
        self.assertIsNone(pynput_key_name(Key(char=" ")))
        self.assertIsNone(pynput_key_name(Key(name="unknown")))

    def test_is_modifier(self):
        self.assertTrue(is_modifier("<alt>"))
        self.assertFalse(is_modifier("z"))
        self.assertFalse(is_modifier("<f5>"))

    def test_record_combo_shift_alt_z(self):
        """回归：Shift+Alt+Z 曾因 alt_l 未映射而录成 Shift+Z。"""
        class Key:
            def __init__(self, name=None, char=None):
                self.name, self.char = name, char

        parts = set()
        for key in (Key(name="shift"), Key(name="alt_l"), Key(char="Z")):
            part = pynput_key_name(key)
            self.assertIsNotNone(part)
            parts.add(part)
        self.assertEqual(format_hotkey(parts), "<shift>+<alt>+z")


class TestClipboard(unittest.TestCase):
    """所有测试用 setUp/tearDown 保护用户真实剪贴板，测完还原。"""

    def setUp(self):
        import win32clipboard as clip
        from win32con import CF_UNICODETEXT

        self._mgr = ClipboardManager()
        saved = None
        try:
            self._mgr._open()
            saved = clip.GetClipboardData(CF_UNICODETEXT)
            self._mgr._close()
        except Exception:
            saved = None
        self._saved_clipboard = saved

    def tearDown(self):
        import win32clipboard as clip
        from win32con import CF_UNICODETEXT

        try:
            self._mgr._open()
            clip.EmptyClipboard()
            if self._saved_clipboard is not None:
                clip.SetClipboardData(CF_UNICODETEXT, self._saved_clipboard)
            self._mgr._close()
        except Exception:
            pass

    def test_save_restore_text(self):
        from win32con import CF_UNICODETEXT
        import win32clipboard as clip

        original = "重要内容-TEST-12345"
        try:
            self._mgr._open()
            clip.EmptyClipboard()
            clip.SetClipboardData(CF_UNICODETEXT, original)
            self._mgr._close()

            formats = self._mgr._read_formats()
            self.assertEqual(self._mgr._read_text(formats), original)
            self._mgr._save_text_snapshot(formats)
            self._mgr._restore_snapshot()

            formats = self._mgr._read_formats()
            self.assertEqual(self._mgr._read_text(formats), original)
        finally:
            self._mgr._close()

    def test_copy_translation(self):
        self._mgr.copy_translation("译文内容")
        formats = self._mgr._read_formats()
        self.assertEqual(self._mgr._read_text(formats), "译文内容")

    def test_capture_prefers_selection_over_stale_clipboard(self):
        """回归：首次启动 + 剪贴板有旧内容时，必须返回选区文本而非旧剪贴板内容。"""
        from unittest.mock import patch

        mgr = self._mgr
        stale_clipboard = {13}  # CF_UNICODETEXT 格式编号
        selected = {13}
        with patch.object(mgr, "_read_formats", side_effect=[stale_clipboard, selected]), \
             patch.object(mgr, "_read_text", side_effect=[
                 "Important Content - TEST-12345", "missing"
             ]), \
             patch.object(mgr, "_save_text_snapshot"), \
             patch.object(mgr, "_restore_snapshot"), \
             patch.object(mgr, "_simulate_copy", return_value=True):
            result = mgr.capture()
        self.assertEqual(result, "missing")

    def test_capture_falls_back_to_clipboard_when_no_selection(self):
        """无选区（Ctrl+C 未改变剪贴板）时回退到原剪贴板内容。"""
        from unittest.mock import patch

        mgr = self._mgr
        clipboard = {13}
        with patch.object(mgr, "_read_formats", return_value=clipboard), \
             patch.object(mgr, "_read_text", return_value="用户手动复制的内容"), \
             patch.object(mgr, "_save_text_snapshot"), \
             patch.object(mgr, "_restore_snapshot"), \
             patch.object(mgr, "_simulate_copy", return_value=False):
            result = mgr.capture()
        self.assertEqual(result, "用户手动复制的内容")

    def test_capture_refuses_non_text_clipboard(self):
        """非文本剪贴板（图片/文件）不得模拟 Ctrl+C，避免破坏用户数据。"""
        from unittest.mock import patch
        from core.errors import NonTextClipboardError

        mgr = self._mgr
        with patch.object(mgr, "_read_formats", return_value={win32con.CF_BITMAP}), \
             patch.object(mgr, "_simulate_copy") as mocked_copy:
            with self.assertRaises(NonTextClipboardError):
                mgr.capture()
        mocked_copy.assert_not_called()

    def test_capture_refuses_dib_screenshot(self):
        """回归：CF_DIB/DIBV5 截图曾因漏识别而被 Ctrl+C 覆盖且无法还原。"""
        from unittest.mock import patch
        from core.errors import NonTextClipboardError

        mgr = self._mgr
        for fmt in (win32con.CF_DIB, win32con.CF_DIBV5):
            with patch.object(mgr, "_read_formats", return_value={fmt}), \
                 patch.object(mgr, "_simulate_copy") as mocked_copy:
                with self.assertRaises(NonTextClipboardError):
                    mgr.capture()
            mocked_copy.assert_not_called()

    def test_non_text_kind_labels(self):
        """格式标签正确：文件不能被写重的条目覆盖成增强图元文件。"""
        kind = ClipboardManager._non_text_kind
        self.assertEqual(kind({win32con.CF_HDROP}), "文件")
        self.assertEqual(kind({win32con.CF_ENHMETAFILE}), "增强图元文件")
        self.assertEqual(kind({win32con.CF_DIB}), "图片")
        self.assertEqual(kind({win32con.CF_DIBV5}), "图片")
        self.assertIsNone(kind({win32con.CF_UNICODETEXT}))


class TestErrors(unittest.TestCase):
    def test_too_long_message(self):
        err = TooLongTextError(5000)
        self.assertIn("5000", err.user_message)


class TestHotkeyConflict(unittest.TestCase):
    """系统级独占热键的解析与冲突提醒。"""

    def test_parse_combo(self):
        from core.global_hotkey import parse_combo

        mods, vk = parse_combo("<ctrl>+<shift>+t")
        self.assertEqual(vk, ord("T"))
        self.assertTrue(mods & 0x0002)  # CTRL 标志
        self.assertTrue(mods & 0x0004)  # SHIFT 标志
        _, vk_alt_f4 = parse_combo("<alt>+<f4>")
        self.assertEqual(vk_alt_f4, 0x73)  # VK_F4

    def test_parse_combo_rejects_empty(self):
        from core.global_hotkey import parse_combo

        with self.assertRaises(ValueError):
            parse_combo("")
        with self.assertRaises(ValueError):
            parse_combo("<ctrl>")  # 只有修饰键没有主键

    def test_conflict_common_keys(self):
        self.assertIsNotNone(conflict_warning("<ctrl>+c"))
        self.assertIsNotNone(conflict_warning("<ctrl>+<shift>+t"))
        self.assertIsNotNone(conflict_warning("<alt>+<f4>"))

    def test_conflict_shift_letter(self):
        self.assertIsNotNone(conflict_warning("<shift>+z"))
        self.assertIsNotNone(conflict_warning("z"))  # 无修饰键

    def test_conflict_safe_combo(self):
        self.assertIsNone(conflict_warning("<ctrl>+<shift>+alt>+t"))
        self.assertIsNone(conflict_warning("<ctrl>+<f9>"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
