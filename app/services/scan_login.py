from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Dict, Optional

import requests

from app.config import get_config
from app.services.account import create_account_from_scan
from app.services.crawler import QianlimaSession

HEADERS = {
    "accept": "application/json, text/javascript, */*; q=0.01",
    "accept-language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6",
    "sec-ch-ua": '"Not(A:Brand";v="8", "Chromium";v="144", "Microsoft Edge";v="144"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "x-requested-with": "XMLHttpRequest",
    "Referer": "https://qiye.qianlima.com/yfbsite/a/login",
}

QR_HEADERS = {
    "accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
    "Referer": "https://qiye.qianlima.com/",
}

SESSIONS: Dict[str, Dict] = {}
SESSIONS_LOCK = threading.Lock()
CONFIG = get_config()
SESSION_TTL_SECONDS = CONFIG.scan_session_ttl_seconds
MAX_SESSION_COUNT = CONFIG.scan_max_session_count


def _close_scan_session(scan: Dict) -> None:
    session = scan.get("session")
    if session:
        try:
            session.close()
        except Exception:
            pass


def _cleanup_sessions(now_ts: float | None = None) -> None:
    now_ts = now_ts or time.time()
    with SESSIONS_LOCK:
        expired_ids = []
        for sid, scan in SESSIONS.items():
            created_at = float(scan.get("created_at") or 0.0)
            if now_ts - created_at > SESSION_TTL_SECONDS:
                expired_ids.append(sid)

        for sid in expired_ids:
            scan = SESSIONS.pop(sid, None)
            if scan:
                _close_scan_session(scan)

        if len(SESSIONS) <= MAX_SESSION_COUNT:
            return

        overflow = len(SESSIONS) - MAX_SESSION_COUNT
        oldest = sorted(
            SESSIONS.items(),
            key=lambda kv: float(kv[1].get("created_at") or 0.0),
        )[:overflow]
        for sid, scan in oldest:
            SESSIONS.pop(sid, None)
            _close_scan_session(scan)


def _get_session_id(session: requests.Session) -> None:
    url = "https://qiye.qianlima.com/yfbsite/a/login"
    session.get(url, headers=HEADERS, timeout=CONFIG.http_timeout_seconds)


def _get_ticket_and_scan_id(session: requests.Session) -> tuple[str, str]:
    url = "https://qiye.qianlima.com/yfbsite/yfbLogin/loginQrCode?sourceMark=&isFromSeo="
    response = session.get(url, headers=HEADERS, timeout=CONFIG.http_timeout_seconds)
    response.raise_for_status()
    result = response.json()
    if result.get("code") == "200":
        data = result.get("data", {})
        return data.get("ticket", ""), data.get("scanId", "")
    raise RuntimeError(result.get("msg", "Failed to get ticket"))


def _download_qr(session: requests.Session, ticket: str, save_dir: Path) -> Path:
    url = f"https://mp.weixin.qq.com/cgi-bin/showqrcode?ticket={ticket}"
    response = session.get(url, headers=QR_HEADERS, timeout=CONFIG.http_timeout_seconds)
    response.raise_for_status()
    save_dir.mkdir(parents=True, exist_ok=True)
    file_path = save_dir / f"{ticket}.png"
    file_path.write_bytes(response.content)
    return file_path


def _check_login_status(session: requests.Session, scan_id: str) -> tuple[bool, Optional[str], Optional[str]]:
    url = f"https://qiye.qianlima.com/yfbsite/yfbLogin/checkLoginStatus?scanId={scan_id}&sourceMark=&isFromSeo="
    response = session.get(url, headers=HEADERS, timeout=CONFIG.http_timeout_seconds)
    response.raise_for_status()
    result = response.json()
    if result.get("code") == "200":
        data = result.get("data", {})
        uid = data.get("uid")
        openid = data.get("openid")
        if uid and openid:
            return True, uid, openid
    return False, None, None


