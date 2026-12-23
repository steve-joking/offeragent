"""职位 CSV 导出接口测试（标准库 unittest，无额外依赖）。

运行：python -m unittest discover -s tests -p "test_*.py" -v
"""

import csv
import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src import web
from src.db import Database


class ExportJobsCsvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"

        db = Database(str(self.db_path))
        self.job_excel = db.insert_job(
            {
                "title": 'Java, "高级" 工程师\n急招',
                "company": "=HYPERLINK(\"http://evil.example\",\"点我\")",
                "salary": "-5k",
                "location": "广州",
                "experience": "3-5年",
                "education": "本科",
                "platform": "zhaopin",
                "link": "https://example.com/job/1?a=1&b=2",
            },
            "Java",
        )
        self.job_boss = db.insert_job(
            {
                "title": "Python 开发工程师",
                "company": "乙公司",
                "salary": "20k-30k",
                "location": "深圳",
                "platform": "boss",
                "link": "https://example.com/job/2",
            },
            "Python",
        )
        self.job_unscored = db.insert_job(
            {
                "title": "测试工程师",
                "company": "丙公司",
                "salary": "10k",
                "location": "广州",
                "platform": "zhaopin",
                "link": "https://example.com/job/3",
            },
            "测试",
        )
        # 同一职位两条评分：导出应取最新一条（60，而不是 90）
        db.insert_score(self.job_excel, {"score": 90, "reasons": [], "risks": [], "recommend": True})
        db.insert_score(self.job_excel, {"score": 60, "reasons": [], "risks": [], "recommend": False})
        db.insert_score(self.job_boss, {"score": 85, "reasons": [], "risks": [], "recommend": True})
        db.close()

        self._orig_get_db = web.get_db
        web.get_db = lambda: Database(str(self.db_path))
        self.client = TestClient(web.app)

    def tearDown(self):
        web.get_db = self._orig_get_db
        self.tmp.cleanup()

    def _parse(self, resp):
        text = resp.content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(text)))

    def test_export_headers_and_attachment(self):
        r = self.client.get("/api/export/jobs.csv")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["content-type"].startswith("text/csv"))
        self.assertIn("attachment; filename=", r.headers["content-disposition"])
        self.assertIn("jobs_", r.headers["content-disposition"])
        self.assertTrue(r.content.startswith("\ufeff".encode("utf-8")))
        rows = self._parse(r)
        self.assertEqual(
            rows[0],
            ["职位", "公司", "薪资", "城市", "经验", "学历", "平台", "评分", "链接", "关键词", "抓取时间"],
        )

    def test_export_rows_sorted_by_latest_score(self):
        rows = self._parse(self.client.get("/api/export/jobs.csv"))
        body = rows[1:]
        self.assertEqual(len(body), 3)
        # 85 > 60 > 未评分，未评分排在最后
        self.assertEqual([r[7] for r in body], ["85", "60", ""])
        self.assertEqual(body[1][1], "'=HYPERLINK(\"http://evil.example\",\"点我\")")
        self.assertEqual(body[0][2], "20k-30k")
        self.assertEqual(body[1][4], "3-5年")
        self.assertEqual(body[2][4], "")

    def test_export_preserves_commas_quotes_and_newlines(self):
        rows = self._parse(self.client.get("/api/export/jobs.csv"))
        excel_row = rows[2]
        self.assertEqual(excel_row[0], 'Java, "高级" 工程师\n急招')
        self.assertEqual(excel_row[8], "https://example.com/job/1?a=1&b=2")
        self.assertEqual(excel_row[9], "Java")

    def test_export_neutralizes_formula_like_cells(self):
        rows = self._parse(self.client.get("/api/export/jobs.csv"))
        excel_row = rows[2]
        self.assertTrue(excel_row[1].startswith("'=HYPERLINK"))
        self.assertEqual(excel_row[2], "'-5k")

    def test_filter_platform_and_min_score(self):
        zhaopin_rows = self._parse(
            self.client.get("/api/export/jobs.csv", params={"platform": "zhaopin"})
        )[1:]
        self.assertEqual(len(zhaopin_rows), 2)
        self.assertTrue(all(r[6] == "zhaopin" for r in zhaopin_rows))

        high_rows = self._parse(
            self.client.get("/api/export/jobs.csv", params={"min_score": 70})
        )[1:]
        self.assertEqual([r[0] for r in high_rows], ["Python 开发工程师"])

        none_rows = self._parse(
            self.client.get("/api/export/jobs.csv", params={"platform": "boss", "min_score": 90})
        )[1:]
        self.assertEqual(none_rows, [])

    def test_invalid_min_score_rejected(self):
        self.assertEqual(
            self.client.get("/api/export/jobs.csv", params={"min_score": -1}).status_code, 422
        )
        self.assertEqual(
            self.client.get("/api/export/jobs.csv", params={"min_score": 101}).status_code, 422
        )


if __name__ == "__main__":
    unittest.main()
