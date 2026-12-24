import tempfile
import unittest
from pathlib import Path

from src.db import Database


class SqliteWalTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "wal_test.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_journal_mode_is_wal(self):
        db = Database(str(self.db_path))
        try:
            mode = db._conn.execute("PRAGMA journal_mode").fetchone()[0]
            timeout = db._conn.execute("PRAGMA busy_timeout").fetchone()[0]
        finally:
            db.close()
        self.assertEqual(mode.lower(), "wal")
        self.assertGreaterEqual(timeout, 5000)

    def test_data_survives_reopen_with_wal(self):
        db = Database(str(self.db_path))
        job_id = db.insert_job({"title": "Java 后端", "company": "A", "link": "https://e.com/1"}, "Java")
        db.record_application(job_id, "applied")
        db.close()

        reopened = Database(str(self.db_path))
        try:
            stats = reopened.stats()
        finally:
            reopened.close()
        self.assertEqual(stats["total_jobs"], 1)
        self.assertEqual(stats["total_applied"], 1)

    def test_second_connection_can_read_while_first_is_open(self):
        writer = Database(str(self.db_path))
        try:
            writer.insert_job({"title": "Python 后端", "company": "B", "link": "https://e.com/2"}, "Python")
            reader = Database(str(self.db_path))
            try:
                stats = reader.stats()
            finally:
                reader.close()
            self.assertEqual(stats["total_jobs"], 1)
        finally:
            writer.close()


if __name__ == "__main__":
    unittest.main()
