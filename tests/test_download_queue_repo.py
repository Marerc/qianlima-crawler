import sqlite3
import unittest

from app.repositories.download_queue_repo import DownloadQueueRepository


class DownloadQueueRepoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""
            CREATE TABLE download_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                keyword TEXT,
                content_id TEXT NOT NULL,
                area_id TEXT,
                done INTEGER DEFAULT 0,
                updated_at TEXT,
                UNIQUE(task_id, content_id)
            )
            """)
        self.conn.commit()
        self.repo = DownloadQueueRepository()

    def tearDown(self) -> None:
        self.conn.close()

    def test_enqueue_and_mark_done(self) -> None:
        self.repo.enqueue_many(
            self.conn,
            task_id=1,
            keyword="k",
            items=[{"content_id": "c1", "area_id": "a1"}, {"content_id": "c2", "area_id": "a2"}],
        )
        pending = self.repo.list_pending(self.conn, task_id=1, keyword="k")
        self.assertEqual(len(pending), 2)

        self.repo.mark_done(self.conn, task_id=1, content_id="c1")
        pending2 = self.repo.list_pending(self.conn, task_id=1, keyword="k")
        self.assertEqual(len(pending2), 1)
        self.assertEqual(pending2[0]["content_id"], "c2")


if __name__ == "__main__":
    unittest.main()
