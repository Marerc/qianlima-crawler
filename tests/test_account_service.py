import sqlite3
import unittest
from datetime import datetime

from app.services.account import (
    account_daily_remaining,
    create_account_from_scan,
    update_account_usage,
)


class AccountServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            '''
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                cookie TEXT NOT NULL,
                uid TEXT,
                openid TEXT,
                token TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_checked TEXT,
                last_error TEXT,
                daily_used INTEGER NOT NULL DEFAULT 0,
                daily_date TEXT
            )
            '''
        )
        self.conn.commit()

    def tearDown(self) -> None:
        self.conn.close()

    def test_daily_usage_rollover_and_remaining(self) -> None:
        yesterday = '2000-01-01'
        self.conn.execute(
            'INSERT INTO accounts(name, cookie, daily_used, daily_date, enabled) VALUES(?, ?, ?, ?, ?)',
            ('u1', 'cookie', 5, yesterday, 1),
        )
        self.conn.commit()
        account_id = int(self.conn.execute('SELECT id FROM accounts').fetchone()['id'])

        remaining_before = account_daily_remaining(self.conn, account_id, 30)
        self.assertEqual(remaining_before, 30)

        update_account_usage(self.conn, account_id, 3)
        remaining_after = account_daily_remaining(self.conn, account_id, 30)
        self.assertEqual(remaining_after, 27)

    def test_create_account_from_scan_is_idempotent(self) -> None:
        uid = 'uid-1'
        openid = 'openid-1'

        first_id = create_account_from_scan(self.conn, uid=uid, openid=openid, cookie='c1', name='n1')
        second_id = create_account_from_scan(self.conn, uid=uid, openid=openid, cookie='c2', name='n2')

        self.assertEqual(first_id, second_id)

        rows = self.conn.execute('SELECT * FROM accounts WHERE uid = ? AND openid = ?', (uid, openid)).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'n2')
        self.assertEqual(rows[0]['cookie'], 'c2')
        self.assertIsNotNone(rows[0]['last_checked'])


if __name__ == '__main__':
    unittest.main()
