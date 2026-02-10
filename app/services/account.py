from __future__ import annotations

from datetime import datetime, timedelta
from typing import List


def _extract_token(cookie: str) -> str:
    '''不需要做提取，直接返回整个 Cookie'''
    return cookie


def list_accounts(conn) -> List[dict]:
    rows = conn.execute('SELECT * FROM accounts ORDER BY id DESC').fetchall()
    accounts = []
    now = datetime.now()
    for row in rows:
        item = dict(row)
        item['masked_uid'] = _mask_mid(item.get('uid'))
        item['masked_openid'] = _mask_mid(item.get('openid'))
        item['token_expiry'] = _expiry_time(item.get('last_checked'))
        accounts.append(item)
    return accounts


def get_account(conn, account_id: int) -> dict | None:
    row = conn.execute('SELECT * FROM accounts WHERE id = ?', (account_id,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item['token_expiry'] = _expiry_time(item.get('last_checked'))
    return item


def create_account(conn, name: str, cookie: str, enabled: bool = True) -> None:
    now = datetime.now().isoformat(timespec='seconds')
    conn.execute(
        'INSERT INTO accounts(name, cookie, token, enabled, last_checked) VALUES(?, ?, ?, ?, ?)',
        (name, cookie, _extract_token(cookie), 1 if enabled else 0, now),
    )
    conn.commit()


def create_account_from_scan(conn, uid: str, openid: str, cookie: str, name: str) -> int:
    now = datetime.now().isoformat(timespec='seconds')
    row = conn.execute(
        'SELECT id FROM accounts WHERE uid = ? AND openid = ? ORDER BY id DESC LIMIT 1',
        (uid, openid),
    ).fetchone()
    if row:
        account_id = int(row['id'])
        conn.execute(
            '''
            UPDATE accounts
            SET name = ?, cookie = ?, token = ?, enabled = 1, last_checked = ?, last_error = NULL
            WHERE id = ?
            ''',
            (name, cookie, _extract_token(cookie), now, account_id),
        )
        conn.commit()
        return account_id

    cursor = conn.execute(
        'INSERT INTO accounts(name, cookie, uid, openid, token, enabled, last_checked) VALUES(?, ?, ?, ?, ?, ?, ?)',
        (name, cookie, uid, openid, _extract_token(cookie), 1, now),
    )
    conn.commit()
    return int(cursor.lastrowid)


def update_account_name(conn, account_id: int, name: str) -> None:
    conn.execute('UPDATE accounts SET name = ? WHERE id = ?', (name, account_id))
    conn.commit()


def update_account_cookie(conn, account_id: int, cookie: str) -> None:
    now = datetime.now().isoformat(timespec='seconds')
    conn.execute(
        'UPDATE accounts SET cookie = ?, token = ?, last_checked = ?, last_error = NULL WHERE id = ?',
        (cookie, _extract_token(cookie), now, account_id),
    )
    conn.commit()


def update_account_cookie_by_uid_openid(conn, account_id: int) -> None:
    from app.services.scan_login import refresh_cookie_with_uid_openid

    row = conn.execute('SELECT uid, openid FROM accounts WHERE id = ?', (account_id,)).fetchone()
    if not row:
        return
    uid = row['uid']
    openid = row['openid']
    if not uid or not openid:
        raise RuntimeError('uid/openid missing for account')
    cookie = refresh_cookie_with_uid_openid(uid, openid)
    update_account_cookie(conn, account_id, cookie)


def toggle_account(conn, account_id: int) -> None:
    conn.execute('UPDATE accounts SET enabled = CASE enabled WHEN 1 THEN 0 ELSE 1 END WHERE id = ?', (account_id,))
    conn.commit()


def delete_account(conn, account_id: int) -> None:
    conn.execute('DELETE FROM accounts WHERE id = ?', (account_id,))
    conn.commit()


def refresh_account(conn, account_id: int) -> None:
    update_account_cookie_by_uid_openid(conn, account_id)


def pick_enabled_account(conn) -> dict | None:
    row = conn.execute('SELECT * FROM accounts WHERE enabled = 1 ORDER BY id ASC').fetchone()
    return dict(row) if row else None


def update_account_usage(conn, account_id: int, used: int) -> None:
    row = conn.execute('SELECT daily_used, daily_date FROM accounts WHERE id = ?', (account_id,)).fetchone()
    if not row:
        return
    today = datetime.now().strftime('%Y-%m-%d')
    daily_used = row['daily_used'] or 0
    daily_date = row['daily_date']
    if daily_date != today:
        daily_used = 0
    daily_used += used
    conn.execute('UPDATE accounts SET daily_used = ?, daily_date = ? WHERE id = ?', (daily_used, today, account_id))
    conn.commit()


def account_daily_remaining(conn, account_id: int, daily_limit: int) -> int:
    row = conn.execute('SELECT daily_used, daily_date FROM accounts WHERE id = ?', (account_id,)).fetchone()
    if not row:
        return 0
    today = datetime.now().strftime('%Y-%m-%d')
    daily_used = row['daily_used'] or 0
    daily_date = row['daily_date']
    if daily_date != today:
        daily_used = 0
    return max(daily_limit - daily_used, 0)


def _dummy_logger():
    import logging

    logger = logging.getLogger('account-refresh')
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    return logger


def _mask_mid(value: str | None) -> str:
    if not value:
        return ''
    value = str(value)
    if len(value) <= 7:
        return value
    return f"{value[:3]}****{value[-4:]}"


def _expiry_time(ts: str | None) -> str:
    if not ts:
        return '--'
    try:
        dt = datetime.fromisoformat(ts)
        base = datetime(dt.year, dt.month, dt.day)
        expiry = base + timedelta(days=7)
        return expiry.strftime('%Y-%m-%d %H:%M')
    except Exception:
        return '--'
