"""核心模块单元测试（零新增依赖，使用标准库 unittest）。

运行方式：
    python -m unittest discover -s tests -v
"""

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent


class SearcherTest(unittest.TestCase):
    def test_build_search_urls_encodes_chinese_keyword(self):
        from src.searcher import build_search_urls

        urls = build_search_urls(["Java后端", "Python开发"], "")
        self.assertEqual(len(urls), 2)
        self.assertEqual(urls[0]["platform"], "zhaopin")
        self.assertEqual(urls[0]["keyword"], "Java后端")
        self.assertEqual(urls[0]["url"], "https://sou.zhaopin.com/?kw=Java%E5%90%8E%E7%AB%AF")
        self.assertIn("kw=Python%E5%BC%80%E5%8F%91", urls[1]["url"])


class FilterTest(unittest.TestCase):
    class _FakeLLM:
        def __init__(self, reply: str):
            self.reply = reply
            self.calls = 0

        async def chat(self, prompt: str, system_prompt: str = "") -> str:
            self.calls += 1
            return self.reply

    def _match(self, reply: str, job: dict, threshold: int = 70):
        from src.filter import JobFilter

        llm = self._FakeLLM(reply)
        job_filter = JobFilter(llm, "简历内容", threshold)
        result = asyncio.run(job_filter.match(job))
        return result, llm

    def test_match_above_threshold_returns_result_with_job(self):
        job = {"title": "Java 后端", "desc": "负责后端服务开发，要求熟悉 Spring Boot 与 MySQL。"}
        result, llm = self._match(
            '{"score": 85, "reasons": ["技能匹配"], "risks": [], "recommend": true}', job
        )
        self.assertIsNotNone(result)
        self.assertEqual(result["score"], 85)
        self.assertIs(result["job"], job)
        self.assertEqual(llm.calls, 1)

    def test_match_below_threshold_returns_none(self):
        job = {"title": "前端", "desc": "负责前端页面开发，要求熟悉 React 与 TypeScript。"}
        result, _ = self._match('{"score": 40, "reasons": [], "risks": ["方向不符"], "recommend": false}', job)
        self.assertIsNone(result)

    def test_short_description_skips_llm_call(self):
        result, llm = self._match('{"score": 99}', {"title": "短", "desc": "太短了"})
        self.assertIsNone(result)
        self.assertEqual(llm.calls, 0)

    def test_invalid_json_returns_none_without_raising(self):
        job = {"title": "Java 后端", "desc": "负责后端服务开发，要求熟悉 Spring Boot 与 MySQL。"}
        result, llm = self._match("这不是 JSON", job)
        self.assertIsNone(result)
        self.assertEqual(llm.calls, 1)


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="offeragent-db-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        from src.db import Database

        self.db = Database(str(Path(self._tmp) / "test.db"))
        self.addCleanup(self.db.close)

    def test_insert_job_deduplicates_by_link(self):
        job = {"title": "Java 后端", "company": "A 公司", "link": "https://example.com/job/1"}
        first = self.db.insert_job(job, "Java")
        second = self.db.insert_job(job, "Java")
        self.assertIsInstance(first, int)
        self.assertIsNone(second)
        self.assertTrue(self.db.job_exists("https://example.com/job/1"))
        self.assertFalse(self.db.job_exists("https://example.com/job/2"))

    def test_stats_and_application_flow(self):
        job_id = self.db.insert_job({"title": "Java 后端", "link": "https://example.com/job/1"}, "Java")
        self.db.insert_score(job_id, {"score": 82, "reasons": ["匹配"], "risks": [], "recommend": True})
        stats = self.db.stats()
        self.assertEqual(stats["total_jobs"], 1)
        self.assertEqual(stats["candidates"], 1)
        self.assertEqual(stats["total_applied"], 0)

        self.db.record_application(job_id, "applied")
        self.assertEqual(self.db.stats()["total_applied"], 1)
        self.assertTrue(self.db.already_applied("https://example.com/job/1"))

    def test_pending_applications_filters_by_score_and_applied(self):
        high = self.db.insert_job({"title": "高匹配", "link": "https://example.com/job/high"}, "Java")
        low = self.db.insert_job({"title": "低匹配", "link": "https://example.com/job/low"}, "Java")
        self.db.insert_score(high, {"score": 88, "reasons": [], "risks": [], "recommend": True})
        self.db.insert_score(low, {"score": 55, "reasons": [], "risks": [], "recommend": False})

        pending = self.db.get_pending_applications(limit=10)
        self.assertEqual([row["id"] for row in pending], [high])
        self.assertEqual(pending[0]["score"], 88)

        self.db.record_application(high, "applied")
        self.assertEqual(self.db.get_pending_applications(limit=10), [])


class WebApiTest(unittest.TestCase):
    """使用独立临时目录作为 PROJECT_ROOT，避免污染仓库 data/。"""

    def setUp(self):
        from fastapi.testclient import TestClient
        from src import web

        self._tmp = tempfile.mkdtemp(prefix="offeragent-web-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        tmp_root = Path(self._tmp)
        shutil.copy(ROOT / "config.yaml", tmp_root / "config.yaml")
        cfg = yaml.safe_load((tmp_root / "config.yaml").read_text(encoding="utf-8"))
        cfg["database"]["path"] = "data/test.db"
        (tmp_root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
        (tmp_root / "resume.md").write_text("# 测试简历\n", encoding="utf-8")

        self._patch = mock.patch.object(web, "PROJECT_ROOT", tmp_root)
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.client = TestClient(web.app)
        self.web = web

    def test_index_page(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("offeragent", resp.text)
        self.assertIn("no-store", resp.headers.get("cache-control", ""))

    def test_stats_endpoint(self):
        resp = self.client.get("/api/stats")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        for key in ("total_jobs", "candidates", "total_applied", "today_applied"):
            self.assertIn(key, body)
            self.assertEqual(body[key], 0)

    def test_jobs_list_empty(self):
        resp = self.client.get("/api/jobs")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["total"], 0)
        self.assertEqual(body["items"], [])

    def test_clear_data_endpoint(self):
        db = self.web.get_db()
        try:
            job_id = db.insert_job({"title": "Java", "link": "https://example.com/job/1"}, "Java")
            db.insert_score(job_id, {"score": 80, "reasons": [], "risks": [], "recommend": True})
            db.record_application(job_id, "applied")
        finally:
            db.close()

        resp = self.client.post("/api/data/clear")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["message"], "数据已清空")

        db = self.web.get_db()
        try:
            self.assertEqual(db.stats()["total_jobs"], 0)
            self.assertEqual(db.stats()["total_applied"], 0)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
