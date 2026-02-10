from __future__ import annotations

import csv
from datetime import datetime
from io import StringIO
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_config
from app.db import get_db, get_setting, init_db, set_setting
from app.services.account import (
    delete_account,
    get_account,
    list_accounts,
    refresh_account,
    toggle_account,
    update_account_cookie,
    update_account_cookie_by_uid_openid,
    update_account_name,
)
from app.services.downloads import (
    export_task_search_results,
    list_downloaded_items,
    list_downloaded_items_by_task,
    load_task_search_results,
)
from app.services.metrics import snapshot as metrics_snapshot
from app.services.scan_login import check_scan, get_scan, public_scan_payload, start_scan
from app.services.scheduler import scheduler_is_running, scheduler_refresh, scheduler_start
from app.services.task_templates import get_template, list_templates
from app.services.tasks import (
    create_task,
    delete_task,
    get_task,
    get_task_status,
    list_runs,
    list_tasks,
    manual_run_task,
    request_stop,
    toggle_task,
    upsert_schedule,
)

BASE_DIR = Path(__file__).resolve().parent
CONFIG = get_config()
QR_DIR = Path("data") / "qr"
QR_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="Qianlima Manager")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.mount("/qr", StaticFiles(directory=str(QR_DIR)), name="qr")
ALLOWED_FILE_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".csv",
    ".txt",
    ".md",
    ".json",
    ".zip",
    ".rar",
    ".7z",
    ".png",
    ".jpg",
    ".jpeg",
}


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    scheduler_start()
    scheduler_refresh()


@app.get("/")
def index() -> RedirectResponse:
    return RedirectResponse(url="/tasks", status_code=303)


@app.get("/health/live")
def health_live() -> dict:
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready() -> dict:
    try:
        with get_db() as conn:
            conn.execute("SELECT 1").fetchone()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"db not ready: {exc}")
    if not scheduler_is_running():
        raise HTTPException(status_code=503, detail="scheduler not running")
    return {"status": "ready"}


@app.get("/metrics")
def metrics() -> dict:
    return metrics_snapshot()


@app.get("/accounts")
def accounts_page(request: Request):
    with get_db() as conn:
        accounts = list_accounts(conn)
    return TEMPLATES.TemplateResponse("accounts.html", {"request": request, "accounts": accounts})


@app.get("/accounts/{account_id}")
def account_detail_page(request: Request, account_id: int):
    with get_db() as conn:
        account = get_account(conn, account_id)
    return TEMPLATES.TemplateResponse("account_detail.html", {"request": request, "account": account})


@app.post("/accounts/scan/start")
def accounts_scan_start():
    scan = start_scan()
    return RedirectResponse(url=f"/accounts/scan/{scan['session_id']}", status_code=303)


@app.get("/accounts/scan/{scan_id}")
def accounts_scan_page(request: Request, scan_id: str):
    scan = get_scan(scan_id)
    if not scan:
        return RedirectResponse(url="/accounts", status_code=303)
    return TEMPLATES.TemplateResponse(
        "scan_login.html",
        {"request": request, "scan": public_scan_payload(scan), "scan_id": scan_id},
    )


@app.get("/accounts/scan/{scan_id}/status")
def accounts_scan_status(scan_id: str):
    with get_db() as conn:
        scan = check_scan(scan_id, conn)
    return public_scan_payload(scan)


@app.post("/accounts/scan/{scan_id}/check")
def accounts_scan_check(request: Request, scan_id: str):
    with get_db() as conn:
        scan = check_scan(scan_id, conn)
    if scan.get("status") == "success":
        scheduler_refresh()
    return TEMPLATES.TemplateResponse("scan_login.html", {"request": request, "scan": scan, "scan_id": scan_id})


@app.post("/accounts/{account_id}/toggle")
def accounts_toggle(account_id: int):
    with get_db() as conn:
        toggle_account(conn, account_id)
    scheduler_refresh()
    return RedirectResponse(url="/accounts", status_code=303)


@app.post("/accounts/{account_id}/delete")
def accounts_delete(account_id: int):
    with get_db() as conn:
        delete_account(conn, account_id)
    scheduler_refresh()
    return RedirectResponse(url="/accounts", status_code=303)


