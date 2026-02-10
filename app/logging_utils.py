from __future__ import annotations

import json
import logging
import os
from datetime import datetime

from app.security import sanitize_text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "logger": record.name,
            "level": record.levelname,
            "message": sanitize_text(record.getMessage()),
        }
        for key in ("task_id", "run_id", "account_id", "content_id", "stage", "status", "cost_ms", "error_code"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


def get_logger(log_dir: str, name: str) -> logging.Logger:
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    today = datetime.now().strftime("%Y-%m-%d")
    file_path = os.path.join(log_dir, f"{today}-{name}.log")
    formatter: logging.Formatter = JsonFormatter()
    if os.getenv("APP_LOG_JSON", "1").strip() in {"0", "false", "False"}:
        formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    file_handler = logging.FileHandler(file_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    return logger
