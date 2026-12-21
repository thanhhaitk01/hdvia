"""Regression tests for private-report clocks. Synthetic SQLite data only."""
from datetime import datetime, timedelta, timezone
import sqlite3
import unittest
from uuid import uuid4

import quick_incident_repository as repo

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def at(seconds):
    return START + timedelta(seconds=seconds)


class TestReportPrecision(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,status TEXT,session_version INTEGER)")
        self.db.executemany("INSERT INTO users VALUES(?,'ACTIVE',1)", [(1,), (2,), (3,)])
        repo.create_schema(self.db)
        repo.create_review_schema(self.db)
        self.db.commit()

    def send(self, actor, seconds):
        data = dict(kind="MAP", component="MAP", request_id=str(uuid4()))
        return repo.submit(self.db, data, actor_id=actor, session_version=1, now=at(seconds))

    def ack(self, through):
        repo.acknowledge_group(self.db, kind="MAP", component="MAP", through=through, now=at(2))

    def test_traffic_and_technical_telemetry_keep_their_original_precision(self):
        from quick_incident_policy import build_report, technical_event
        instant = at(0.8123)
        location = dict(lat=16, lon=108, consent=True, captured_at=instant.isoformat(), accuracy_m=10)
        event = build_report(dict(request_id=str(uuid4()), kind="FLOOD", location=location),
                             actor_id=1, now=instant)
        self.assertEqual(event["received_at"], START.isoformat())
        self.assertEqual(event["expires_at"], (START + timedelta(hours=1)).isoformat())
        technical = technical_event(component="MAP", code="TIMEOUT", status=504, now=instant)
        self.assertEqual(technical["received_at"], START.isoformat())

    def test_interval_just_below_then_at_twenty_seconds(self):
        self.assertEqual(self.send(1, 0.9), "STORED")
        self.assertEqual(self.send(1, 20.899999), "RATE_LIMIT")
        self.assertEqual(self.send(1, 20.9), "STORED")

    def test_rolling_hour_just_below_then_at_expiry(self):
        for i in range(12):
            self.assertEqual(self.send(1, 20*i + 0.9), "STORED")
        self.assertEqual(self.send(1, 3600.899999), "RATE_LIMIT")
        self.assertEqual(self.send(1, 3600.9), "STORED")

    def test_later_same_second_report_stays_pending(self):
        self.assertEqual(self.send(1, -1), "STORED")
        stamp = at(0.1)
        self.assertEqual(repo.review_summary(self.db, now=stamp)[0]["total"], 1)
        self.assertEqual(self.send(2, 0.8), "STORED")
        self.ack(stamp.isoformat())
        self.assertEqual(repo.review_summary(self.db, now=at(2)),
                         [dict(kind="MAP", component="MAP", total=2, pending=1)])

    def test_mixed_legacy_and_fractional_text(self):
        old = START.isoformat(timespec="seconds")
        self.db.execute("INSERT INTO private_system_reports VALUES(1,?,'MAP','MAP',?)",
                        (str(uuid4()), old))
        self.db.commit()
        self.assertEqual(self.send(2, 0.000001), "STORED")
        self.ack(old)
        self.assertEqual(repo.review_summary(self.db, now=at(0))[0]["total"], 1)
        self.assertEqual(repo.review_summary(self.db, now=at(1))[0]["pending"], 1)
        self.ack(at(0.5).isoformat())
        self.ack(old)
        self.assertEqual(repo.review_summary(self.db, now=at(1))[0]["pending"], 0)
        self.assertEqual(self.send(1, 19.999999), "RATE_LIMIT")
        self.assertEqual(self.send(1, 20), "STORED")

    def test_retention_relative_to_fractional_cutoff(self):
        self.assertEqual(self.send(1, 0), "STORED")
        self.assertEqual(self.send(2, 0.1), "STORED")
        now = at(0.1).astimezone(timezone(timedelta(hours=7))) + timedelta(days=repo.RETENTION_DAYS)
        self.assertEqual(repo.review_summary(self.db, now=now)[0]["total"], 1)
        self.assertEqual(repo.purge_expired(self.db, now=now), 1)
        self.assertEqual(repo.review_summary(self.db, now=now)[0]["total"], 1)


if __name__ == "__main__":
    unittest.main()
