import base64
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from qa import checkpoint_transition as transition
from qa.preview_unified_cycle import pending_independent_review
from qa.preview_security_gate import monitored_research, require_clearance
from research_task_admission import research_stopped
from research_completion_ledger import ResearchCompletionLedger


class TransitionTest(unittest.TestCase):
    def setUp(self):
        self.sha = "b" * 40
        self.old = {transition.HANDOFF_KEY: {
            "revision": 1, "payload": {
                "target_sha": transition.LEGACY_SHA, "cursor": "gap:retained",
                "executed_tasks": 2, "learning_handoff": {
                    "target_sha": transition.LEGACY_SHA,
                    "review_identities": [{"task_id": "retained"}],
                },
            },
        }, transition.REVIEW_KEY: {
            "revision": 1, "payload": {"target_sha": transition.LEGACY_SHA, "rows": []},
        }}
        self.rows = deepcopy(self.old)
        self.interrupt = False
        self.approved = "c" * 64

    def current(self, key):
        return self.rows.get(key)

    @contextmanager
    def checkpoint_transition_transaction(self, key):
        self.pending = {}
        yield self
        self.rows.update(self.pending)

    def stage(self, key, payload, revision):
        if self.interrupt and key == transition.TRANSITION_KEY:
            raise RuntimeError("interrupted")
        self.pending[key] = {"revision": revision + 1, "payload": payload}

    def payload_digest(self, key, revision):
        assert revision == 1
        return transition.LEGACY_PAYLOAD_DIGESTS[key]

    def test_interruption_and_retry_preserve_original_and_require_fresh_review(self):
        with patch.object(transition, "transition_inventory", return_value=self.approved):
            with self.assertRaisesRegex(ValueError, "inventory approval"):
                transition.apply_carryover(self, None, candidate_sha=self.sha,
                                           approved_inventory="d"*64)
            self.assertEqual(self.rows, self.old)
            self.interrupt = True
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                transition.apply_carryover(self, None, candidate_sha=self.sha,
                                           approved_inventory=self.approved)
            self.assertEqual(self.rows, self.old)
            self.interrupt = False
            original=transition.apply_carryover(self, None, candidate_sha=self.sha,
                                               approved_inventory=self.approved)
            self.assertEqual(transition.apply_carryover(self, None, candidate_sha=self.sha,
                                                       approved_inventory=self.approved), original)
            self.assertFalse(self.pending)
            with self.assertRaisesRegex(ValueError, "already recorded"):
                transition.apply_carryover(self, None, candidate_sha=self.sha,
                                           approved_inventory="d"*64)
        handoff = self.current(transition.HANDOFF_KEY)
        review = self.current(transition.REVIEW_KEY)
        self.assertEqual(review, self.old[transition.REVIEW_KEY])
        self.assertEqual(handoff["payload"]["cursor"], "gap:retained")
        self.assertEqual(handoff["payload"]["executed_tasks"], 0)
        self.assertTrue(transition.permits_fresh_review(self, handoff, review))
        handoff["payload"]["cursor"] = "changed"
        self.assertFalse(transition.permits_fresh_review(self, handoff, review))

    def test_lost_ack_confirms_retained_inventory_instead_of_marker_alone(self):
        with patch.object(transition, "transition_inventory",
                          side_effect=[self.approved, "d" * 64]) as inventory:
            marker = transition.apply_carryover(self, None, candidate_sha=self.sha,
                                                approved_inventory=self.approved)
            with self.assertRaisesRegex(ValueError, "Retained transition inventory changed"):
                transition.apply_carryover(self, None, candidate_sha=self.sha,
                                           approved_inventory=self.approved)
        self.assertEqual(inventory.call_args.kwargs, {"historical_catalog_revision": 1})
        self.assertEqual(self.current(transition.TRANSITION_KEY)["payload"], marker)
        self.assertEqual(self.current(transition.HANDOFF_KEY)["revision"], 2)
        self.assertEqual(self.current(transition.REVIEW_KEY), self.old[transition.REVIEW_KEY])


