"""Web 搜索参数解析与请求校验测试。"""

import unittest

from fastapi.testclient import TestClient

from src import web
from src.web import SearchRequest, parse_search_params


def _cfg(**search):
    base = {
        "keywords": ["Java后端开发", "后端开发工程师"],
        "max_pages": 3,
        "city": "",
    }
    base.update(search)
    return {"search": base, "database": {"path": "data/offeragent.db"}}


class ParseSearchParamsTests(unittest.TestCase):
    def test_request_defaults_do_not_override_config(self):
        req = SearchRequest(keywords="Python")
        self.assertIsNone(req.max_pages)
        keywords, max_pages = parse_search_params(_cfg(max_pages=7), req)
        self.assertEqual(keywords, ["Python"])
        self.assertEqual(max_pages, 7)

    def test_explicit_max_pages_wins(self):
        keywords, max_pages = parse_search_params(_cfg(max_pages=7), SearchRequest(keywords="Go", max_pages=2))
        self.assertEqual(keywords, ["Go"])
        self.assertEqual(max_pages, 2)

    def test_keywords_accept_multiple_separators_and_dedupe(self):
        req = SearchRequest(keywords="Java，Python; Go\nJava\r\nRust, python")
        keywords, _ = parse_search_params(_cfg(), req)
        self.assertEqual(keywords, ["Java", "Python", "Go", "Rust", "python"])

    def test_blank_keywords_fall_back_to_config(self):
        for raw in (None, "", "  ", "，,；;\n"):
            keywords, _ = parse_search_params(_cfg(), SearchRequest(keywords=raw))
            self.assertEqual(keywords, ["Java后端开发", "后端开发工程师"], msg=f"raw={raw!r}")

    def test_max_pages_is_clamped_and_invalid_config_falls_back(self):
        _, pages = parse_search_params(_cfg(max_pages=999), SearchRequest(keywords="Go"))
        self.assertEqual(pages, 50)
        _, pages = parse_search_params(_cfg(max_pages="bad"), SearchRequest(keywords="Go"))
        self.assertEqual(pages, 3)
        _, pages = parse_search_params(_cfg(max_pages=0), SearchRequest(keywords="Go"))
        self.assertEqual(pages, 1)


class SearchApiValidationTests(unittest.TestCase):
    client = TestClient(web.app)

    def test_max_pages_out_of_range_rejected(self):
        for value in (0, 51, -1):
            resp = self.client.post("/api/search", json={"keywords": "Java", "max_pages": value})
            self.assertEqual(resp.status_code, 422, msg=f"max_pages={value}")

    def test_progress_defaults_available(self):
        resp = self.client.get("/api/search/progress")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("new_this_round", data)
        self.assertIn("percent", data)


if __name__ == "__main__":
    unittest.main()
