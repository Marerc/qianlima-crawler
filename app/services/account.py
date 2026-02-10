from __future__ import annotations

from datetime import datetime, timedelta
from typing import List

from app.repositories.account_repo import AccountRepository

account_repo = AccountRepository()


def _extract_token(cookie: str) -> str:
    """不需要做提取，直接返回整个 Cookie"""
    return cookie


def list_accounts(conn) -> List[dict]:
    rows = account_repo.list_all(conn)
    accounts = []
    for row in rows:
        item = dict(row)
        item["masked_uid"] = _mask_mid(item.get("uid"))
        item["masked_openid"] = _mask_mid(item.get("openid"))
        item["token_expiry"] = _expiry_time(item.get("last_checked"))
        accounts.append(item)
    return accounts


def get_account(conn, account_id: int) -> dict | None:
    row = account_repo.get_by_id(conn, account_id)
    if not row:
        return None
    item = dict(row)
    item["token_expiry"] = _expiry_time(item.get("last_checked"))
    return item


def create_account(conn, name: str, cookie: str, enabled: bool = True) -> None:
    account_repo.create(conn, name=name, cookie=cookie, token=_extract_token(cookie), enabled=enabled)


def create_account_from_scan(conn, uid: str, openid: str, cookie: str, name: str) -> int:
    account_id = account_repo.find_id_by_uid_openid(conn, uid, openid)
    if account_id is not None:
        account_repo.update_scan_account(conn, account_id, name=name, cookie=cookie, token=_extract_token(cookie))
        return account_id

    return account_repo.create_from_scan(
        conn, uid=uid, openid=openid, name=name, cookie=cookie, token=_extract_token(cookie)
    )


def update_account_name(conn, account_id: int, name: str) -> None:
    account_repo.update_name(conn, account_id, name)


def update_account_cookie(conn, account_id: int, cookie: str) -> None:
    account_repo.update_cookie(conn, account_id, cookie, _extract_token(cookie))


def update_account_cookie_by_uid_openid(conn, account_id: int) -> None:
    from app.services.scan_login import refresh_cookie_with_uid_openid

    row = account_repo.get_by_id(conn, account_id)
    if not row:
        return
    uid = row.get("uid")
    openid = row.get("openid")
    if not uid or not openid:
        raise RuntimeError("uid/openid missing for account")
    cookie = refresh_cookie_with_uid_openid(uid, openid)
    update_account_cookie(conn, account_id, cookie)


def toggle_account(conn, account_id: int) -> None:
    account_repo.toggle_enabled(conn, account_id)


def delete_account(conn, account_id: int) -> None:
    account_repo.delete(conn, account_id)


def refresh_account(conn, account_id: int) -> None:
    update_account_cookie_by_uid_openid(conn, account_id)


def pick_enabled_account(conn) -> dict | None:
    return account_repo.pick_first_enabled(conn)


def pick_account_for_run(conn, daily_limit: int, strategy: str = "least_used") -> tuple[dict | None, int]:
    enabled_accounts = account_repo.list_enabled(conn)
    candidates: list[tuple[dict, int, int]] = []
    for account in enabled_accounts:
        remaining = account_daily_remaining(conn, int(account["id"]), daily_limit)
        if remaining <= 0:
            continue
        used = daily_limit - remaining
        candidates.append((account, remaining, used))
    if not candidates:
        return None, 0

    if strategy == "round_robin":
        picked, remaining, _ = candidates[0]
        return picked, remaining

    # default: least_used -> remaining desc, used asc, id asc
    candidates.sort(key=lambda item: (-item[1], item[2], int(item[0]["id"])))
    picked, remaining, _ = candidates[0]
    return picked, remaining


def update_account_usage(conn, account_id: int, used: int) -> None:
    usage = account_repo.get_daily_usage(conn, account_id)
    if usage is None:
        return
    daily_used, daily_date = usage
    today = datetime.now().strftime("%Y-%m-%d")
    if daily_date != today:
        daily_used = 0
    daily_used += used
    account_repo.update_daily_usage(conn, account_id, daily_used, today)


def account_daily_remaining(conn, account_id: int, daily_limit: int) -> int:
    usage = account_repo.get_daily_usage(conn, account_id)
    if usage is None:
        return 0
    daily_used, daily_date = usage
    today = datetime.now().strftime("%Y-%m-%d")
    if daily_date != today:
        daily_used = 0
    return max(daily_limit - daily_used, 0)


def _dummy_logger():
    import logging

    logger = logging.getLogger("account-refresh")
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    return logger


def _mask_mid(value: str | None) -> str:
    if not value:
        return ""
    value = str(value)
    if len(value) <= 7:
        return value
    return f"{value[:3]}****{value[-4:]}"


def _expiry_time(ts: str | None) -> str:
    if not ts:
        return "--"
    try:
        dt = datetime.fromisoformat(ts)
        base = datetime(dt.year, dt.month, dt.day)
        expiry = base + timedelta(days=7)
        return expiry.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "--"
