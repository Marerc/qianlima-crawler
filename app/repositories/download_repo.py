from __future__ import annotations


class DownloadRepository:
    def list_downloaded_items(self, conn) -> list[dict]:
        items = conn.execute("""
            SELECT * FROM downloaded_items
            ORDER BY updated_at DESC
            """).fetchall()
        return [dict(row) for row in items]

    def list_downloaded_attachments(self, conn, task_id: int | None = None) -> list[dict]:
        if task_id is None:
            rows = conn.execute("""
                SELECT * FROM downloaded_attachments
                ORDER BY id ASC
                """).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM downloaded_attachments
                WHERE task_id = ?
                ORDER BY id ASC
                """,
                (task_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_downloaded_items_by_task(self, conn, task_id: int) -> list[dict]:
        rows = conn.execute(
            """
            SELECT * FROM downloaded_items
            WHERE task_id = ?
            ORDER BY updated_at DESC
            """,
            (task_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def count_search_results(self, conn, task_id: int) -> int:
        return int(
            conn.execute(
                "SELECT COUNT(1) AS cnt FROM search_results WHERE task_id = ?",
                (task_id,),
            ).fetchone()["cnt"]
        )

    def list_search_results_page(self, conn, task_id: int, page_size: int, offset: int) -> list[dict]:
        rows = conn.execute(
            """
            SELECT keyword, content_id, title, area_name, update_time, amount_unit, downloaded
            FROM search_results
            WHERE task_id = ?
            ORDER BY update_time DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (task_id, page_size, offset),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_search_results_all(self, conn, task_id: int) -> list[dict]:
        rows = conn.execute(
            """
            SELECT keyword, content_id, title, area_name, update_time, amount_unit, downloaded
            FROM search_results
            WHERE task_id = ?
            ORDER BY update_time DESC, id DESC
            """,
            (task_id,),
        ).fetchall()
        return [dict(row) for row in rows]
