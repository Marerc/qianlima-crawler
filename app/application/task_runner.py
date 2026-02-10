from __future__ import annotations

import os
from pathlib import Path

from app.config import get_config
from app.db import get_db, get_setting
from app.errors import AppError, AuthError, DataError, NetworkError, StopRequestedError, StorageError
from app.logging_utils import get_logger
from app.security import sanitize_text
from app.services.account import pick_account_for_run, update_account_usage
from app.services.crawler import QianlimaCrawler, QianlimaSession
from app.services.tasks import finish_run, get_task

config = get_config()


def execute_task_run(task_id: int, run_id: int) -> None:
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

    resolved_root, task_output_dir = resolve_download_paths(download_root, task.get("download_dir") or "", task["name"])
    logger = get_logger(log_dir, f"task-{task_id}")

    try:
        with QianlimaSession(account["cookie"], logger=logger) as session:
            crawler = QianlimaCrawler(str(task_output_dir), download_root=str(resolved_root), logger=logger)
            keywords = parse_keywords(task["keyword"])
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
            finish_run(conn, run_id, "failed", sanitize_text(f"[auth_error] {exc}"), 0, 0)
    except NetworkError as exc:
        with get_db() as conn:
            finish_run(conn, run_id, "failed", sanitize_text(f"[network_error] {exc}"), 0, 0)
    except (DataError, StorageError, StopRequestedError, AppError) as exc:
        with get_db() as conn:
            finish_run(conn, run_id, "failed", sanitize_text(f"[{exc.code}] {exc}"), 0, 0)
    except Exception as exc:
        with get_db() as conn:
            finish_run(conn, run_id, "failed", sanitize_text(str(exc)), 0, 0)


def parse_keywords(raw: str) -> list[str]:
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


def safe_name(value: str) -> str:
    value = value or "task"
    return "".join(c for c in value if c.isalnum() or c in (" ", "-", "_")).strip() or "task"


def resolve_download_paths(download_root: str, task_download_dir: str, task_name: str) -> tuple[Path, Path]:
    root = Path(download_root or config.default_download_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)

    default_rel = safe_name(task_name)
    raw_rel = (task_download_dir or "").strip()
    if raw_rel:
        rel = Path(raw_rel)
        if rel.is_absolute():
            rel = Path(safe_name(rel.name))
        rel_text = str(rel).replace("\\", "/").strip("/")
        rel_path = Path(rel_text) if rel_text else Path(default_rel)
    else:
        rel_path = Path(default_rel)

    output = (root / rel_path).resolve()
    if os.path.commonpath([str(root), str(output)]) != str(root):
        output = (root / default_rel).resolve()
    return root, output
