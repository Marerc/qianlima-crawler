from __future__ import annotations

import threading

_METRICS_LOCK = threading.Lock()
_METRICS = {
    "runs_total": 0,
    "runs_success": 0,
    "runs_failed": 0,
    "runs_stopped": 0,
    "new_count_total": 0,
    "downloaded_count_total": 0,
}


def record_run(status: str, new_count: int, downloaded_count: int) -> None:
    with _METRICS_LOCK:
        _METRICS["runs_total"] += 1
        _METRICS["new_count_total"] += max(int(new_count), 0)
        _METRICS["downloaded_count_total"] += max(int(downloaded_count), 0)
        if status == "success":
            _METRICS["runs_success"] += 1
        elif status == "failed":
            _METRICS["runs_failed"] += 1
        else:
            _METRICS["runs_stopped"] += 1


def snapshot() -> dict:
    with _METRICS_LOCK:
        return dict(_METRICS)
