from __future__ import annotations

from datetime import datetime
from typing import List, Optional


def list_tasks(conn) -> List[dict]:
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


def get_task(conn, task_id: int) -> Optional[dict]:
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


def create_task(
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
) -> None:
    now = datetime.now().isoformat(timespec='seconds')
    conn.execute(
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


def toggle_task(conn, task_id: int) -> None:
    conn.execute('UPDATE tasks SET enabled = CASE enabled WHEN 1 THEN 0 ELSE 1 END WHERE id = ?', (task_id,))
    conn.commit()


def delete_task(conn, task_id: int) -> None:
    conn.execute('DELETE FROM tasks WHERE id = ?', (task_id,))
    conn.commit()


def upsert_schedule(
    conn,
    task_id: int,
    kind: str,
    cron_expr: str,
    interval_seconds: int,
    enabled: bool,
) -> None:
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


def list_runs(conn, task_id: int, limit: int = 20) -> List[dict]:
    rows = conn.execute(
        'SELECT * FROM runs WHERE task_id = ? ORDER BY id DESC LIMIT ?', (task_id, limit)
    ).fetchall()
    return [dict(row) for row in rows]


def add_run(conn, task_id: int) -> int:
    now = datetime.now().isoformat(timespec='seconds')
    cursor = conn.execute(
        'INSERT INTO runs(task_id, started_at, status, stop_requested) VALUES(?, ?, ?, ?)',
        (task_id, now, 'running', 0),
    )
    conn.execute(
        '''
        INSERT INTO task_state(task_id, status, last_run_id, updated_at)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(task_id) DO UPDATE SET status = excluded.status, last_run_id = excluded.last_run_id,
        updated_at = excluded.updated_at
        ''',
        (task_id, 'running', cursor.lastrowid, now),
    )
    conn.commit()
    return int(cursor.lastrowid)


def finish_run(conn, run_id: int, status: str, message: str, new_count: int, downloaded_count: int) -> None:
    finished = datetime.now().isoformat(timespec='seconds')
    conn.execute(
        'UPDATE runs SET finished_at = ?, status = ?, message = ?, new_count = ?, downloaded_count = ? WHERE id = ?',
        (finished, status, message, new_count, downloaded_count, run_id),
    )
    task_id_row = conn.execute('SELECT task_id FROM runs WHERE id = ?', (run_id,)).fetchone()
    if task_id_row:
        conn.execute(
            '''
            INSERT INTO task_state(task_id, status, last_run_id, updated_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET status = excluded.status, last_run_id = excluded.last_run_id,
            updated_at = excluded.updated_at
            ''',
            (task_id_row['task_id'], status, run_id, finished),
        )
    conn.commit()


def manual_run_task(task_id: int) -> None:
    from app.services.scheduler import start_task

    start_task(task_id, manual=True)


def request_stop(conn, task_id: int) -> None:
    row = conn.execute(
        'SELECT id FROM runs WHERE task_id = ? AND status = ? ORDER BY id DESC LIMIT 1',
        (task_id, 'running'),
    ).fetchone()
    if not row:
        return
    conn.execute('UPDATE runs SET stop_requested = 1 WHERE id = ?', (row['id'],))
    now = datetime.now().isoformat(timespec='seconds')
    conn.execute(
        '''
        INSERT INTO task_state(task_id, status, last_run_id, updated_at)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(task_id) DO UPDATE SET status = excluded.status, last_run_id = excluded.last_run_id,
        updated_at = excluded.updated_at
        ''',
        (task_id, 'stopping', row['id'], now),
    )
    conn.commit()


def get_task_status(conn, task_id: int) -> dict:
    row = conn.execute('SELECT status, last_run_id FROM task_state WHERE task_id = ?', (task_id,)).fetchone()
    if not row:
        return {'status': 'idle', 'last_run_id': None}
    return {'status': row['status'], 'last_run_id': row['last_run_id']}
