import asyncio
import json
import unittest

from src.scraper import NEXT_PAGE_JS, click_next_page


class FakeCDP:
    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error
        self.calls = []

    async def eval(self, target_id, code):
        self.calls.append((target_id, code))
        if self.error:
            raise self.error
        return self.reply


class ClickNextPageTest(unittest.TestCase):
    def test_script_uses_valid_css_only(self):
        self.assertNotIn(":has-text", NEXT_PAGE_JS)
        self.assertIn("下一页", NEXT_PAGE_JS)
        self.assertIn("querySelectorAll", NEXT_PAGE_JS)
        self.assertIn("btn-next", NEXT_PAGE_JS)

    def test_returns_true_when_clicked(self):
        cdp = FakeCDP(json.dumps({"clicked": True, "text": "下一页"}))
        self.assertTrue(asyncio.run(click_next_page(cdp, "tab-1")))
        self.assertEqual(cdp.calls[0][0], "tab-1")
        self.assertEqual(cdp.calls[0][1], NEXT_PAGE_JS)

    def test_returns_false_when_not_found(self):
        cdp = FakeCDP(json.dumps({"clicked": False}))
        self.assertFalse(asyncio.run(click_next_page(cdp, "tab-1")))

    def test_accepts_dict_result(self):
        cdp = FakeCDP({"clicked": True})
        self.assertTrue(asyncio.run(click_next_page(cdp, "tab-1")))

    def test_returns_false_on_client_error(self):
        cdp = FakeCDP(error=RuntimeError("CDP 连接断开"))
        self.assertFalse(asyncio.run(click_next_page(cdp, "tab-1")))


if __name__ == "__main__":
    unittest.main()
