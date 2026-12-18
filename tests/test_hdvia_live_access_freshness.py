import unittest
from datetime import datetime, timedelta, timezone
from source_freshness import live_access_status, temporal_status


class LiveAccessFreshnessTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)

    def status(self, timestamp, ttl=15):
        return live_access_status({"accessed_at": timestamp}, ttl_minutes=ttl, now=self.now)

    def test_recent_retrieval(self):
        self.assertEqual(self.status("2026-12-14T09:59:00Z"), "RECENT_ACCESS")

    def test_timezone_offset(self):
        self.assertEqual(self.status("2026-12-14T16:59:00+07:00"), "RECENT_ACCESS")

    def test_missing_retrieval(self):
        for timestamp in (None, ""):
            with self.subTest(timestamp=timestamp):
                self.assertEqual(self.status(timestamp), "MISSING_ACCESS_TIME")

    def test_invalid_retrieval(self):
        for timestamp in ("2026-12-14", "2026-12-14T09:59:00", "bad", 123):
            with self.subTest(timestamp=timestamp):
                self.assertEqual(self.status(timestamp), "INVALID_ACCESS_TIME")

    def test_future_retrieval(self):
        self.assertEqual(self.status("2026-12-14T10:00:01Z"), "FUTURE_ACCESS_TIME")

    def test_exact_ttl_is_expired(self):
        self.assertEqual(self.status("2026-12-14T09:45:00Z"), "STALE_ACCESS_TIME")

    def test_ttl_boundary_inside(self):
        self.assertEqual(self.status("2026-12-14T09:45:01Z"), "RECENT_ACCESS")

    def test_domain_ttl(self):
        stamp = "2026-12-14T09:30:00Z"
        self.assertEqual(self.status(stamp, 15), "STALE_ACCESS_TIME")
        self.assertEqual(self.status(stamp, 60), "RECENT_ACCESS")

    def test_recent_fetch_does_not_validate_expired_claim(self):
        row = {"accessed_at": "2026-12-14T09:59:00Z", "valid_to": "2026-12-13"}
        self.assertEqual(live_access_status(row, ttl_minutes=15, now=self.now), "RECENT_ACCESS")
        self.assertEqual(temporal_status(row, self.now), "EXPIRED_OR_HISTORICAL")

    def test_invalid_ttl(self):
        for ttl in (0, -1, True, "15"):
            with self.subTest(ttl=ttl):
                with self.assertRaises(ValueError):
                    self.status("2026-12-14T09:59:00Z", ttl)


if __name__ == "__main__":
    unittest.main()
