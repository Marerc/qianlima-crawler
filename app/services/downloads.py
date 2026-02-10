from __future__ import annotations

from typing import List, Dict

from app.db import get_db


def list_downloaded_items() -> List[Dict]:
    with get_db() as conn:
        items = conn.execute(
            '''
            SELECT * FROM downloaded_items
            ORDER BY updated_at DESC
            '''
        ).fetchall()
        attachments = conn.execute(
            '''
            SELECT * FROM downloaded_attachments
            ORDER BY id ASC
            '''
        ).fetchall()

    item_map = {(row['task_id'], row['content_id']): dict(row) for row in items}
    for item in item_map.values():
        item['attachments'] = []

    for att in attachments:
        key = (att['task_id'], att['content_id'])
        if key in item_map:
            item_map[key]['attachments'].append(dict(att))

    return list(item_map.values())


def list_downloaded_items_by_task(task_id: int) -> List[Dict]:
    with get_db() as conn:
        items = conn.execute(
            '''
            SELECT * FROM downloaded_items
            WHERE task_id = ?
            ORDER BY updated_at DESC
            ''',
            (task_id,),
        ).fetchall()
        attachments = conn.execute(
            '''
            SELECT * FROM downloaded_attachments
            WHERE task_id = ?
            ORDER BY id ASC
            ''',
            (task_id,),
        ).fetchall()

    item_map = {(row['task_id'], row['content_id']): dict(row) for row in items}
    for item in item_map.values():
        item['attachments'] = []

    for att in attachments:
        key = (att['task_id'], att['content_id'])
        if key in item_map:
            item_map[key]['attachments'].append(dict(att))

    return list(item_map.values())


def load_task_search_results(
    task_id: int,
    page: int,
    page_size: int,
) -> dict:
    offset = max(page - 1, 0) * page_size
    with get_db() as conn:
        total = conn.execute(
            'SELECT COUNT(1) AS cnt FROM search_results WHERE task_id = ?',
            (task_id,),
        ).fetchone()['cnt']
        rows = conn.execute(
            '''
            SELECT keyword, content_id, title, area_name, update_time, amount_unit, downloaded
            FROM search_results
            WHERE task_id = ?
            ORDER BY update_time DESC, id DESC
            LIMIT ? OFFSET ?
            ''',
            (task_id, page_size, offset),
        ).fetchall()
    return {
        'total': total,
        'page': page,
        'page_size': page_size,
        'items': [dict(row) for row in rows],
    }
