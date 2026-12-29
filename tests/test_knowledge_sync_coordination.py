"""Offline coordination: single receipt read, replay recovery and history binding."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import knowledge_sync_engine as module
from knowledge_event_bus import KnowledgeEventBus, read_event_rows


class KnowledgeSyncCoordinationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict("os.environ", {"HDVIA_TASK_CHECKPOINT_BACKEND": "file",
                                        "HDVIA_AUTOMATION_STOP": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.bus = KnowledgeEventBus(self.root)
        self.engine = module.KnowledgeSyncEngine(self.root)
        self.receipts = self.engine.state.with_name("downstream_propagation_receipts.jsonl")

    def publish(self, n):
        for i in range(n):
            self.bus.publish("KNOWLEDGE_UPDATED", {"knowledge_id": f"test:{i}", "revision": 1})

    def test_batch_reads_receipts_once_and_does_not_duplicate(self):
        self.publish(40)
        with patch.object(module, "read_event_rows", wraps=module.read_event_rows) as read:
            self.assertEqual(self.engine.sync()["processed"], 40)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(self.engine.sync()["processed"], 0)
            self.assertEqual(read.call_count, 1)
        self.assertEqual(len(read_event_rows(self.receipts)), 40)
        self.assertTrue(all(not row["consumer_confirmed"] and not row["targets"]
                            for row in read_event_rows(self.receipts)))

    def test_crash_before_checkpoint_replays_without_duplicate_receipts(self):
        self.publish(10)
        with patch.object(self.engine, "_atomic_write", side_effect=OSError("simulated failure")):
            with self.assertRaises(OSError):
                self.engine.sync()
        self.assertFalse(self.engine.state.exists())
        self.assertEqual(len(read_event_rows(self.receipts)), 10)
        self.assertEqual(self.engine.sync()["processed"], 10)
        self.assertEqual(len(read_event_rows(self.receipts)), 10)
        self.assertEqual(self.engine.sync()["processed"], 0)

    def test_replaced_valid_history_cannot_skip_unseen_event(self):
        self.publish(2)
        self.engine.sync()
        old_state = self.engine.state.read_bytes()
        self.bus.path.unlink()
        self.bus.publish("KNOWLEDGE_UPDATED", {"knowledge_id": "other:0", "revision": 1})
        self.bus.publish("KNOWLEDGE_UPDATED", {"knowledge_id": "other:1", "revision": 1})
        with self.assertRaisesRegex(ValueError, "anchor mismatch"):
            self.engine.sync()
        self.assertEqual(self.engine.state.read_bytes(), old_state)
        self.assertEqual(len(read_event_rows(self.receipts)), 2)

    def test_append_and_legacy_migration(self):
        self.publish(3)
        self.engine.sync()
        state = json.loads(self.engine.state.read_text())
        del state["last_event_digest"]
        self.engine.state.write_text(json.dumps(state))
        self.publish(4)
        self.assertEqual(self.engine.sync()["processed"], 1)
        self.assertIsInstance(json.loads(self.engine.state.read_text())["last_event_digest"], str)
        self.assertEqual(len(read_event_rows(self.receipts)), 4)

    def test_mixed_events_keep_reference_and_hold_rules(self):
        self.bus.publish("CATALOG_REFERENCE_REVIEWED", {
            "task_id": "reference-only", "status": "EXACT_TITLE_REVIEW_REQUIRED"})
        self.bus.publish("KNOWLEDGE_VERIFIED", {"knowledge_id": "unsupported", "revision": 1})
        self.bus.publish("UNKNOWN", {})
        self.assertEqual(self.engine.sync()["processed"], 2)
        self.assertEqual(json.loads(self.engine.state.read_text())["last_event_index"], 3)
        self.assertEqual(read_event_rows(self.receipts)[0]["status"], "HOLD_SCOPE_OR_REVISION_REVIEW")
        self.assertIn("reference-only", json.loads(self.engine.catalog_references.read_text()))
