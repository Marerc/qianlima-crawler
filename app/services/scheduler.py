from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import get_config
from app.db import get_db, get_setting
from app.errors import AppError, AuthError, DataError, NetworkError, StopRequestedError, StorageError
from app.logging_utils import get_logger
from app.services.account import pick_account_for_run, update_account_usage
from app.services.crawler import QianlimaCrawler, QianlimaSession
from app.services.tasks import add_run, finish_run, get_task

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
    with get_db() as conn:
        task = get_task(conn, task_id)
        if not task or not task["enabled"]:
            finish_run(conn, run_id, "stopped", "Task disabled", 0, 0)
            return

    with get_db() as conn:
        daily_limit = int(get_setting(conn, "daily_limit", str(config.default_daily_limit)))
        account, remaining = pick_account_for_run(conn, daily_limit=daily_limit, strategy="least_used")
        if not account:
            finish_run(conn, run_id, "stopped", "No enabled account with remaining quota", 0, 0)
            return
        if remaining <= 0:
            finish_run(conn, run_id, "stopped", "Account daily quota used", 0, 0)
            return

        log_dir = get_setting(conn, "log_dir", config.default_log_dir)
        download_root = get_setting(conn, "download_dir", config.default_download_dir)

    resolved_root, task_output_dir = _resolve_download_paths(
        download_root, task.get("download_dir") or "", task["name"]
    )
    logger = get_logger(log_dir, f"task-{task_id}")

    try:
        with QianlimaSession(account["cookie"], logger=logger) as session:
            crawler = QianlimaCrawler(str(task_output_dir), download_root=str(resolved_root), logger=logger)
            keywords = _parse_keywords(task["keyword"])
            result = crawler.crawl(
                session=session,
                task_id=task_id,
                run_id=run_id,
                keywords=keywords,
                area_ids=task.get("area_ids") or "",
                time_option=task["time_option"],
                search_type=task.get("search_type") or 1,
                filter_condition=task.get("filter_condition") or 1,
                info_type=task.get("info_type") or "",
                notice_segment_type=task.get("notice_segment_type") or "",
                page_size=task["page_size"],
                max_downloads=remaining,
            )
        with get_db() as conn:
            update_account_usage(conn, account["id"], result["downloaded_count"])
            finish_run(
                conn, run_id, result["status"], result["message"], result["new_count"], result["downloaded_count"]
            )
    except AuthError as exc:
        with get_db() as conn:
            finish_run(conn, run_id, "failed", f"[auth_error] {exc}", 0, 0)
    except NetworkError as exc:
        with get_db() as conn:
            finish_run(conn, run_id, "failed", f"[network_error] {exc}", 0, 0)
    except (DataError, StorageError, StopRequestedError, AppError) as exc:
        with get_db() as conn:
            finish_run(conn, run_id, "failed", f"[{exc.code}] {exc}", 0, 0)
    except Exception as exc:
        with get_db() as conn:
            finish_run(conn, run_id, "failed", str(exc), 0, 0)


def _parse_keywords(raw: str) -> list[str]:
    if not raw:
        return []
    normalized = raw.replace("；", ";").replace("，", ",")
    for sep in [";"]:
        normalized = normalized.replace(sep, ",")
    parts = []
    for chunk in normalized.split(","):
        kw = chunk.strip()
        if kw:
            parts.append(kw)
    return parts


def _safe_name(value: str) -> str:
    value = value or "task"
    return "".join(c for c in value if c.isalnum() or c in (" ", "-", "_")).strip() or "task"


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


def _resolve_download_paths(download_root: str, task_download_dir: str, task_name: str) -> tuple[Path, Path]:
    root = Path(download_root or config.default_download_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)

    default_rel = _safe_name(task_name)
    raw_rel = (task_download_dir or "").strip()
    if raw_rel:
        rel = Path(raw_rel)
        if rel.is_absolute():
            rel = Path(_safe_name(rel.name))
        rel_text = str(rel).replace("\\", "/").strip("/")
        rel_path = Path(rel_text) if rel_text else Path(default_rel)
    else:
        rel_path = Path(default_rel)

    output = (root / rel_path).resolve()
    if os.path.commonpath([str(root), str(output)]) != str(root):
        output = (root / default_rel).resolve()
    return root, output
