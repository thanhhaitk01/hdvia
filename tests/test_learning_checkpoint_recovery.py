"""Run only the file-backed planner, with synthetic records and network disabled."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import continuous_learning_worker as worker
from knowledge_change_detector import KnowledgeChangeDetector, now
from selfqa_feedback_loop import offline


def sample(key, value):
    return {"knowledge_key": key, "knowledge_value": {"v": value}, "source": "QA",
            "domain": "HISTORY", "checked_at": now(), "review_only": True,
            "source_read_authorized": False, "execution_authorized": False,
            "publication_authorized": False}


class LearningCheckpointRecovery(unittest.TestCase):
    def setUp(self):
        self.enterContext(offline())
        self.enterContext(patch.dict(os.environ, {"HDVIA_TASK_CHECKPOINT_BACKEND": "file",
                                                 "HDVIA_LEARNING_TASK_CAP": "10"}))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        directory = self.root / "data/acquisition"
        self.queue = directory / worker.CAND.name
        self.checkpoint = directory / "knowledge_change_state.json"

    def plan(self, records, cap=10):
        # Exercise only the inner planner in a disposable directory. Keep the
        # real process-wide STOP switch untouched.
        return worker._run_once(records, sandbox_root=self.root, task_cap=cap)

    def assert_refresh(self, result, key):
        self.assertEqual(result["task_count"], 1)
        row, = result["tasks"]
        self.assertEqual((row["task_type"], row["knowledge_key"], row["reason"]),
                         ("KNOWLEDGE_REFRESH", key, "MATERIAL_CHANGE"))
        self.assertTrue(row["review_only"])
        for field in ("source_read_authorized", "execution_authorized", "publication_authorized"):
            self.assertIs(row[field], False)
        self.assertIn(row, worker.load_candidate_queue(self.queue)["items"])

    def test_queue_write_failure_leaves_original_transition_replayable(self):
        self.plan([sample("A", 1)])
        before = self.checkpoint.read_bytes()
        delta = [sample("A", 2)]
        with patch.object(worker, "save", side_effect=OSError("queue full")):
            with self.assertRaisesRegex(OSError, "queue full"):
                self.plan(delta)
        self.assertEqual(self.checkpoint.read_bytes(), before)
        self.assert_refresh(self.plan(delta), "A")
        self.assertEqual(self.plan(delta)["task_count"], 0)

    def test_interruption_after_queue_save_replays_without_duplicate(self):
        self.plan([sample("A", 1)])
        before = self.checkpoint.read_bytes()
        delta = [sample("A", 2)]
        save = worker.save

        def fail_state(path, payload):
            if path.name == worker.STATE.name:
                raise OSError("state unavailable")
            save(path, payload)

        with patch.object(worker, "save", side_effect=fail_state):
            with self.assertRaisesRegex(OSError, "state unavailable"):
                self.plan(delta)
        self.assertTrue(self.queue.exists())
        self.assertEqual(self.checkpoint.read_bytes(), before)
        self.assert_refresh(self.plan(delta), "A")
        self.assertEqual(len(worker.load_candidate_queue(self.queue)["items"]), 1)
        self.assertEqual(len(json.loads(self.checkpoint.read_text())["recent_revisions"]["A"]), 1)

    def test_capped_replays_commit_only_scheduled_transitions(self):
        self.plan([sample(key, 1) for key in "ABC"])
        delta = [sample(key, 2) for key in "ABC"]
        before = self.checkpoint.read_bytes()
        self.assertEqual(self.plan(delta, cap=0)["task_count"], 0)
        self.assertEqual(self.checkpoint.read_bytes(), before)
        for key in "ABC":
            self.assert_refresh(self.plan(delta, cap=1), key)
        self.assertEqual(self.plan(delta, cap=1)["task_count"], 0)
        state = json.loads(self.checkpoint.read_text())
        for key in "ABC":
            self.assertEqual(state["observations"][key]["value"], {"v": 2})
            self.assertEqual([r["value"] for r in state["recent_revisions"][key]], [{"v": 1}])
        self.assertEqual(len(worker.load_candidate_queue(self.queue)["items"]), 3)

    def test_backpressure_preserves_pending_changes_and_older_queue(self):
        self.plan([sample("A", 1), sample("B", 1)])
        self.plan([sample("A", 2)])
        before = self.checkpoint.read_bytes(), self.queue.read_bytes()
        with patch.object(worker, "CANDIDATE_QUEUE_CAP", 1):
            with self.assertRaisesRegex(ValueError, "backlog"):
                self.plan([sample("B", 2)])
        self.assertEqual((self.checkpoint.read_bytes(), self.queue.read_bytes()), before)
        self.assert_refresh(self.plan([sample("B", 2)]), "B")

    def test_detector_write_failure_reuses_the_already_saved_task(self):
        self.plan([sample("A", 1)])
        delta = [sample("A", 2)]
        with patch.object(KnowledgeChangeDetector, "_save", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.plan(delta)
        self.assertTrue(self.queue.exists())
        self.assert_refresh(self.plan(delta), "A")
        self.assertEqual(len(worker.load_candidate_queue(self.queue)["items"]), 1)

    def test_stopped_entry_point_leaves_no_state(self):
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "1"}):
            result = worker.run_once([sample("A", 1)], sandbox_root=self.root)
        self.assertEqual(result["state"], "HOLD_AUTOMATION_STOPPED")
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
