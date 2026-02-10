from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.application.task_runner import execute_task_run, parse_keywords
from app.config import get_config
from app.db import get_db
from app.repositories.run_repo import RunRepository
from app.services.tasks import add_run, get_task

config = get_config()
scheduler = BackgroundScheduler()
executor = ThreadPoolExecutor(max_workers=config.scheduler_max_workers)
run_repo = RunRepository()
ACTIVE_RUNS: set[int] = set()
ACTIVE_RUNS_LOCK = Lock()


def scheduler_start() -> None:
    if not scheduler.running:
        scheduler.start()
    recover_orphan_runs()


def scheduler_is_running() -> bool:
    return bool(scheduler.running)


def is_run_active(run_id: int) -> bool:
    with ACTIVE_RUNS_LOCK:
        return run_id in ACTIVE_RUNS


def scheduler_refresh() -> None:
    with get_db() as conn:
        schedules = conn.execute("""
            SELECT s.*, t.enabled as task_enabled
            FROM schedules s
            JOIN tasks t ON t.id = s.task_id
            WHERE s.enabled = 1
            """).fetchall()

    desired_jobs: dict[str, object] = {}
    for schedule in schedules:
        if not schedule["task_enabled"]:
            continue
        task_id = schedule["task_id"]
        job_id = f"task-{task_id}"
        trigger = _build_trigger(schedule)
        if trigger is None:
            continue
        desired_jobs[job_id] = (task_id, trigger)

    existing_ids = {job.id for job in scheduler.get_jobs()}
    desired_ids = set(desired_jobs.keys())

    for job_id in existing_ids - desired_ids:
        scheduler.remove_job(job_id)

    for job_id, payload in desired_jobs.items():
        task_id, trigger = payload
        scheduler.add_job(
            lambda tid=task_id: start_task(tid, manual=False),
            trigger=trigger,
            id=job_id,
            replace_existing=True,
        )


def start_task(task_id: int, manual: bool = False) -> None:
    with get_db() as conn:
        task = get_task(conn, task_id)
        if not task or not task["enabled"]:
            return
        status_row = conn.execute("SELECT status FROM task_state WHERE task_id = ?", (task_id,)).fetchone()
        if status_row and status_row["status"] in ("running", "stopping"):
            return
        run_id = add_run(conn, task_id)

    executor.submit(run_task_execute, task_id, run_id)


def run_task_execute(task_id: int, run_id: int) -> None:
    with ACTIVE_RUNS_LOCK:
        ACTIVE_RUNS.add(run_id)
    try:
        execute_task_run(task_id, run_id)
    finally:
        with ACTIVE_RUNS_LOCK:
            ACTIVE_RUNS.discard(run_id)


def recover_orphan_runs() -> None:
    with get_db() as conn:
        rows = run_repo.list_unfinished_active_runs(conn)
        for row in rows:
            run_repo.force_finish_if_unfinished(
                conn,
                run_id=int(row["id"]),
                status="failed",
                message="recovered after unexpected shutdown",
            )


def _parse_keywords(raw: str) -> list[str]:
    return parse_keywords(raw)


def _build_trigger(schedule) -> IntervalTrigger | CronTrigger | None:
    if schedule["kind"] == "interval":
        seconds = int(schedule["interval_seconds"] or 0)
        if seconds <= 0:
            return None
        return IntervalTrigger(seconds=seconds)

    cron_expr = schedule["cron_expr"] or ""
    parts = cron_expr.split()
    if len(parts) != 5:
        return None
    return CronTrigger(minute=parts[0], hour=parts[1], day=parts[2], month=parts[3], day_of_week=parts[4])
