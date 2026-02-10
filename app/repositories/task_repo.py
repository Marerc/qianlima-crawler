from __future__ import annotations

from datetime import datetime


class TaskRepository:
    def list_with_schedule_and_state(self, conn) -> list[dict]:
        rows = conn.execute(
            '''
            SELECT t.*, s.kind, s.cron_expr, s.interval_seconds, s.enabled AS schedule_enabled,
                   ts.status AS run_status, ts.last_run_id
            FROM tasks t
            LEFT JOIN schedules s ON s.task_id = t.id
            LEFT JOIN task_state ts ON ts.task_id = t.id
            ORDER BY t.id DESC
            '''
        ).fetchall()
        return [dict(row) for row in rows]

    def get_with_schedule_and_state(self, conn, task_id: int) -> dict | None:
        row = conn.execute(
            '''
            SELECT t.*, s.kind, s.cron_expr, s.interval_seconds, s.enabled AS schedule_enabled,
                   ts.status AS run_status, ts.last_run_id
            FROM tasks t
            LEFT JOIN schedules s ON s.task_id = t.id
            LEFT JOIN task_state ts ON ts.task_id = t.id
            WHERE t.id = ?
            ''',
            (task_id,),
        ).fetchone()
        return dict(row) if row else None

    def create(
        self,
        conn,
        name: str,
        keyword: str,
        filter_condition: int,
        area_ids: str,
        time_option: int,
        search_type: int,
        info_type: str,
        notice_segment_type: str,
        page_size: int,
        download_dir: str,
        enabled: bool,
    ) -> int:
        now = datetime.now().isoformat(timespec='seconds')
        cursor = conn.execute(
            '''
            INSERT INTO tasks(
                name, keyword, filter_condition, area_ids, time_option, search_type, info_type, notice_segment_type,
                page_size, download_dir, enabled, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                name,
                keyword,
                filter_condition,
                area_ids,
                time_option,
                search_type,
                info_type,
                notice_segment_type,
                page_size,
                download_dir,
                1 if enabled else 0,
                now,
                now,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)

    def toggle_enabled(self, conn, task_id: int) -> None:
        conn.execute('UPDATE tasks SET enabled = CASE enabled WHEN 1 THEN 0 ELSE 1 END WHERE id = ?', (task_id,))
        conn.commit()

    def delete(self, conn, task_id: int) -> None:
        conn.execute('DELETE FROM tasks WHERE id = ?', (task_id,))
        conn.commit()

    def upsert_schedule(self, conn, task_id: int, kind: str, cron_expr: str, interval_seconds: int, enabled: bool) -> None:
        existing = conn.execute('SELECT id FROM schedules WHERE task_id = ?', (task_id,)).fetchone()
        if existing:
            conn.execute(
                'UPDATE schedules SET kind = ?, cron_expr = ?, interval_seconds = ?, enabled = ? WHERE task_id = ?',
                (kind, cron_expr, interval_seconds, 1 if enabled else 0, task_id),
            )
        else:
            conn.execute(
                'INSERT INTO schedules(task_id, kind, cron_expr, interval_seconds, enabled) VALUES(?, ?, ?, ?, ?)',
                (task_id, kind, cron_expr, interval_seconds, 1 if enabled else 0),
            )
        conn.commit()
