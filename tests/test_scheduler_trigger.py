import unittest

from app.services.scheduler import _build_trigger


class SchedulerTriggerTests(unittest.TestCase):
    def test_build_interval_trigger(self) -> None:
        trigger = _build_trigger({"kind": "interval", "interval_seconds": 30, "cron_expr": ""})
        self.assertIsNotNone(trigger)

    def test_build_cron_trigger(self) -> None:
        trigger = _build_trigger({"kind": "cron", "interval_seconds": 0, "cron_expr": "*/5 * * * *"})
        self.assertIsNotNone(trigger)

    def test_build_invalid_trigger(self) -> None:
        trigger = _build_trigger({"kind": "cron", "interval_seconds": 0, "cron_expr": "* * *"})
        self.assertIsNone(trigger)


if __name__ == "__main__":
    unittest.main()
