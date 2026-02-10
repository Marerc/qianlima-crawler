import unittest

from fastapi.testclient import TestClient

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


if __name__ == "__main__":
    unittest.main()