@app.post("/accounts/{account_id}/refresh")
def accounts_refresh(account_id: int):
    with get_db() as conn:
        refresh_account(conn, account_id)
    return RedirectResponse(url="/accounts", status_code=303)


@app.post("/accounts/{account_id}/cookie")
def accounts_update_cookie(account_id: int):
    with get_db() as conn:
        update_account_cookie_by_uid_openid(conn, account_id)
    return RedirectResponse(url="/accounts", status_code=303)


@app.post("/accounts/{account_id}/cookie_raw")
def accounts_update_cookie_raw(account_id: int, cookie: str = Form(...)):
    cookie = cookie.strip()
    with get_db() as conn:
        update_account_cookie(conn, account_id, cookie)
    return RedirectResponse(url=f"/accounts/{account_id}", status_code=303)


@app.post("/accounts/{account_id}/name")
def accounts_update_name(account_id: int, name: str = Form(...)):
    with get_db() as conn:
        update_account_name(conn, account_id, name)
    return RedirectResponse(url="/accounts", status_code=303)


@app.get("/tasks")
def tasks_page(request: Request):
    with get_db() as conn:
        tasks = list_tasks(conn)
    return TEMPLATES.TemplateResponse("tasks.html", {"request": request, "tasks": tasks})


@app.get("/task-templates")
def task_templates():
    return {"items": list_templates()}


@app.post("/tasks/from-template/{template_id}")
def task_create_from_template(template_id: str, enabled: bool = Form(True)):
    template = get_template(template_id)
    if not template:
        raise HTTPException(status_code=404, detail="template not found")
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT id FROM tasks
            WHERE name = ? AND keyword = ? AND filter_condition = ? AND area_ids = ?
              AND time_option = ? AND search_type = ? AND ifnull(info_type, '') = ?
              AND ifnull(notice_segment_type, '') = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (
                template["name"],
                template["keyword"],
                int(template["filter_condition"]),
                str(template["area_ids"]),
                int(template["time_option"]),
                int(template["search_type"]),
                str(template["info_type"]),
                str(template["notice_segment_type"]),
            ),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE tasks SET enabled = ?, updated_at = ? WHERE id = ?",
                (1 if enabled else 0, datetime.now().isoformat(timespec="seconds"), int(row["id"])),
            )
            conn.commit()
        else:
            create_task(
                conn,
                name=template["name"],
                keyword=template["keyword"],
                filter_condition=int(template["filter_condition"]),
                area_ids=str(template["area_ids"]),
                time_option=int(template["time_option"]),
                search_type=int(template["search_type"]),
                info_type=str(template["info_type"]),
                notice_segment_type=str(template["notice_segment_type"]),
                page_size=int(template["page_size"]),
                download_dir=str(template["download_dir"]),
                enabled=enabled,
            )
    scheduler_refresh()
    return RedirectResponse(url="/tasks", status_code=303)


@app.get("/settings")
def settings_page(request: Request):
    with get_db() as conn:
        settings = {
            "log_dir": get_setting(conn, "log_dir", CONFIG.default_log_dir),
            "download_dir": get_setting(conn, "download_dir", CONFIG.default_download_dir),
            "daily_limit": get_setting(conn, "daily_limit", str(CONFIG.default_daily_limit)),
        }
    return TEMPLATES.TemplateResponse("settings.html", {"request": request, "settings": settings})


@app.get("/downloads")
def downloads_page(request: Request):
    items = list_downloaded_items()
    return TEMPLATES.TemplateResponse("downloads.html", {"request": request, "items": items})


@app.get("/files/{file_path:path}")
def files_view(request: Request, file_path: str):
    with get_db() as conn:
        download_root = get_setting(conn, "download_dir", CONFIG.default_download_dir)
    required_token = CONFIG.files_access_token
    if required_token:
        token = request.headers.get("X-File-Token", "").strip()
        if token != required_token:
            raise HTTPException(status_code=403, detail="Forbidden")
    root = Path(download_root).expanduser().resolve()
    target = (root / file_path).resolve()
    if not str(target).startswith(str(root)):
        raise HTTPException(status_code=404, detail="Not found")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if target.is_file():
        ext = target.suffix.lower()
        if ext and ext not in ALLOWED_FILE_EXTENSIONS:
            raise HTTPException(status_code=403, detail="Forbidden file type")
    return FileResponse(target)


