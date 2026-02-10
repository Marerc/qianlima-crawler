import unittest

from app.services.scheduler import _parse_keywords


class SchedulerUtilsTests(unittest.TestCase):
    def test_parse_keywords(self) -> None:
        self.assertEqual(_parse_keywords("a,b;c；d， e "), ["a", "b", "c", "d", "e"])
        self.assertEqual(_parse_keywords(""), [])


if __name__ == "__main__":
    unittest.main()
