"""职位详情弹窗与列表渲染相关测试。"""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from src import web
from src.db import Database


def _extract_inline_script(html: str) -> str:
    match = re.search(r"<script>(.*?)</script>", html, re.S)
    assert match, "SPA 页面缺少内联脚本"
    return match.group(1)


class JobDetailApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "config.yaml").write_text(
            yaml.safe_dump({"database": {"path": "data/test.db"}, "search": {"keywords": ["Java"], "max_pages": 3}}),
            encoding="utf-8",
        )
        self._old_root = web.PROJECT_ROOT
        web.PROJECT_ROOT = self.root
        self.addCleanup(lambda: setattr(web, "PROJECT_ROOT", self._old_root))

        db = Database(str(self.root / "data/test.db"))
        self.job_id = db.insert_job(
            {
                "platform": "zhaopin",
                "title": "Java 后端工程师",
                "company": "示例公司",
                "salary": "20-30K",
                "location": "杭州",
                "experience": "3-5年",
                "education": "本科",
                "desc": "负责核心交易系统开发",
                "link": "https://example.com/job/1",
            },
            "Java",
        )
        db.insert_score(
            self.job_id,
            {"score": 86, "reasons": ["技能匹配", "项目相关"], "risks": ["薪资偏低"], "recommend": True},
        )
        db.close()
        self.client = TestClient(web.app)

    def test_detail_returns_reasons_and_risks_for_modal(self):
        resp = self.client.get(f"/api/jobs/{self.job_id}")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["title"], "Java 后端工程师")
        self.assertEqual(data["score"], 86)
        self.assertEqual(data["recommend"], 1)
        self.assertIn("技能匹配", data["reasons"])
        self.assertIn("薪资偏低", data["risks"])

    def test_detail_missing_job_returns_404(self):
        resp = self.client.get("/api/jobs/999999")
        self.assertEqual(resp.status_code, 404)


class JobDetailFrontendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = web.SPA_HTML
        cls.script = _extract_inline_script(cls.html)

    def test_spa_contains_detail_modal_and_entry(self):
        self.assertIn('id="detailMask"', self.html)
        self.assertIn('id="detailBody"', self.html)
        self.assertIn("function openJobDetail", self.script)
        self.assertIn("function renderJobDetail", self.script)
        self.assertIn("openJobDetail(${j.id})", self.script)
        self.assertIn("/api/jobs/", self.script)

    def test_applied_badge_no_longer_rendered_twice(self):
        self.assertNotIn("appliedBadge", self.script)

    def test_pagination_offset_aware_row_numbering(self):
        self.assertIn("const baseOffset = (currentPage - 1) * pageSize;", self.script)
        self.assertIn("numCell.textContent = baseOffset + visibleIndex", self.script)

    @unittest.skipUnless(shutil.which("node"), "需要 node 才能校验前端脚本")
    def test_inline_script_is_valid_javascript(self):
        proc = subprocess.run(
            ["node", "-e", "new Function(require('fs').readFileSync(0, 'utf8'))"],
            input=self.script.encode("utf-8"),
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8", "replace"))

    @unittest.skipUnless(shutil.which("node"), "需要 node 才能校验前端脚本")
    def test_parse_list_text_handles_python_and_json_lists(self):
        start = self.script.index("function parseListText")
        end = self.script.index("function renderDetailList")
        fn_src = self.script[start:end]
        inputs = [
            "['技能匹配', '项目相关']",
            '["a", "b"]',
            "[]",
            "",
            None,
            "['it\\'s ok']",
            ["x", "y"],
        ]
        node_src = (
            "const inputs = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n"
            + fn_src
            + "\nconsole.log(JSON.stringify(inputs.map(parseListText)));"
        )
        proc = subprocess.run(
            ["node", "-e", node_src],
            input=json.dumps(inputs).encode("utf-8"),
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8", "replace"))
        parsed = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(parsed[0], ["技能匹配", "项目相关"])
        self.assertEqual(parsed[1], ["a", "b"])
        self.assertEqual(parsed[2], [])
        self.assertEqual(parsed[3], [])
        self.assertEqual(parsed[4], [])
        self.assertEqual(parsed[5], ["it's ok"])
        self.assertEqual(parsed[6], ["x", "y"])


if __name__ == "__main__":
    unittest.main()
