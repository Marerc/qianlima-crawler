from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class AppConfig:
    db_path: Path
    default_log_dir: str
    default_download_dir: str
    default_daily_limit: int
    scheduler_max_workers: int
    http_timeout_seconds: int
    http_max_retries: int
    http_backoff_seconds: float
    scan_session_ttl_seconds: int
    scan_max_session_count: int
    files_access_token: str


def _env_int(name: str, default: int, *, minimum: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None:
        value = default
    else:
        try:
            value = int(raw)
        except ValueError:
            value = default
    if minimum is not None:
        value = max(value, minimum)
    return value


def _env_float(name: str, default: float, *, minimum: float | None = None) -> float:
    raw = os.getenv(name)
    if raw is None:
        value = default
    else:
        try:
            value = float(raw)
        except ValueError:
            value = default
    if minimum is not None:
        value = max(value, minimum)
    return value


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    root = Path(__file__).resolve().parent.parent
    default_db = root / "data" / "app.db"
    db_path = Path(os.getenv("APP_DB_PATH", str(default_db))).expanduser().resolve()

    return AppConfig(
        db_path=db_path,
        default_log_dir=os.getenv("APP_LOG_DIR", "logs"),
        default_download_dir=os.getenv("APP_DOWNLOAD_DIR", "downloads"),
        default_daily_limit=_env_int("APP_DAILY_LIMIT", 30, minimum=1),
        scheduler_max_workers=_env_int("APP_SCHEDULER_MAX_WORKERS", 4, minimum=1),
        http_timeout_seconds=_env_int("APP_HTTP_TIMEOUT", 30, minimum=5),
        http_max_retries=_env_int("APP_HTTP_RETRIES", 3, minimum=1),
        http_backoff_seconds=_env_float("APP_HTTP_BACKOFF", 0.6, minimum=0.0),
        scan_session_ttl_seconds=_env_int("APP_SCAN_SESSION_TTL_SECONDS", 15 * 60, minimum=60),
        scan_max_session_count=_env_int("APP_SCAN_MAX_SESSION_COUNT", 100, minimum=10),
        files_access_token=os.getenv("APP_FILES_ACCESS_TOKEN", "").strip(),
    )
