import unittest

from app.security import sanitize_text


class SecurityTests(unittest.TestCase):
    def test_sanitize_text(self) -> None:
        raw = "error cookie=abc123 Admin-Token=token123 token=xyz"
        cleaned = sanitize_text(raw)
        self.assertNotIn("abc123", cleaned)
        self.assertNotIn("token123", cleaned)
        self.assertNotIn("xyz", cleaned)
        self.assertIn("cookie=***", cleaned)


if __name__ == "__main__":
    unittest.main()
