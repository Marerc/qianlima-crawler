from __future__ import annotations

from datetime import datetime
from typing import Any


class CrawlStateRepository:
    def get_detail_state(self, conn, task_id: int, content_id: str) -> dict[str, Any] | None:
        row = conn.execute(
            "SELECT * FROM detail_state WHERE task_id = ? AND content_id = ?",
            (task_id, content_id),
        ).fetchone()
        return dict(row) if row else None

    def upsert_detail_state(
        self,
        conn,
        task_id: int,
        content_id: str,
        area_id: str,
        folder_name: str,
        detail_done: int,
        md_done: int,
    ) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO detail_state(task_id, content_id, area_id, folder_name, detail_done, md_done, updated_at)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id, content_id) DO UPDATE SET
              area_id = excluded.area_id,
              folder_name = excluded.folder_name,
              detail_done = excluded.detail_done,
              md_done = excluded.md_done,
              updated_at = excluded.updated_at
            """,
            (task_id, content_id, area_id, folder_name, detail_done, md_done, now),
        )
        conn.commit()

    def upsert_attachment(self, conn, task_id: int, content_id: str, title: str, url: str, file_path: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO attachment_state(task_id, content_id, title, url, file_path, downloaded, updated_at)
            VALUES(?, ?, ?, ?, ?, 0, ?)
            ON CONFLICT(task_id, content_id, url) DO UPDATE SET
              title = excluded.title,
              file_path = excluded.file_path,
              updated_at = excluded.updated_at
            """,
            (task_id, content_id, title, url, file_path, now),
        )
        conn.commit()

    def list_attachments(self, conn, task_id: int, content_id: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            "SELECT * FROM attachment_state WHERE task_id = ? AND content_id = ?",
            (task_id, content_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def mark_attachment_done(self, conn, attachment_id: int) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "UPDATE attachment_state SET downloaded = 1, updated_at = ? WHERE id = ?",
            (now, attachment_id),
        )
        conn.commit()

    def upsert_downloaded_item(
        self, conn, task_id: int, content_id: str, detail_data: dict[str, Any], folder_name: str
    ) -> None:
        summary = detail_data.get("summary", {}) if detail_data else {}
        item_no = summary.get("itemNo") or ""
        title = summary.get("title") or detail_data.get("title") or ""
        area_name = summary.get("areaName") or detail_data.get("areaName") or ""
        amount_unit = summary.get("amountUnit") or detail_data.get("amountUnit") or ""
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO downloaded_items(
                task_id, content_id, item_no, title, area_name, amount_unit, folder_name, updated_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id, content_id) DO UPDATE SET
              item_no = excluded.item_no,
              title = excluded.title,
              area_name = excluded.area_name,
              amount_unit = excluded.amount_unit,
              folder_name = excluded.folder_name,
              updated_at = excluded.updated_at
            """,
            (task_id, content_id, str(item_no), title, area_name, amount_unit, folder_name, now),
        )
        conn.commit()

    def upsert_downloaded_attachment(
        self,
        conn,
        task_id: int,
        content_id: str,
        name: str,
        file_path: str,
        file_type: str,
    ) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO downloaded_attachments(task_id, content_id, name, file_path, file_type, updated_at)
            VALUES(?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id, content_id, file_path) DO UPDATE SET
              name = excluded.name,
              file_type = excluded.file_type,
              updated_at = excluded.updated_at
            """,
            (task_id, content_id, name, file_path, file_type, now),
        )
        conn.commit()
