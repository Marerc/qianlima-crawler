import unittest
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

import app.main as main_mod
from app.db import get_db, init_db
from app.main import app


class MainHealthTests(unittest.TestCase):
    def test_health_live(self) -> None:
        with TestClient(app) as client:
            resp = client.get("/health/live")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json().get("status"), "ok")

    def test_health_ready(self) -> None:
        with TestClient(app) as client:
            resp = client.get("/health/ready")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json().get("status"), "ready")

    def test_task_export_csv(self) -> None:
        task_id = None
        task_name = f"t-export-{uuid4().hex[:8]}"
        try:
            with get_db() as conn:
                conn.execute(
                    """
                    INSERT INTO tasks(
                        name, keyword, filter_condition, area_ids, time_option, search_type,
                        info_type, notice_segment_type,
                        page_size, download_dir, enabled, created_at, updated_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_name,
                        "k1",
                        1,
                        "2703",
                        4,
                        1,
                        "",
                        "",
                        30,
                        "",
                        1,
                        "2026-01-01T00:00:00",
                        "2026-01-01T00:00:00",
                    ),
                )
                task_id = int(conn.execute("SELECT id FROM tasks ORDER BY id DESC LIMIT 1").fetchone()["id"])
                conn.execute(
                    """
                    INSERT INTO search_results(
                        task_id, keyword, content_id, area_id, title,
                        area_name, update_time, amount_unit, downloaded, updated_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        "k1",
                        f"cid-{task_id}",
                        "2703",
                        "t1",
                        "a1",
                        "2026-01-01",
                        "100",
                        1,
                        "2026-01-01T00:00:00",
                    ),
                )
                conn.commit()

            with TestClient(app) as client:
                resp = client.get(f"/tasks/{task_id}/export.csv")
                self.assertEqual(resp.status_code, 200)
                self.assertIn("text/csv", resp.headers.get("content-type", ""))
                self.assertIn("content_id", resp.text)
                self.assertIn(f"cid-{task_id}", resp.text)
        finally:
            if task_id is not None:
                with get_db() as conn:
                    conn.execute("DELETE FROM search_results WHERE task_id = ?", (task_id,))
                    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
                    conn.commit()

    def test_task_template_endpoints(self) -> None:
        created_task_ids: set[int] = set()
        with TestClient(app) as client:
            list_resp = client.get("/task-templates")
            self.assertEqual(list_resp.status_code, 200)
            items = list_resp.json().get("items", [])
            self.assertTrue(len(items) >= 1)
            template_id = items[0]["template_id"]

            with get_db() as conn:
                before_ids = {int(row["id"]) for row in conn.execute("SELECT id FROM tasks").fetchall()}
            create_resp = client.post(
                f"/tasks/from-template/{template_id}",
                data={"enabled": "true"},
                follow_redirects=False,
            )
            self.assertEqual(create_resp.status_code, 303)
            with get_db() as conn:
                mid_ids = {int(row["id"]) for row in conn.execute("SELECT id FROM tasks").fetchall()}

            create_resp2 = client.post(
                f"/tasks/from-template/{template_id}",
                data={"enabled": "true"},
                follow_redirects=False,
            )
            self.assertEqual(create_resp2.status_code, 303)
            with get_db() as conn:
                after_ids = {int(row["id"]) for row in conn.execute("SELECT id FROM tasks").fetchall()}

            created_task_ids = after_ids - before_ids

        self.assertIn(len(mid_ids - before_ids), (0, 1))
        self.assertEqual(after_ids, mid_ids)

        if created_task_ids:
            with get_db() as conn:
                for task_id in created_task_ids:
                    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
                conn.commit()

    def test_files_access_token(self) -> None:
        init_db()
        original_config = main_mod.CONFIG
        main_mod.CONFIG = replace(original_config, files_access_token="secret-token")
        try:
            with get_db() as conn:
                conn.execute(
                    """
                    INSERT INTO settings(key, value) VALUES(?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    ("download_dir", "downloads"),
                )
                conn.commit()
            root = Path("downloads")
            root.mkdir(parents=True, exist_ok=True)
            sample = root / "health_file_test.txt"
            sample.write_text("hello", encoding="utf-8")

            with TestClient(app) as client:
                deny = client.get(f"/files/{sample.name}")
                self.assertEqual(deny.status_code, 403)

                allow = client.get(f"/files/{sample.name}", headers={"X-File-Token": "secret-token"})
                self.assertEqual(allow.status_code, 200)
        finally:
            main_mod.CONFIG = original_config


if __name__ == "__main__":
    unittest.main()
