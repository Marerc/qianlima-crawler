from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from app.repositories.run_repo import RunRepository
from app.repositories.task_repo import TaskRepository
from app.services.metrics import record_run

task_repo = TaskRepository()
run_repo = RunRepository()


def list_tasks(conn) -> List[dict]:
    return task_repo.list_with_schedule_and_state(conn)


def get_task(conn, task_id: int) -> Optional[dict]:
    return task_repo.get_with_schedule_and_state(conn, task_id)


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
    task_repo.create(
        conn,
        name=name,
        keyword=keyword,
        filter_condition=filter_condition,
        area_ids=area_ids,
        time_option=time_option,
        search_type=search_type,
        info_type=info_type,
        notice_segment_type=notice_segment_type,
        page_size=page_size,
        download_dir=download_dir,
        enabled=enabled,
    )


def toggle_task(conn, task_id: int) -> None:
    task_repo.toggle_enabled(conn, task_id)


def delete_task(conn, task_id: int) -> None:
    task_repo.delete(conn, task_id)


def upsert_schedule(
    conn,
    task_id: int,
    kind: str,
    cron_expr: str,
    interval_seconds: int,
    enabled: bool,
) -> None:
    task_repo.upsert_schedule(conn, task_id, kind, cron_expr, interval_seconds, enabled)


def list_runs(conn, task_id: int, limit: int = 20) -> List[dict]:
    return run_repo.list_by_task(conn, task_id, limit)


def add_run(conn, task_id: int) -> int:
    return run_repo.add_running(conn, task_id)


def finish_run(conn, run_id: int, status: str, message: str, new_count: int, downloaded_count: int) -> None:
    run_repo.finish(conn, run_id, status, message, new_count, downloaded_count)
    record_run(status, new_count, downloaded_count)


def manual_run_task(task_id: int) -> None:
    from app.services.scheduler import start_task

    start_task(task_id, manual=True)


def request_stop(conn, task_id: int) -> None:
    from app.services.scheduler import is_run_active

    run_id = run_repo.find_active_run_id(conn, task_id)
    if run_id is None:
        return
    run_repo.request_stop(conn, run_id)
    now = datetime.now().isoformat(timespec="seconds")
    run_repo.upsert_task_state(conn, task_id, "stopping", run_id, now)
    # If process already restarted and this run is no longer executing, stop immediately.
    if not is_run_active(run_id):
        run_repo.force_finish_if_unfinished(conn, run_id, status="stopped", message="stop requested (no active worker)")
    conn.commit()


def get_task_status(conn, task_id: int) -> dict:
    row = run_repo.get_task_state(conn, task_id)
    if not row:
        return {"status": "idle", "last_run_id": None}
    return {"status": row.get("status"), "last_run_id": row.get("last_run_id")}