def _final_login(session: requests.Session, uid: str, openid: str) -> None:
    url = "https://qiye.qianlima.com/yfbsite/a/login"
    session.post(
        url,
        headers=HEADERS,
        data={"uid": uid, "openid": openid, "hashUrlQr": "", "sourcefromQr": ""},
        allow_redirects=True,
        timeout=CONFIG.http_timeout_seconds,
    )


def _extract_cookie(session: requests.Session) -> str:
    cookie_dict = requests.utils.dict_from_cookiejar(session.cookies)
    return "; ".join([f"{k}={v}" for k, v in cookie_dict.items()])


def start_scan() -> Dict:
    _cleanup_sessions()
    session = requests.Session()
    _get_session_id(session)
    ticket, scan_id = _get_ticket_and_scan_id(session)
    if not ticket or not scan_id:
        raise RuntimeError("Failed to get ticket or scan id")

    qr_path = _download_qr(session, ticket, Path("data") / "qr")

    session_id = uuid.uuid4().hex
    with SESSIONS_LOCK:
        SESSIONS[session_id] = {
            "session": session,
            "scan_id": scan_id,
            "ticket": ticket,
            "qr_path": str(qr_path),
            "status": "pending",
            "created_at": time.time(),
            "uid": None,
            "openid": None,
            "account_id": None,
            "error": None,
        }
    return {"session_id": session_id, "qr_path": str(qr_path)}


def get_scan(session_id: str) -> Optional[Dict]:
    _cleanup_sessions()
    with SESSIONS_LOCK:
        return SESSIONS.get(session_id)


def check_scan(session_id: str, conn) -> Dict:
    _cleanup_sessions()
    with SESSIONS_LOCK:
        scan = SESSIONS.get(session_id)
    if not scan:
        raise RuntimeError("scan session not found")

    if scan["status"] == "success":
        return scan

    try:
        ok, uid, openid = _check_login_status(scan["session"], scan["scan_id"])
        if not ok:
            return scan

        _final_login(scan["session"], uid, openid)
        cookie = _extract_cookie(scan["session"])

        name = _resolve_account_name(uid, cookie)
        account_id = create_account_from_scan(conn, uid=uid, openid=openid, cookie=cookie, name=name)

        with SESSIONS_LOCK:
            scan["status"] = "success"
            scan["uid"] = uid
            scan["openid"] = openid
            scan["account_id"] = account_id
            scan["name"] = name
        try:
            Path(scan["qr_path"]).unlink(missing_ok=True)
        except Exception:
            pass
        _close_scan_session(scan)
        return scan
    except Exception as exc:
        with SESSIONS_LOCK:
            scan["status"] = "error"
            scan["error"] = str(exc)
        return scan


def public_scan_payload(scan: Dict) -> Dict:
    if not scan:
        return {}
    return {
        "scan_id": scan.get("scan_id"),
        "ticket": scan.get("ticket"),
        "qr_path": scan.get("qr_path"),
        "status": scan.get("status"),
        "uid": scan.get("uid"),
        "openid": scan.get("openid"),
        "account_id": scan.get("account_id"),
        "name": scan.get("name"),
        "error": scan.get("error"),
    }


def _resolve_account_name(uid: str, cookie: str) -> str:
    try:
        with QianlimaSession(cookie, logger=_dummy_logger()) as session:
            phone = session.get_user_phone() or ""
            email = session.get_user_email() or ""
        if phone:
            return phone
        if email:
            return email
    except Exception:
        pass
    if uid:
        return uid[:6]
    return "user"


def _dummy_logger():
    import logging

    logger = logging.getLogger("scan-login")
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    return logger


def refresh_cookie_with_uid_openid(uid: str, openid: str) -> str:
    session = requests.Session()
    session.headers.update(HEADERS)
    _get_session_id(session)
    _final_login(session, uid, openid)
    return _extract_cookie(session)
