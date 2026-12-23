"""职位 CSV 导出接口测试。"""

import csv
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent


class ExportCsvTest(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from src import web

        self._tmp = tempfile.mkdtemp(prefix="offeragent-export-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        tmp_root = Path(self._tmp)
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
        cfg["database"]["path"] = "data/test.db"
        (tmp_root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")

        self._patch = mock.patch.object(web, "PROJECT_ROOT", tmp_root)
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.web = web
        self.client = TestClient(web.app)

        db = web.get_db()
        try:
            job_high = db.insert_job(
                {"title": "Java 后端", "company": "A 公司", "salary": "15k", "location": "广州",
                 "experience": "3年", "education": "本科", "platform": "zhaopin",
                 "link": "https://example.com/job/1"},
                "Java后端",
            )
            db.insert_score(job_high, {"score": 88, "reasons": "['技能匹配']", "risks": [], "recommend": True})
            db.record_application(job_high, "applied")
            db.insert_job(
                {"title": "Python 开发", "company": "B 公司", "platform": "boss",
                 "link": "https://example.com/job/2"},
                "Python",
            )
        finally:
            db.close()

    def _csv_rows(self, response):
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"), "CSV 应带 UTF-8 BOM 以便 Excel 识别")
        return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))

    def test_export_returns_all_jobs_sorted_by_score(self):
        resp = self.client.get("/api/export/jobs.csv")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp.headers["content-type"])
        self.assertIn("attachment", resp.headers["content-disposition"])
        self.assertIn("offeragent-jobs.csv", resp.headers["content-disposition"])

        rows = self._csv_rows(resp)
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["职位"] for r in rows], ["Java 后端", "Python 开发"])
        first = rows[0]
        self.assertEqual(first["公司"], "A 公司")
        self.assertEqual(first["匹配分数"], "88")
        self.assertEqual(first["是否已投递"], "是")
        self.assertEqual(first["链接"], "https://example.com/job/1")
        self.assertEqual(rows[1]["匹配分数"], "")
        self.assertEqual(rows[1]["是否已投递"], "否")

    def test_export_filters_by_min_score(self):
        rows = self._csv_rows(self.client.get("/api/export/jobs.csv", params={"min_score": 80}))
        self.assertEqual([r["职位"] for r in rows], ["Java 后端"])

    def test_export_filters_by_platform(self):
        rows = self._csv_rows(self.client.get("/api/export/jobs.csv", params={"platform": "boss"}))
        self.assertEqual([r["职位"] for r in rows], ["Python 开发"])

    def test_export_empty_database_has_header_only(self):
        db = self.web.get_db()
        try:
            db._conn.execute("DELETE FROM applications")
            db._conn.execute("DELETE FROM job_scores")
            db._conn.execute("DELETE FROM jobs")
            db._conn.commit()
        finally:
            db.close()
        resp = self.client.get("/api/export/jobs.csv")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self._csv_rows(resp), [])


if __name__ == "__main__":
    unittest.main()
