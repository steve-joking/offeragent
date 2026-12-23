"""CLI 入口修复测试：Web 启动参数读取 config.yaml，翻页不再使用 Playwright 专有选择器。"""

import inspect
import unittest

from src import main as cli


class ResolveWebOptionsTest(unittest.TestCase):
    def test_uses_config_when_args_missing(self):
        cfg = {"web": {"host": "0.0.0.0", "port": 9001}}
        self.assertEqual(cli.resolve_web_options(cfg), ("0.0.0.0", 9001))

    def test_cli_args_override_config(self):
        cfg = {"web": {"host": "0.0.0.0", "port": 9001}}
        self.assertEqual(cli.resolve_web_options(cfg, "127.0.0.1", 8800), ("127.0.0.1", 8800))

    def test_defaults_when_config_missing_or_invalid(self):
        self.assertEqual(cli.resolve_web_options({}), ("127.0.0.1", 8800))
        self.assertEqual(cli.resolve_web_options({"web": None}), ("127.0.0.1", 8800))
        self.assertEqual(cli.resolve_web_options({"web": {"port": "not-a-port"}}), ("127.0.0.1", 8800))


class PaginationSelectorTest(unittest.TestCase):
    def test_cmd_search_has_no_playwright_only_selector(self):
        source = inspect.getsource(cli.cmd_search)
        self.assertNotIn(":has-text(", source, "CDP Proxy 的 querySelector 无法解析 Playwright 专有选择器")
        self.assertIn(".pagination .btn-next", source)
        self.assertIn("document.querySelector", source)


if __name__ == "__main__":
    unittest.main()
