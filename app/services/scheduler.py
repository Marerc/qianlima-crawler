from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.application.task_runner import execute_task_run, parse_keywords
from app.config import get_config
from app.db import get_db
from app.services.tasks import add_run, get_task

config = get_config()
scheduler = BackgroundScheduler()
executor = ThreadPoolExecutor(max_workers=config.scheduler_max_workers)


def scheduler_start() -> None:
    if not scheduler.running:
        scheduler.start()


def scheduler_is_running() -> bool:
    return bool(scheduler.running)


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
    execute_task_run(task_id, run_id)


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
