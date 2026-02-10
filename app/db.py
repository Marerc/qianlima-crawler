from __future__ import annotations

import sqlite3

from app.config import get_config

DB_PATH = get_config().db_path


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                cookie TEXT NOT NULL,
                uid TEXT,
                openid TEXT,
                token TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_checked TEXT,
                last_error TEXT,
                daily_used INTEGER NOT NULL DEFAULT 0,
                daily_date TEXT
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                keyword TEXT NOT NULL,
                filter_condition INTEGER DEFAULT 1,
                area_ids TEXT,
                time_option INTEGER DEFAULT 4,
                search_type INTEGER DEFAULT 1,
                info_type TEXT,
                notice_segment_type TEXT,
                page_size INTEGER DEFAULT 30,
                download_dir TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT,
                updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                cron_expr TEXT,
                interval_seconds INTEGER,
                enabled INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                status TEXT,
                message TEXT,
                new_count INTEGER DEFAULT 0,
                downloaded_count INTEGER DEFAULT 0,
                stop_requested INTEGER DEFAULT 0,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS task_state (
                task_id INTEGER PRIMARY KEY,
                status TEXT,
                last_run_id INTEGER,
                updated_at TEXT,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS detail_state (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                content_id TEXT NOT NULL,
                area_id TEXT,
                folder_name TEXT,
                detail_done INTEGER DEFAULT 0,
                md_done INTEGER DEFAULT 0,
                updated_at TEXT,
                UNIQUE(task_id, content_id)
            );

            CREATE TABLE IF NOT EXISTS attachment_state (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                content_id TEXT NOT NULL,
                title TEXT,
                url TEXT,
                file_path TEXT,
                downloaded INTEGER DEFAULT 0,
                updated_at TEXT,
                UNIQUE(task_id, content_id, url)
            );

            CREATE TABLE IF NOT EXISTS downloaded_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                content_id TEXT NOT NULL,
                item_no TEXT,
                title TEXT,
                area_name TEXT,
                amount_unit TEXT,
                folder_name TEXT,
                updated_at TEXT,
                UNIQUE(task_id, content_id)
            );

            CREATE TABLE IF NOT EXISTS downloaded_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                content_id TEXT NOT NULL,
                name TEXT,
                file_path TEXT,
                file_type TEXT,
                updated_at TEXT,
                UNIQUE(task_id, content_id, file_path)
            );

            CREATE TABLE IF NOT EXISTS search_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                keyword TEXT,
                content_id TEXT NOT NULL,
                area_id TEXT,
                title TEXT,
                area_name TEXT,
                update_time TEXT,
                amount_unit TEXT,
                downloaded INTEGER DEFAULT 0,
                updated_at TEXT,
                UNIQUE(task_id, content_id)
            );

            CREATE TABLE IF NOT EXISTS download_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                keyword TEXT,
                content_id TEXT NOT NULL,
                area_id TEXT,
                done INTEGER DEFAULT 0,
                updated_at TEXT,
                UNIQUE(task_id, content_id)
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """)
        _ensure_columns(conn)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info('runs')").fetchall()}
    if "stop_requested" not in columns:
        conn.execute("ALTER TABLE runs ADD COLUMN stop_requested INTEGER DEFAULT 0")
        conn.commit()

    task_cols = {row["name"] for row in conn.execute("PRAGMA table_info('tasks')").fetchall()}
    if "filter_condition" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN filter_condition INTEGER DEFAULT 1")
    if "area_ids" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN area_ids TEXT")
    if "search_type" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN search_type INTEGER DEFAULT 1")
    if "info_type" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN info_type TEXT")
    if "notice_segment_type" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN notice_segment_type TEXT")
    conn.commit()

    search_cols = {row["name"] for row in conn.execute("PRAGMA table_info('search_results')").fetchall()}
    if "area_id" not in search_cols:
        conn.execute("ALTER TABLE search_results ADD COLUMN area_id TEXT")
        conn.commit()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS download_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            keyword TEXT,
            content_id TEXT NOT NULL,
            area_id TEXT,
            done INTEGER DEFAULT 0,
            updated_at TEXT,
            UNIQUE(task_id, content_id)
        )
        """)
    conn.commit()

    _dedupe_accounts_uid_openid(conn)
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_accounts_uid_openid_unique
        ON accounts(uid, openid)
        WHERE uid IS NOT NULL AND openid IS NOT NULL AND uid != '' AND openid != ''
        """)
    conn.commit()


def _dedupe_accounts_uid_openid(conn: sqlite3.Connection) -> None:
    duplicate_groups = conn.execute("""
        SELECT uid, openid, MAX(id) AS keep_id
        FROM accounts
        WHERE uid IS NOT NULL AND openid IS NOT NULL AND uid != '' AND openid != ''
        GROUP BY uid, openid
        HAVING COUNT(1) > 1
        """).fetchall()
    for group in duplicate_groups:
        conn.execute(
            "DELETE FROM accounts WHERE uid = ? AND openid = ? AND id != ?",
            (group["uid"], group["openid"], group["keep_id"]),
        )


def get_setting(conn: sqlite3.Connection, key: str, default: str) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    return row["value"]


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()
