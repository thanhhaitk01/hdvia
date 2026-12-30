"""Bounded shared event replay without skipping unresolved revisions."""
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from knowledge_event_bus import KnowledgeEventBus
from knowledge_sync_engine import KnowledgeSyncEngine
from knowledge_ledger import LedgerUnavailable
from task_checkpoint_store import PostgresTaskCheckpoints


def events(count):
    rows = []
    for n in range(count):
        payload = {"knowledge_id": f"qa:test-{n}", "revision": 1}
        event_id = KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED", payload)
        rows.append({"task_key": "knowledge-event:" + event_id,
                     "payload": {"type": "KNOWLEDGE_VERIFIED", "event_id": event_id,
                                 "payload": payload}})
    return sorted(rows, key=lambda row: row["task_key"])


class FakeShared:
    def __init__(self, rows):
        self.rows = rows
        self.receipts = {}
        self.pages = []
        self.attempts = 0
        self.concurrent = False
        self.cursor = None
        self.cursor_writes = 0
        self.cursor_conflict = False
        self.cursor_failure = False

    def pending_knowledge_events(self, limit=100, *, after_key=None):
        self.pages.append(after_key)
        return [r for r in self.rows if (after_key is None or r["task_key"] > after_key)
                and "knowledge-dispatch:" + r["payload"]["event_id"] not in self.receipts][:limit]

    def append(self, key, payload, *, expected_revision):
        if key == KnowledgeSyncEngine.REPLAY_CURSOR_KEY:
            self.cursor_writes += 1
            if self.cursor_failure:
                raise LedgerUnavailable("simulated cursor write failure")
            if self.cursor_conflict or expected_revision != (self.cursor or {}).get("revision", 0):
                return "STALE_REVISION"
            self.cursor = {"revision": expected_revision + 1, "payload": dict(payload)}
            return "COMMITTED"
        assert expected_revision == 0
        self.attempts += 1
        assert key not in self.receipts
        self.receipts[key] = {"revision": 1, "payload": payload}
        return "ALREADY_CURRENT" if self.concurrent else "COMMITTED"

    def current(self, key):
        if key == KnowledgeSyncEngine.REPLAY_CURSOR_KEY:
            return self.cursor
        return self.receipts.get(key)


class SharedDispatchPagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": "1",
                                        "HDVIA_TASK_CHECKPOINT_BACKEND": "file",
                                        "VERCEL_ENV": "qa"})
        env.start()
        self.addCleanup(env.stop)
        self.engine = KnowledgeSyncEngine(self.temp.name)
        self.ledger = MagicMock()
        self.current = {}
        self.ledger.current.side_effect = self.current.get
        for p in (patch("knowledge_ledger.configured_postgres", return_value=self.ledger),
                  patch("knowledge_claims.has_public_evidence", side_effect=lambda row: bool(row))):
            p.start()
            self.addCleanup(p.stop)

    def set_queue(self, rows, ready=()):
        store = FakeShared(rows)
        self.engine._shared = store
        self.ready(ready)
        return store

    def ready(self, rows):
        for row in rows:
            claim = row["payload"]["payload"]
            self.current[claim["knowledge_id"]] = claim

    def test_blocked_prefix_does_not_prevent_later_dispatch(self):
        rows = events(135)
        store = self.set_queue(rows, rows[100:])
        result = self.engine.sync()
        self.assertEqual((result["processed"], result["pending_deferred"],
                          result["pending_scanned"], result["pages_scanned"]), (35, 100, 135, 2))
        self.assertEqual(store.pages, [None, rows[99]["task_key"]])
        self.assertEqual(len(store.receipts), 35)
        self.assertTrue(all(not r["payload"]["consumer_confirmed"] for r in store.receipts.values()))
        # Repair the earlier dependencies: next run starts at head again.
        self.ready(rows[:100])
        result = self.engine.sync()
        self.assertEqual(result["processed"], 100)
        self.assertEqual(len(store.receipts), 135)
        self.assertEqual(self.engine.sync()["processed"], 0)

    def test_scan_budget_preserves_all_unresolved_events(self):
        rows = events(430)
        store = self.set_queue(rows)
        result = self.engine.sync()
        self.assertEqual(result["pending_scanned"], 400)
        self.assertEqual(result["pending_deferred"], 400)
        self.assertEqual(result["pages_scanned"], 4)
        self.assertTrue(result["scan_budget_reached"])
        self.assertEqual(store.attempts, 0)
        self.assertFalse(store.receipts)

    def test_dispatch_attempt_budget_includes_concurrent_receipts(self):
        rows = events(250)
        store = self.set_queue(rows, rows)
        store.concurrent = True
        result = self.engine.sync()
        self.assertEqual(result["dispatch_attempts"], 100)
        self.assertEqual(result["processed"], 0)
        self.assertEqual(len(store.receipts), 100)
        self.assertEqual(result["pages_scanned"], 1)
        store.concurrent = False
        self.assertEqual(self.engine.sync()["processed"], 100)
        self.assertEqual(self.engine.sync()["processed"], 50)

    def test_mixed_page_budget_remains_100_dispatch_attempts(self):
        rows = events(300)
        store = self.set_queue(rows, rows[65:])
        result = self.engine.sync()
        self.assertEqual(result["processed"], 100)
        self.assertEqual(result["pending_scanned"], 165)
        self.assertEqual(store.attempts, 100)

    def test_invalid_identity_in_later_page_fails_closed(self):
        rows = events(101)
        rows[100]["payload"]["event_id"] = "invalid"
        store = self.set_queue(rows)
        with self.assertRaisesRegex(LedgerUnavailable, "Invalid shared event identity"):
            self.engine.sync()
        self.assertEqual(store.receipts, {})


    def restart(self, store):
        self.engine = KnowledgeSyncEngine(self.temp.name)
        self.engine._shared = store

    def test_rotates_past_800_deferred_after_worker_restart(self):
        rows = events(850)
        store = self.set_queue(rows, rows[800:])
        first = self.engine.sync()
        self.assertEqual((first["pending_scanned"], first["processed"]), (400, 0))
        self.assertEqual(first["replay_cursor_status"], "ADVANCED")
        self.assertEqual(store.cursor["payload"]["after_key"], rows[399]["task_key"])
        self.restart(store)
        second = self.engine.sync()
        self.assertEqual((second["pending_scanned"], second["processed"]), (400, 0))
        self.assertEqual(store.cursor["payload"]["after_key"], rows[699]["task_key"])
        self.restart(store)
        third = self.engine.sync()
        self.assertEqual(third["processed"], 50)
        self.assertEqual(third["replay_cursor_status"], "WRAPPED")
        self.assertIsNone(store.cursor["payload"]["after_key"])
        self.assertEqual(len(store.receipts), 50)
        self.assertEqual(len(store.pending_knowledge_events()), 100)
        # Previously deferred head can become eligible at any time.
        self.ready(rows[:100])
        self.assertEqual(self.engine.sync()["processed"], 100)
        self.assertEqual(len(store.receipts), 150)

    def test_wrap_revisits_middle_after_dependencies_recover(self):
        rows = events(620)
        store = self.set_queue(rows)
        self.engine.sync()
        self.ready(rows[150:160])
        self.engine.sync()  # tail reached, wraps without falsely acknowledging middle
        self.assertIsNone(store.cursor["payload"]["after_key"])
        self.assertEqual(len(store.receipts), 0)
        self.assertEqual(self.engine.sync()["processed"], 10)
        self.assertEqual(len(store.receipts), 10)

    def test_cas_conflict_does_not_retry_or_claim_success(self):
        rows = events(600)
        store = self.set_queue(rows)
        store.cursor_conflict = True
        result = self.engine.sync()
        self.assertEqual(result["replay_cursor_status"], "CONCURRENT")
        self.assertEqual(store.cursor_writes, 1)
        self.assertIsNone(store.cursor)
        self.assertFalse(store.receipts)

    def test_failed_cursor_write_preserves_dispatch_receipts(self):
        rows = events(500)
        store = self.set_queue(rows, rows[200:210])
        store.cursor_failure = True
        with self.assertRaisesRegex(LedgerUnavailable, "simulated cursor write failure"):
            self.engine.sync()
        self.assertEqual(len(store.receipts), 10)
        self.assertIsNone(store.cursor)
        store.cursor_failure = False
        self.restart(store)
        self.assertEqual(self.engine.sync()["processed"], 0)
        self.assertEqual(len(store.receipts), 10)
        self.assertEqual(store.cursor_writes, 2)

    def test_corrupt_cursor_fails_closed(self):
        rows = events(500)
        store = self.set_queue(rows)
        store.cursor = {"revision": 1, "payload": {
            "schema": KnowledgeSyncEngine.REPLAY_CURSOR_SCHEMA, "after_key": "wrong-key"}}
        with self.assertRaisesRegex(LedgerUnavailable, "Invalid shared replay cursor key"):
            self.engine.sync()
        self.assertEqual(store.cursor_writes, 0)
        self.assertFalse(store.receipts)

    def test_partial_page_does_not_advance_past_unexamined_items(self):
        rows = events(250)
        store = self.set_queue(rows, rows[65:])
        result = self.engine.sync()
        self.assertEqual(result["processed"], 100)
        self.assertEqual(store.cursor["payload"]["after_key"], rows[164]["task_key"])
        self.assertEqual(self.engine.sync()["processed"], 85)
        self.assertEqual(len(store.receipts), 185)

    def test_short_replay_does_not_write_metadata(self):
        rows = events(30)
        store = self.set_queue(rows, rows)
        result = self.engine.sync()
        self.assertEqual(result["replay_cursor_status"], "NOT_NEEDED")
        self.assertEqual(store.cursor_writes, 0)
        self.assertEqual(store.attempts, 30)

    def test_continuous_head_load_reserves_capacity_for_tail(self):
        rows = events(600)
        store = self.set_queue(rows[300:], rows[300:])
        self.assertEqual(self.engine.sync()["processed"], 100)
        self.assertEqual(store.cursor["payload"]["after_key"], rows[399]["task_key"])
        for start in (0, 100, 200):
            newcomers = rows[start:start+100]
            store.rows = sorted(store.rows + newcomers, key=lambda row: row["task_key"])
            self.ready(newcomers)
            self.restart(store)
            result = self.engine.sync()
            self.assertTrue(result["tail_quota_reserved"])
            self.assertEqual(result["head_dispatch_attempts"], 50)
            self.assertEqual(result["tail_dispatch_attempts"], 50)
            self.assertEqual(result["processed"], 100)
            self.assertLessEqual(result["pending_scanned"], 400)
        # Despite adding 300 new low-key events, 250 of the initial 300
        # have been dispatched, including the far tail.
        self.assertEqual(sum("knowledge-dispatch:" + row["payload"]["event_id"] in store.receipts
                             for row in rows[300:]), 250)

    def test_tail_wrap_returns_unused_capacity_to_head(self):
        rows = events(200)
        store = self.set_queue(rows[100:], rows[100:])
        self.assertEqual(self.engine.sync()["processed"], 100)
        store.rows = sorted(store.rows + rows[:100], key=lambda row: row["task_key"])
        self.ready(rows[:100])
        result = self.engine.sync()
        self.assertEqual(result["head_dispatch_attempts"], 50)
        self.assertEqual(result["tail_dispatch_attempts"], 0)
        self.assertEqual(result["wrap_fill_attempts"], 50)
        self.assertEqual(result["processed"], 100)
        self.assertEqual(result["pending_scanned"], 100)
        self.assertEqual(result["replay_cursor_status"], "WRAPPED")
        self.assertEqual(len(store.receipts), 200)
        self.assertIsNone(store.cursor["payload"]["after_key"])

    def test_active_cursor_does_not_reprocess_tail_overlap(self):
        rows = events(250)
        store = self.set_queue(rows, rows)
        store.cursor = {"revision": 1, "payload": {
            "schema": KnowledgeSyncEngine.REPLAY_CURSOR_SCHEMA,
            "after_key": rows[59]["task_key"]}}
        result = self.engine.sync()
        self.assertEqual(result["processed"], 100)
        self.assertEqual(result["head_dispatch_attempts"], 50)
        self.assertEqual(result["tail_dispatch_attempts"], 50)
        self.assertEqual(len(store.receipts), 100)
        self.assertEqual(store.cursor["payload"]["after_key"], rows[109]["task_key"])
        self.assertFalse(any("knowledge-dispatch:" + row["payload"]["event_id"] in store.receipts
                             for row in rows[50:60]))

    def test_failed_cursor_validation_prevents_full_head_dispatch(self):
        rows = events(100)
        store = self.set_queue(rows, rows)
        store.cursor = {"revision": 1, "payload": {"schema": "bad", "after_key": None}}
        with self.assertRaisesRegex(LedgerUnavailable, "Invalid shared replay cursor checkpoint"):
            self.engine.sync()
        self.assertFalse(store.receipts)
        self.assertEqual(store.cursor_writes, 0)


