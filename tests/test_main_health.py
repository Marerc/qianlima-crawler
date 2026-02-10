import unittest

from fastapi.testclient import TestClient

from app.db import get_db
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
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO tasks(
                    name, keyword, filter_condition, area_ids, time_option, search_type, info_type, notice_segment_type,
                    page_size, download_dir, enabled, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "t-export",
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
                (task_id, "k1", f"cid-{task_id}", "2703", "t1", "a1", "2026-01-01", "100", 1, "2026-01-01T00:00:00"),
            )
            conn.commit()

        with TestClient(app) as client:
            resp = client.get(f"/tasks/{task_id}/export.csv")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("text/csv", resp.headers.get("content-type", ""))
            self.assertIn("content_id", resp.text)
            self.assertIn(f"cid-{task_id}", resp.text)

    def test_task_template_endpoints(self) -> None:
        with TestClient(app) as client:
            list_resp = client.get("/task-templates")
            self.assertEqual(list_resp.status_code, 200)
            items = list_resp.json().get("items", [])
            self.assertTrue(len(items) >= 1)
            template_id = items[0]["template_id"]

            create_resp = client.post(
                f"/tasks/from-template/{template_id}",
                data={"enabled": "true"},
                follow_redirects=False,
            )
            self.assertEqual(create_resp.status_code, 303)


if __name__ == "__main__":
    unittest.main()
