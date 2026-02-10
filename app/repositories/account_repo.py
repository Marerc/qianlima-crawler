from __future__ import annotations

from datetime import datetime


class AccountRepository:
    def list_all(self, conn) -> list[dict]:
        rows = conn.execute("SELECT * FROM accounts ORDER BY id DESC").fetchall()
        return [dict(row) for row in rows]

    def get_by_id(self, conn, account_id: int) -> dict | None:
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        return dict(row) if row else None

    def create(self, conn, name: str, cookie: str, token: str, enabled: bool) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        cursor = conn.execute(
            "INSERT INTO accounts(name, cookie, token, enabled, last_checked) VALUES(?, ?, ?, ?, ?)",
            (name, cookie, token, 1 if enabled else 0, now),
        )
        conn.commit()
        return int(cursor.lastrowid)

    def find_id_by_uid_openid(self, conn, uid: str, openid: str) -> int | None:
        row = conn.execute(
            "SELECT id FROM accounts WHERE uid = ? AND openid = ? ORDER BY id DESC LIMIT 1",
            (uid, openid),
        ).fetchone()
        if not row:
            return None
        return int(row["id"])

    def update_scan_account(self, conn, account_id: int, name: str, cookie: str, token: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            UPDATE accounts
            SET name = ?, cookie = ?, token = ?, enabled = 1, last_checked = ?, last_error = NULL
            WHERE id = ?
            """,
            (name, cookie, token, now, account_id),
        )
        conn.commit()

    def create_from_scan(self, conn, uid: str, openid: str, name: str, cookie: str, token: str) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        cursor = conn.execute(
            "INSERT INTO accounts(name, cookie, uid, openid, token, enabled, last_checked) VALUES(?, ?, ?, ?, ?, ?, ?)",
            (name, cookie, uid, openid, token, 1, now),
        )
        conn.commit()
        return int(cursor.lastrowid)

    def update_name(self, conn, account_id: int, name: str) -> None:
        conn.execute("UPDATE accounts SET name = ? WHERE id = ?", (name, account_id))
        conn.commit()

    def update_cookie(self, conn, account_id: int, cookie: str, token: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "UPDATE accounts SET cookie = ?, token = ?, last_checked = ?, last_error = NULL WHERE id = ?",
            (cookie, token, now, account_id),
        )
        conn.commit()

    def toggle_enabled(self, conn, account_id: int) -> None:
        conn.execute("UPDATE accounts SET enabled = CASE enabled WHEN 1 THEN 0 ELSE 1 END WHERE id = ?", (account_id,))
        conn.commit()

    def delete(self, conn, account_id: int) -> None:
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        conn.commit()

    def get_uid_openid(self, conn, account_id: int) -> tuple[str | None, str | None]:
        row = conn.execute("SELECT uid, openid FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if not row:
            return None, None
        return row["uid"], row["openid"]

    def pick_first_enabled(self, conn) -> dict | None:
        row = conn.execute("SELECT * FROM accounts WHERE enabled = 1 ORDER BY id ASC").fetchone()
        return dict(row) if row else None

    def list_enabled(self, conn) -> list[dict]:
        rows = conn.execute("SELECT * FROM accounts WHERE enabled = 1 ORDER BY id ASC").fetchall()
        return [dict(row) for row in rows]

    def get_daily_usage(self, conn, account_id: int) -> tuple[int, str | None] | None:
        row = conn.execute("SELECT daily_used, daily_date FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if not row:
            return None
        return int(row["daily_used"] or 0), row["daily_date"]

    def update_daily_usage(self, conn, account_id: int, daily_used: int, daily_date: str) -> None:
        conn.execute(
            "UPDATE accounts SET daily_used = ?, daily_date = ? WHERE id = ?", (daily_used, daily_date, account_id)
        )
        conn.commit()