class PostgresPageQueryTests(unittest.TestCase):
    def test_cursor_is_parameterized_and_preserves_revision_guard(self):
        ledger = MagicMock()
        conn = MagicMock()
        ledger._connect.return_value.__enter__.return_value = conn
        ledger._driver.Error = type("FakeDriverError", (Exception,), {})
        store = PostgresTaskCheckpoints(ledger)
        key = "knowledge-event:evt:" + "a" * 24
        conn.execute.return_value.fetchall.return_value = [(key, 1, {"type": "test"})]
        with patch.dict("os.environ", {"VERCEL_ENV": "qa"}):
            self.assertEqual(store.pending_knowledge_events(1)[0]["task_key"], key)
            self.assertEqual(conn.execute.call_args.args[1], (1,))
            store.pending_knowledge_events(11, after_key=key)
            sql, params = conn.execute.call_args.args
            self.assertIn("e.task_key>%s", sql)
            self.assertIn("e.revision>1", sql)
            self.assertIn("NOT EXISTS", sql)
            self.assertNotIn(key, sql)
            self.assertEqual(params, (key, key, 11))
            conn.execute.return_value.fetchall.return_value = [(key, 2, {})]
            with self.assertRaisesRegex(LedgerUnavailable, "Invalid shared event revision"):
                store.pending_knowledge_events(after_key=key)
            with self.assertRaises(ValueError):
                store.pending_knowledge_events(after_key="arbitrary")
            with self.assertRaises(ValueError):
                store.pending_knowledge_events(limit=101)
