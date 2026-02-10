from __future__ import annotations

from typing import Dict, List

from app.db import get_db
from app.repositories.download_repo import DownloadRepository

download_repo = DownloadRepository()


def list_downloaded_items() -> List[Dict]:
    with get_db() as conn:
        items = download_repo.list_downloaded_items(conn)
        attachments = download_repo.list_downloaded_attachments(conn)

    item_map = {(row["task_id"], row["content_id"]): row for row in items}
    for item in item_map.values():
        item["attachments"] = []

    for att in attachments:
        key = (att["task_id"], att["content_id"])
        if key in item_map:
            item_map[key]["attachments"].append(att)

    return list(item_map.values())


def list_downloaded_items_by_task(task_id: int) -> List[Dict]:
    with get_db() as conn:
        items = download_repo.list_downloaded_items_by_task(conn, task_id)
        attachments = download_repo.list_downloaded_attachments(conn, task_id)

    item_map = {(row["task_id"], row["content_id"]): row for row in items}
    for item in item_map.values():
        item["attachments"] = []

    for att in attachments:
        key = (att["task_id"], att["content_id"])
        if key in item_map:
            item_map[key]["attachments"].append(att)

    return list(item_map.values())


def load_task_search_results(
    task_id: int,
    page: int,
    page_size: int,
) -> dict:
    offset = max(page - 1, 0) * page_size
    with get_db() as conn:
        total = download_repo.count_search_results(conn, task_id)
        rows = download_repo.list_search_results_page(conn, task_id, page_size, offset)
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": rows,
    }


def export_task_search_results(task_id: int) -> list[dict]:
    with get_db() as conn:
        return download_repo.list_search_results_all(conn, task_id)