class MonitorTest(unittest.TestCase):
    def test_authentication_freshness_run_binding_and_latched_hold(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            private = root / "private.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519",
                            "-out", private], check=True)
            env = {
                "HDVIA_QA_MONITOR_PUBLIC_KEY": subprocess.check_output(
                    ["openssl", "pkey", "-in", private, "-pubout"], text=True),
                "GITHUB_RUN_ID": "12", "GITHUB_RUN_ATTEMPT": "1",
            }
            sha = "a" * 40
            receipt = {"target_sha": sha, "issued_at": 1000, "run_id": "12",
                       "run_attempt": "1", "signals": [], "stopped": False,
                       "security_state": {"revision": 0, "latched_components": []}}

            def sign():
                raw = json.dumps(receipt)
                path = root / "receipt"
                path.write_text(raw, encoding="utf8")
                sig = subprocess.check_output(
                    ["openssl", "pkeyutl", "-sign", "-inkey", private, "-rawin", "-in", path])
                env.update(HDVIA_QA_MONITOR_RECEIPT=raw,
                           HDVIA_QA_MONITOR_SIGNATURE=base64.b64encode(sig).decode())

            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                require_clearance(env, sha, now=1000)
            sign()
            require_clearance(env, sha, now=1000)
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                require_clearance(env, sha, now=1301)
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                require_clearance({**env, "GITHUB_RUN_ATTEMPT": "2"}, sha, now=1000)
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                require_clearance({**env, "HDVIA_QA_MONITOR_RECEIPT": "{}"}, sha, now=1000)
            receipt["signals"] = [{"signal_id": "alert", "component": "AUTH",
                                   "kind": "UNAUTHORIZED_ACCESS_ALERT", "observed_at": 1000,
                                   "monitor_id": "independent"}]
            sign()
            with self.assertRaisesRegex(RuntimeError, "active hold"):
                require_clearance(env, sha, now=1000)
            receipt["signals"] = []
            receipt["security_state"] = {"revision": 1, "latched_components": ["WORKER"]}
            sign()
            with self.assertRaisesRegex(RuntimeError, "active hold"):
                require_clearance(env, sha, now=1000)
            with patch("qa.preview_security_gate.time.time", return_value=1000):
                receipt["security_state"] = {"revision": 0, "latched_components": []}
                sign()
                with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": "1"}), monitored_research(env, sha):
                    self.assertTrue(research_stopped())
                with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": "0"}):
                    with monitored_research(env, sha):
                        self.assertFalse(research_stopped())
                        receipt["stopped"] = True
                        sign()
                        self.assertTrue(research_stopped())
                        receipt["stopped"] = False
                        sign()
                        self.assertTrue(research_stopped())
                    self.assertFalse(research_stopped())


class AttemptTest(unittest.TestCase):
    def test_attempt_limit_uses_retained_count(self):
        with patch.dict("os.environ", {"HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            ledger = ResearchCompletionLedger(Path("."))
        ledger._shared = Mock()
        key = "research-attempt:test"
        ledger._shared.current.return_value = {"revision": 3, "payload": {
            "attempt_key": key, "attempt_number": 3, "status": "STARTED_NOT_COMPLETED",
            "started_at": "2025-01-01T00:00:00Z",
        }}
        with patch.object(ledger, "attempt_key", return_value=key):
            self.assertFalse(ledger.begin_shared_attempt({}, max_attempts=3))
            ledger._shared.append.assert_not_called()
            ledger._shared.current.return_value["revision"] = 2
            ledger._shared.current.return_value["payload"]["attempt_number"] = 2
            ledger._shared.append.return_value = "COMMITTED"
            self.assertTrue(ledger.begin_shared_attempt({}, max_attempts=3))
            self.assertEqual(ledger._shared.append.call_args.kwargs["expected_revision"], 2)
            self.assertEqual(ledger._shared.append.call_args.args[1]["attempt_number"], 3)

class ResumeTest(unittest.TestCase):
    def test_pending_checkpoint_routes_to_review_without_replaying_execution(self):
        sha = "b" * 40
        checkpoint = {"revision": 2, "payload": {
            "target_sha": sha, "handoff_revision": 2,
            "state": "CYCLE_REVIEW_REQUIRED", "executed_tasks": 2,
        }}
        store = Mock()
        store.current.return_value = {"payload": {"target_sha": "a" * 40, "handoff_revision": 1}}
        receipt = pending_independent_review(store, checkpoint, sha)
        self.assertTrue(receipt["resumed_review"])
        self.assertEqual(receipt["executed_tasks"], 0)
        self.assertEqual(checkpoint["payload"]["executed_tasks"], 2)
        store.current.return_value = {"payload": {"target_sha": sha, "handoff_revision": 2}}
        self.assertIsNone(pending_independent_review(store, checkpoint, sha))

    def test_invalid_pending_checkpoint_stops(self):
        store = Mock()
        store.current.return_value = None
        with self.assertRaisesRegex(RuntimeError, "Invalid pending independent review"):
            pending_independent_review(store, {"revision": 2, "payload": {}}, "b" * 40)
