from __future__ import annotations

from datetime import datetime
from typing import Any


class DownloadQueueRepository:
    def enqueue_many(self, conn, task_id: int, keyword: str, items: list[dict[str, Any]], commit: bool = True) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        rows = []
        for item in items:
            rows.append((task_id, keyword, str(item.get("content_id")), str(item.get("area_id") or ""), 0, now))
        if not rows:
            return
        conn.executemany(
            """
            INSERT INTO download_queue(task_id, keyword, content_id, area_id, done, updated_at)
            VALUES(?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id, content_id) DO UPDATE SET
              keyword = excluded.keyword,
              area_id = excluded.area_id,
              updated_at = excluded.updated_at
            """,
            rows,
        )
        if commit:
            conn.commit()

    def list_pending(self, conn, task_id: int, keyword: str) -> list[dict]:
        rows = conn.execute(
            """
            SELECT content_id, area_id
            FROM download_queue
            WHERE task_id = ? AND keyword = ? AND done = 0
            ORDER BY id ASC
            """,
            (task_id, keyword),
        ).fetchall()
        return [dict(row) for row in rows]

    def mark_done(self, conn, task_id: int, content_id: str, commit: bool = True) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "UPDATE download_queue SET done = 1, updated_at = ? WHERE task_id = ? AND content_id = ?",
            (now, task_id, str(content_id)),
        )
        if commit:
            conn.commit()

    def mark_done_many(self, conn, task_id: int, content_ids: list[str], commit: bool = True) -> None:
        if not content_ids:
            return
        now = datetime.now().isoformat(timespec="seconds")
        params = [(now, task_id, str(content_id)) for content_id in content_ids]
        conn.executemany(
            "UPDATE download_queue SET done = 1, updated_at = ? WHERE task_id = ? AND content_id = ?",
            params,
        )
        if commit:
            conn.commit()
