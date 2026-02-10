from __future__ import annotations

from datetime import datetime
from typing import Any


class SearchResultRepository:
    def list_content_ids(self, conn, task_id: int, keyword: str) -> set[str]:
        rows = conn.execute(
            "SELECT content_id FROM search_results WHERE task_id = ? AND keyword = ?",
            (task_id, keyword),
        ).fetchall()
        return {str(row["content_id"]) for row in rows}

    def upsert_many(self, conn, task_id: int, keyword: str, results: list[dict[str, Any]], commit: bool = True) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        rows = []
        for row in results:
            rows.append(
                (
                    task_id,
                    keyword,
                    str(row.get("contentId", "")),
                    str(row.get("areaId", "")),
                    row.get("title", ""),
                    row.get("areaName", ""),
                    row.get("updateTime", ""),
                    row.get("amountUnit", ""),
                    0,
                    now,
                )
            )
        if not rows:
            return
        conn.executemany(
            """
            INSERT INTO search_results(
                task_id, keyword, content_id, area_id, title,
                area_name, update_time, amount_unit, downloaded, updated_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id, content_id) DO UPDATE SET
              keyword = excluded.keyword,
              area_id = excluded.area_id,
              title = excluded.title,
              area_name = excluded.area_name,
              update_time = excluded.update_time,
              amount_unit = excluded.amount_unit,
              downloaded = excluded.downloaded,
              updated_at = excluded.updated_at
            """,
            rows,
        )
        if commit:
            conn.commit()

    def mark_downloaded(self, conn, task_id: int, content_id: str, downloaded: bool, commit: bool = True) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            UPDATE search_results SET downloaded = ?, updated_at = ?
            WHERE task_id = ? AND content_id = ?
            """,
            (1 if downloaded else 0, now, task_id, str(content_id)),
        )
        if commit:
            conn.commit()

    def mark_downloaded_many(
        self, conn, task_id: int, content_ids: list[str], downloaded: bool, commit: bool = True
    ) -> None:
        if not content_ids:
            return
        now = datetime.now().isoformat(timespec="seconds")
        params = [(1 if downloaded else 0, now, task_id, str(content_id)) for content_id in content_ids]
        conn.executemany(
            """
            UPDATE search_results SET downloaded = ?, updated_at = ?
            WHERE task_id = ? AND content_id = ?
            """,
            params,
        )
        if commit:
            conn.commit()

    def list_pending(self, conn, task_id: int, keyword: str) -> list[dict]:
        rows = conn.execute(
            """
            SELECT content_id, area_id FROM search_results
            WHERE task_id = ? AND keyword = ? AND downloaded = 0
            ORDER BY update_time DESC, id DESC
            """,
            (task_id, keyword),
        ).fetchall()
        return [dict(row) for row in rows]
