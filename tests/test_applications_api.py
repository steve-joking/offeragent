"""投递记录接口测试（标准库 unittest，无额外依赖）。

运行：python -m unittest discover -s tests -p "test_*.py" -v
"""

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src import web
from src.db import Database


class ApplicationsApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"

        db = Database(str(self.db_path))
        self.job1 = db.insert_job(
            {
                "title": "Java 后端工程师",
                "company": "甲公司",
                "salary": "15k-20k",
                "location": "广州",
                "link": "https://example.com/job/1",
            },
            "Java",
        )
        self.job2 = db.insert_job(
            {
                "title": "Python 开发工程师",
                "company": "乙公司",
                "salary": "18k-25k",
                "location": "深圳",
                "link": "https://example.com/job/2",
            },
            "Python",
        )
        self.job3 = db.insert_job(
            {
                "title": "测试开发工程师",
                "company": "丙公司",
                "salary": "12k",
                "location": "广州",
                "link": "https://example.com/job/3",
            },
            "测试",
        )
        db.record_application(self.job1, "applied")
        db.record_application(self.job2, "applied")
        db.record_application(self.job3, "failed")
        # 固定时间戳，保证排序断言稳定
        cur = db._conn.cursor()
        cur.execute(
            "UPDATE applications SET applied_at = 1000 WHERE job_id = ?", (self.job1,)
        )
        cur.execute(
            "UPDATE applications SET applied_at = 2000 WHERE job_id = ?", (self.job2,)
        )
        cur.execute(
            "UPDATE applications SET applied_at = 3000 WHERE job_id = ?", (self.job3,)
        )
        cur.execute(
            "UPDATE applications SET note = '按钮未找到' WHERE job_id = ?", (self.job3,)
        )
        db._conn.commit()
        db.close()

        self._orig_get_db = web.get_db
        web.get_db = lambda: Database(str(self.db_path))
        self.client = TestClient(web.app)

    def tearDown(self):
        web.get_db = self._orig_get_db
        self.tmp.cleanup()

    def test_list_returns_total_and_newest_first(self):
        r = self.client.get("/api/applications")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["offset"], 0)
        self.assertEqual(data["limit"], 20)
        self.assertEqual(
            [x["title"] for x in data["items"]],
            ["测试开发工程师", "Python 开发工程师", "Java 后端工程师"],
        )

    def test_items_include_status_note_and_job_fields(self):
        items = self.client.get("/api/applications").json()["items"]
        failed = items[0]
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["note"], "按钮未找到")
        self.assertEqual(failed["company"], "丙公司")
        self.assertEqual(failed["link"], "https://example.com/job/3")
        self.assertIsInstance(failed["id"], int)
        self.assertEqual(items[1]["status"], "applied")

    def test_offset_and_limit_pagination(self):
        page = self.client.get("/api/applications", params={"offset": 1, "limit": 1})
        self.assertEqual(page.status_code, 200)
        data = page.json()
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["offset"], 1)
        self.assertEqual(data["limit"], 1)
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["title"], "Python 开发工程师")

    def test_empty_result(self):
        empty_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(empty_tmp.cleanup)
        empty_path = str(Path(empty_tmp.name) / "empty.db")
        Database(empty_path).close()
        web.get_db = lambda: Database(empty_path)
        r = self.client.get("/api/applications")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"items": [], "total": 0, "offset": 0, "limit": 20})

    def test_invalid_pagination_params_rejected(self):
        self.assertEqual(
            self.client.get("/api/applications", params={"limit": 0}).status_code, 422
        )
        self.assertEqual(
            self.client.get("/api/applications", params={"limit": 101}).status_code, 422
        )
        self.assertEqual(
            self.client.get("/api/applications", params={"offset": -1}).status_code, 422
        )


if __name__ == "__main__":
    unittest.main()
