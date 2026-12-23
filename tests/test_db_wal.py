"""数据库并发相关配置测试：WAL 日志模式与 busy_timeout。"""

import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.db import Database


class DatabaseConcurrencyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="offeragent-wal-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        self.db_path = Path(self._tmp) / "test.db"
        self.db = Database(str(self.db_path))
        self.addCleanup(self.db.close)

    def test_journal_mode_is_wal(self):
        mode = self.db._conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(str(mode).lower(), "wal")

    def test_busy_timeout_configured(self):
        timeout = self.db._conn.execute("PRAGMA busy_timeout").fetchone()[0]
        self.assertEqual(timeout, 30000)

    def test_other_connection_reads_committed_data(self):
        job_id = self.db.insert_job({"title": "Java 后端", "link": "https://example.com/wal/1"}, "Java")
        self.db.insert_score(job_id, {"score": 80, "reasons": [], "risks": [], "recommend": True})

        other = Database(str(self.db_path))
        try:
            self.assertEqual(other.stats()["total_jobs"], 1)
            self.assertEqual([r["id"] for r in other.get_pending_applications(limit=5)], [job_id])
        finally:
            other.close()

    def test_reader_not_blocked_while_writer_transaction_open(self):
        # WAL 模式下读事务不会被未提交的写事务阻塞
        reader = sqlite3.connect(str(self.db_path), timeout=1)
        self.addCleanup(reader.close)
        self.db._conn.execute("BEGIN IMMEDIATE")
        self.db._conn.execute(
            "INSERT INTO jobs (title, link) VALUES (?, ?)", ("进行中", "https://example.com/wal/tx")
        )
        try:
            count = reader.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            self.assertEqual(count, 0)  # 未提交的数据对读连接不可见，但读取本身不被阻塞
        finally:
            self.db._conn.rollback()


if __name__ == "__main__":
    unittest.main()
