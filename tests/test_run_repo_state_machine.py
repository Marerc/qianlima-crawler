import sqlite3
import unittest
from datetime import datetime

from app.repositories.run_repo import RunRepository


class RunRepoStateMachineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            '''
            CREATE TABLE runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                status TEXT,
                message TEXT,
                new_count INTEGER DEFAULT 0,
                downloaded_count INTEGER DEFAULT 0,
                stop_requested INTEGER DEFAULT 0
            )
            '''
        )
        self.conn.execute(
            '''
            CREATE TABLE task_state (
                task_id INTEGER PRIMARY KEY,
                status TEXT,
                last_run_id INTEGER,
                updated_at TEXT
            )
            '''
        )
        self.conn.commit()
        self.repo = RunRepository()

    def tearDown(self) -> None:
        self.conn.close()

    def test_reject_invalid_transition(self) -> None:
        now = datetime.now().isoformat(timespec='seconds')
        self.repo.upsert_task_state(self.conn, 1, 'running', 1, now)
        self.repo.upsert_task_state(self.conn, 1, 'idle', 1, now)
        row = self.repo.get_task_state(self.conn, 1)
        self.assertEqual(row['status'], 'running')

    def test_allow_running_to_success(self) -> None:
        now = datetime.now().isoformat(timespec='seconds')
        self.repo.upsert_task_state(self.conn, 2, 'running', 2, now)
        self.repo.upsert_task_state(self.conn, 2, 'success', 2, now)
        row = self.repo.get_task_state(self.conn, 2)
        self.assertEqual(row['status'], 'success')


if __name__ == '__main__':
    unittest.main()
