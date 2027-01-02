"""CDPClient.eval 与 CDP Proxy 的错误响应契约测试。"""

import unittest

import httpx

from src.cdp_client import CDPClient


class EvalErrorHandlingTests(unittest.IsolatedAsyncioTestCase):
    async def _make_client(self, status: int, payload: dict) -> CDPClient:
        client = CDPClient()

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status, json=payload)

        await client._client.aclose()
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return client

    async def test_eval_returns_value_on_success(self):
        client = await self._make_client(200, {"value": 42})
        try:
            self.assertEqual(await client.eval("tab-1", "1 + 41"), 42)
        finally:
            await client.close()

    async def test_eval_surfaces_js_error_from_400_body(self):
        client = await self._make_client(400, {"error": "SyntaxError: invalid selector"})
        try:
            with self.assertRaises(RuntimeError) as ctx:
                await client.eval("tab-1", "bad()")
            message = str(ctx.exception)
            self.assertIn("页面脚本执行失败", message)
            self.assertIn("SyntaxError", message)
        finally:
            await client.close()

    async def test_eval_surfaces_exception_details_on_200(self):
        client = await self._make_client(
            200,
            {"exceptionDetails": {"text": "Uncaught", "exception": {"description": "ReferenceError: x is not defined"}}},
        )
        try:
            with self.assertRaises(RuntimeError) as ctx:
                await client.eval("tab-1", "x")
            self.assertIn("ReferenceError", str(ctx.exception))
        finally:
            await client.close()

    async def test_eval_handles_non_json_error_body(self):
        client = CDPClient()

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(502, text="Bad Gateway")

        await client._client.aclose()
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            with self.assertRaises(RuntimeError) as ctx:
                await client.eval("tab-1", "1")
            self.assertIn("Bad Gateway", str(ctx.exception))
        finally:
            await client.close()


if __name__ == "__main__":
    unittest.main()
