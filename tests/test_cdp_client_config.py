"""CDPClient 代理端口与 Node 发现配置测试。"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import cdp_client
from src.cdp_client import CDPClient, _detect_node, resolve_proxy_port


class ResolveProxyPortTests(unittest.TestCase):
    def test_default_when_unset(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CDP_PROXY_PORT", None)
            self.assertEqual(resolve_proxy_port(), 3456)

    def test_reads_valid_env(self):
        with mock.patch.dict(os.environ, {"CDP_PROXY_PORT": "4567"}):
            self.assertEqual(resolve_proxy_port(), 4567)

    def test_invalid_or_out_of_range_falls_back(self):
        for raw in ("abc", "", "0", "-1", "65536", "123456"):
            with mock.patch.dict(os.environ, {"CDP_PROXY_PORT": raw}):
                self.assertEqual(resolve_proxy_port(), 3456, msg=f"raw={raw!r}")


class CDPClientAddressTests(unittest.TestCase):
    def test_client_uses_loopback_ipv4_and_env_port(self):
        with mock.patch.dict(os.environ, {"CDP_PROXY_PORT": "4567"}):
            client = CDPClient()
        try:
            self.assertEqual(client.port, 4567)
            self.assertEqual(client.base_url, "http://127.0.0.1:4567")
            # 代理只监听 127.0.0.1，避免 localhost 在 Windows 上解析到 ::1
            self.assertNotIn("localhost", client.base_url)
        finally:
            self._close(client)

    def test_explicit_port_overrides_env(self):
        with mock.patch.dict(os.environ, {"CDP_PROXY_PORT": "4567"}):
            client = CDPClient(port=5678)
        try:
            self.assertEqual(client.port, 5678)
            self.assertEqual(client.base_url, "http://127.0.0.1:5678")
        finally:
            self._close(client)

    def test_invalid_explicit_port_falls_back_to_env(self):
        with mock.patch.dict(os.environ, {"CDP_PROXY_PORT": "4567"}):
            client = CDPClient(port=-1)
        try:
            self.assertEqual(client.port, 4567)
        finally:
            self._close(client)

    @staticmethod
    def _close(client: CDPClient):
        import asyncio
        asyncio.run(client.close())


class DetectNodeTests(unittest.TestCase):
    def test_node_binary_env_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "my-node"
            fake.write_text("", encoding="utf-8")
            with mock.patch.dict(os.environ, {"NODE_BINARY": str(fake)}, clear=False):
                with mock.patch("shutil.which", return_value="/should/not/be/used"):
                    self.assertEqual(_detect_node(), str(fake))

    def test_falls_back_to_path_lookup(self):
        with mock.patch.dict(os.environ, {"NODE_BINARY": "", "OFFERAGENT_NODE": ""}, clear=False):
            with mock.patch("shutil.which", return_value="/usr/local/bin/node") as which:
                self.assertEqual(_detect_node(), "/usr/local/bin/node")
                which.assert_called_once_with("node")

    def test_start_proxy_reports_missing_node_clearly(self):
        import asyncio

        client = CDPClient(port=3456)
        try:
            with mock.patch.object(cdp_client, "NODE_PATH", None), \
                 mock.patch.object(CDPClient, "is_proxy_alive", new=mock.AsyncMock(return_value=False)):
                with self.assertRaises(RuntimeError) as ctx:
                    asyncio.run(client.start_proxy())
            message = str(ctx.exception)
            self.assertIn("未找到 Node.js", message)
            self.assertIn("NODE_BINARY", message)
        finally:
            asyncio.run(client.close())


if __name__ == "__main__":
    unittest.main()
