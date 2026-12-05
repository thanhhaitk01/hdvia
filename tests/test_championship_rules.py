import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from championship import add_months, event_open, sunday_key

VN = ZoneInfo("Asia/Ho_Chi_Minh")


class ChampionshipScheduleTests(unittest.TestCase):
    def test_opens_only_on_sunday_between_20_and_21(self):
        self.assertTrue(event_open(datetime(2026, 12, 6, 20, 0, 0, tzinfo=VN)))
        self.assertTrue(event_open(datetime(2026, 12, 6, 20, 59, 59, tzinfo=VN)))
        self.assertFalse(event_open(datetime(2026, 12, 6, 19, 59, 59, tzinfo=VN)))
        self.assertFalse(event_open(datetime(2026, 12, 6, 21, 0, 0, tzinfo=VN)))
        self.assertFalse(event_open(datetime(2026, 12, 5, 20, 30, 0, tzinfo=VN)))

    def test_sunday_week_key(self):
        self.assertEqual(sunday_key(datetime(2026, 12, 6, 20, 0, tzinfo=VN)), "2026-12-06")
        self.assertEqual(sunday_key(datetime(2026, 12, 7, 8, 0, tzinfo=VN)), "2026-12-06")

    def test_six_month_transition_uses_calendar_months(self):
        self.assertEqual(
            add_months(datetime(2026, 8, 31, 20, 0, tzinfo=VN), 6),
            datetime(2027, 2, 28, 20, 0, tzinfo=VN),
        )


if __name__ == "__main__":
    unittest.main()