@app.post("/tasks")
def tasks_create(
    name: str = Form(...),
    keyword: str = Form(...),
    filter_condition: int = Form(1),
    area_ids: str = Form("2703"),
    time_option: int = Form(4),
    search_type: int = Form(1),
    info_type: str = Form(""),
    notice_segment_type: str = Form(""),
    enabled: bool = Form(False),
):
    keyword = keyword.replace("，", ",")
    area_ids_str = area_ids or "2703"
    info_type_str = info_type
    notice_str = notice_segment_type
    with get_db() as conn:
        create_task(
            conn,
            name=name,
            keyword=keyword,
            filter_condition=filter_condition,
            area_ids=area_ids_str,
            time_option=time_option,
            search_type=search_type,
            info_type=info_type_str,
            notice_segment_type=notice_str,
            page_size=30,
            download_dir="",
            enabled=enabled,
        )
    scheduler_refresh()
    return RedirectResponse(url="/tasks", status_code=303)


@app.get("/tasks/{task_id}")
def task_detail_page(request: Request, task_id: int):
    with get_db() as conn:
        task = get_task(conn, task_id)
        runs = list_runs(conn, task_id, limit=20)
    page = int(request.query_params.get("page", "1") or 1)
    page = max(page, 1)
    search_results = {"items": [], "total": 0, "page": page, "page_size": 30}
    downloaded_items = []
    if task:
        search_results = load_task_search_results(task_id, page=page, page_size=30)
        downloaded_items = list_downloaded_items_by_task(task_id)
    return TEMPLATES.TemplateResponse(
        "task_detail.html",
        {
            "request": request,
            "task": task,
            "runs": runs,
            "search_results": search_results,
            "downloaded_items": downloaded_items,
        },
    )


@app.post("/tasks/{task_id}/toggle")
def task_toggle(task_id: int):
    with get_db() as conn:
        toggle_task(conn, task_id)
    scheduler_refresh()
    return RedirectResponse(url="/tasks", status_code=303)


@app.post("/tasks/{task_id}/delete")
def task_delete(task_id: int):
    with get_db() as conn:
        delete_task(conn, task_id)
    scheduler_refresh()
    return RedirectResponse(url="/tasks", status_code=303)


@app.post("/tasks/{task_id}/run")
def task_run(task_id: int):
    manual_run_task(task_id)
    return RedirectResponse(url=f"/tasks/{task_id}", status_code=303)


@app.post("/tasks/{task_id}/stop")
def task_stop(task_id: int):
    with get_db() as conn:
        request_stop(conn, task_id)
    return RedirectResponse(url=f"/tasks/{task_id}", status_code=303)


@app.get("/tasks/{task_id}/status")
def task_status(task_id: int):
    with get_db() as conn:
        return get_task_status(conn, task_id)


@app.get("/tasks/{task_id}/export.csv")
def task_export_csv(task_id: int):
    rows = export_task_search_results(task_id)
    output = StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=["keyword", "content_id", "title", "area_name", "update_time", "amount_unit", "downloaded"],
    )
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return PlainTextResponse(
        output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="task-{task_id}-search-results.csv"'},
    )


@app.post("/tasks/{task_id}/schedule")
def task_schedule(
    task_id: int,
    kind: str = Form(...),
    cron_expr: str = Form(""),
    interval_seconds: int = Form(0),
    enabled: bool = Form(False),
):
    with get_db() as conn:
        upsert_schedule(
            conn,
            task_id=task_id,
            kind=kind,
            cron_expr=cron_expr,
            interval_seconds=interval_seconds,
            enabled=enabled,
        )
    scheduler_refresh()
    return RedirectResponse(url=f"/tasks/{task_id}", status_code=303)


@app.post("/settings")
def update_settings(
    log_dir: str = Form(CONFIG.default_log_dir),
    download_dir: str = Form(CONFIG.default_download_dir),
    daily_limit: int = Form(CONFIG.default_daily_limit),
):
    with get_db() as conn:
        set_setting(conn, "log_dir", log_dir)
        set_setting(conn, "download_dir", download_dir)
        set_setting(conn, "daily_limit", str(daily_limit))
    return RedirectResponse(url="/tasks", status_code=303)
