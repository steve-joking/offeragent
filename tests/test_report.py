import importlib.util
import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path

from src.db import Database

_SPEC = importlib.util.spec_from_file_location(
    "offeragent_report", Path(__file__).resolve().parents[1] / "scripts" / "report.py"
)
report = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(report)


def _seed(db_path: Path, rows: list[dict]) -> None:
    db = Database(str(db_path))
    for row in rows:
        job_id = db.insert_job(row, row.get("keywords", ""))
        if row.get("score") is not None:
            db.insert_score(
                job_id,
                {
                    "score": row["score"],
                    "reasons": row.get("reasons", ["技能匹配"]),
                    "risks": [],
                    "recommend": row["score"] >= 70,
                },
            )
        for status, note in row.get("apps", []):
            db.record_application(job_id, status)
            if note:
                db._conn.execute(
                    "UPDATE applications SET note=? WHERE job_id=? AND status=?",
                    (note, job_id, status),
                )
    db._conn.commit()
    db.close()


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "agent.db"
        _seed(
            self.db,
            [
                {
                    "title": "Java 后端开发工程师",
                    "company": "云启科技",
                    "salary": "15k-25k",
                    "location": "广州",
                    "platform": "zhaopin",
                    "link": "https://example.com/j/1",
                    "score": 88,
                    "apps": [("applied", "已投递")],
                },
                {
                    "title": "Python 后端开发",
                    "company": "数智科技",
                    "salary": "14k-22k",
                    "location": "广州",
                    "platform": "zhaopin",
                    "link": "https://example.com/j/2",
                    "score": 76,
                    "apps": [("failed", "未找到投递按钮")],
                },
                {
                    "title": "测试开发工程师",
                    "company": "云帆科技",
                    "salary": "13k-20k",
                    "location": "北京",
                    "platform": "boss",
                    "link": "https://example.com/j/3",
                    "score": 58,
                    "apps": [],
                },
                {
                    "title": "数据开发（未评分）",
                    "company": "汇智",
                    "salary": "16k-24k",
                    "location": "上海",
                    "platform": "boss",
                    "link": "https://example.com/j/4",
                    "score": None,
                },
            ],
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_snapshot_reads_latest_score_only(self):
        db = Database(str(self.db))
        # 同一链接重复 insert 会被忽略，这里直接给已有职位追加一条更低分
        db.insert_job(
            {"title": "Java 后端开发工程师", "link": "https://example.com/j/1"}, "kw"
        )
        cur = db._conn.execute("SELECT id FROM jobs WHERE link=?", ("https://example.com/j/1",))
        real_id = cur.fetchone()[0]
        db.insert_score(real_id, {"score": 61, "reasons": [], "risks": [], "recommend": False})
        db.close()
        snap = report.load_snapshot(self.db)
        self.assertEqual(len(snap["jobs"]), 4)
        self.assertEqual(snap["scores"][real_id]["score"], 61)

    def test_overview_metrics(self):
        snap = report.load_snapshot(self.db)
        md = report.build_report(snap, top=2, now=datetime(2026, 1, 2, 3, 4))
        self.assertIn("生成时间：2026-01-02 03:04", md)
        self.assertIn("| 已抓取职位 | 4 |", md)
        self.assertIn("| 已评分职位 | 3 |", md)
        self.assertIn("| 平均分 / 最高分 | 74.0 / 88 |", md)
        self.assertIn("| 70 分以上职位 | 2 |", md)
        self.assertIn("| 已投递成功 | 1 |", md)
        self.assertIn("| 投递失败 | 1 |", md)
        self.assertIn("| 投递成功率 | 50.0% |", md)
        self.assertIn("| 高分职位转化率 | 50.0% |", md)

    def test_platform_and_score_bands(self):
        md = report.build_report(report.load_snapshot(self.db))
        self.assertIn("| zhaopin | 2 | 2 | 82.0 |", md)
        self.assertIn("| boss | 2 | 1 | 58.0 |", md)
        self.assertIn("| 高度匹配 (85+) | 1 | 33.3% |", md)
        self.assertIn("| 良好匹配 (70-84) | 1 | 33.3% |", md)
        self.assertIn("| 部分匹配 (50-69) | 1 | 33.3% |", md)
        self.assertIn("| 不匹配 (<50) | 0 | 0.0% |", md)

    def test_top_jobs_limit_and_order(self):
        md = report.build_report(report.load_snapshot(self.db), top=2)
        top_section = md.split("## 四、高分职位 Top 2", 1)[1].split("## 五、", 1)[0]
        self.assertIn("| 1 | 88 | Java 后端开发工程师 |", top_section)
        self.assertIn("| 2 | 76 | Python 后端开发 |", top_section)
        self.assertNotIn("测试开发工程师", top_section)
        self.assertIn("| 是 |", top_section)

    def test_failed_applications_listed_for_retry(self):
        md = report.build_report(report.load_snapshot(self.db))
        self.assertIn("### 需重试的投递", md)
        self.assertIn("| Python 后端开发 | 数智科技 | failed | 未找到投递按钮 |", md)
        self.assertNotIn("| Java 后端开发工程师 | 云启科技 | applied", md)

    def test_empty_database_renders_placeholders(self):
        empty = Path(self.tmp.name) / "empty.db"
        Database(str(empty)).close()
        md = report.build_report(report.load_snapshot(empty))
        self.assertIn("（暂无职位数据）", md)
        self.assertIn("（暂无评分数据）", md)
        self.assertIn("（暂无投递记录）", md)
        self.assertIn("| 平均分 / 最高分 | - / - |", md)
        self.assertIn("| 投递成功率 | - |", md)

    def test_markdown_escaping_and_parse_list(self):
        self.assertEqual(report._md(None), "-")
        self.assertEqual(report._md("a|b\nc"), "a\\|b c")
        self.assertEqual(report._parse_list('["技能匹配", "项目相关"]'), ["技能匹配", "项目相关"])
        self.assertEqual(report._parse_list("['单引号']"), ["单引号"])
        self.assertEqual(report._parse_list("纯文本"), ["纯文本"])
        self.assertEqual(report._parse_list(""), [])

    def test_cli_writes_output_file(self):
        out = Path(self.tmp.name) / "out" / "report.md"
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = report.main(["--db", str(self.db), "--out", str(out), "--top", "3"])
        self.assertEqual(code, 0)
        text = out.read_text(encoding="utf-8")
        self.assertIn("# offeragent 投递复盘报告", text)
        self.assertIn("## 四、高分职位 Top 3", text)
        self.assertIn("报告已生成", buf.getvalue())

    def test_cli_missing_db_returns_error(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = report.main(["--db", str(Path(self.tmp.name) / "missing.db")])
        self.assertEqual(code, 2)
        self.assertIn("数据库不存在", err.getvalue())

    def test_readonly_connection_cannot_write(self):
        conn = report.connect_readonly(self.db)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM jobs")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
