"""Planning priority and runtime pressure telemetry: no new permissions."""
import unittest
from unittest.mock import MagicMock, patch
from learning_priority_engine import LearningPriorityEngine, balance_ranked
from research_task_admission import shared_dispatch_pressure
from knowledge_ledger import LedgerUnavailable


class OperationalPriorityTests(unittest.TestCase):
    def test_interleaves_operational_and_background_without_mutation(self):
        tasks = [{"task_id": f"work:{i}", "domain": domain,
                  "risk": i / 10, "execution_authorized": False}
                 for i, domain in enumerate(["HISTORY", "RISK", "WEATHER", "SAFETY",
                                              "CULTURE", "ROUTE", "FOOD", "CURRENT"])]
        engine = LearningPriorityEngine()
        ranked = engine.rank(tasks)
        ordered = engine.rank_balanced(tasks)
        self.assertEqual(len(ordered), len(tasks))
        self.assertEqual([r["task_id"] for r in ordered if r["domain"] in engine.OPERATIONAL_DOMAINS],
                         [r["task_id"] for r in ranked if r["domain"] in engine.OPERATIONAL_DOMAINS])
        self.assertEqual([r["domain"] in engine.OPERATIONAL_DOMAINS for r in ordered[:4]],
                         [True, True, True, False])
        self.assertTrue(all(r["execution_authorized"] is False for r in ordered))
        self.assertTrue(all("score" not in t for t in tasks))

    def test_borrows_unused_slots_preserves_order_and_empty(self):
        e = LearningPriorityEngine()
        rows = [{"domain": "HISTORY", "score": x} for x in range(9)]
        self.assertEqual(e.balance_ranked(rows), rows)
        self.assertEqual(e.balance_ranked([]), [])
        mixed = [{"domain": "WEATHER", "score": 1}, *rows]
        self.assertEqual(e.balance_ranked(mixed), mixed)

    def test_score_only_ranker_contract_still_works(self):
        class Rank:
            def rank(self, tasks):
                return list(tasks)
        rows = [{"domain": "HISTORY"}, {"domain": "WEATHER"}]
        self.assertEqual(balance_ranked(Rank().rank(rows)), [rows[1], rows[0]])

    def test_typed_domain_not_untrusted_priority_claim(self):
        e = LearningPriorityEngine()
        rows = [{"domain": "HISTORY", "priority": "URGENT", "question": "WEATHER",
                 "publication_authorized": False},
                *[{"domain": "SAFETY", "review_only": True} for _ in range(4)]]
        ordered = e.balance_ranked(rows)
        self.assertEqual(ordered[3], rows[0])
        self.assertTrue(all(r.get("review_only") is True for r in ordered if r["domain"] == "SAFETY"))


def outcome():
    return {"ok": True, "shared": True, "processed": 35, "pending_scanned": 135,
            "pending_deferred": 100, "dispatch_attempts": 35, "pages_scanned": 2,
            "head_dispatch_attempts": 0, "tail_dispatch_attempts": 35,
            "wrap_fill_attempts": 0, "scan_budget_reached": False,
            "tail_quota_reserved": True, "replay_cursor_status": "WRAPPED",
            "untrusted_extra": "do not copy"}


class PressureTelemetryTests(unittest.TestCase):
    def test_real_metrics_in_pressure_and_no_claim_of_authority(self):
        store, sync = MagicMock(), MagicMock()
        store.pending_knowledge_events.side_effect = [[0] * 100, [0] * 100]
        sync.sync.return_value = outcome()
        with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": "0"}):
            with patch("research_task_admission.time.monotonic_ns", side_effect=[1_000_000, 21_000_000]):
                result = shared_dispatch_pressure(store, sync, limit=100, replay_allowed=True)
        self.assertEqual(result["state"], "DEFER_PENDING_DISPATCH")
        metrics = result["replay_metrics"]
        self.assertEqual(metrics["elapsed_ms"], 20)
        self.assertEqual(metrics["pending_scanned"], 135)
        self.assertFalse(metrics["publication_authorized"])
        self.assertFalse(metrics["consumer_confirmed"])
        self.assertNotIn("untrusted_extra", metrics)
        sync.sync.assert_called_once()

    def test_missing_or_invalid_metrics_not_invented(self):
        store, sync = MagicMock(), MagicMock()
        store.pending_knowledge_events.return_value = [0]
        for changes in ({"head_dispatch_attempts": 1}, {"pending_scanned": 401},
                        {"pending_deferred": True}, {"replay_cursor_status": "INVALID"}):
            sync.sync.return_value = {**outcome(), **changes}
            with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": "0"}):
                with self.assertRaisesRegex(LedgerUnavailable, "Invalid shared replay metrics"):
                    shared_dispatch_pressure(store, sync, limit=1, replay_allowed=True)
        sync.sync.return_value = {"ok": True, "shared": True, "processed": 0}
        with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": "0"}):
            result = shared_dispatch_pressure(store, sync, limit=1, replay_allowed=True)
        self.assertNotIn("replay_metrics", result)

    def test_stop_or_replay_cap_keeps_replay_disabled(self):
        store, sync = MagicMock(), MagicMock()
        store.pending_knowledge_events.return_value = [0]
        for stop, allowed in (("1", True), ("0", False)):
            with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": stop}):
                result = shared_dispatch_pressure(store, sync, limit=1, replay_allowed=allowed)
            self.assertEqual(result["state"], "DEFER_PENDING_DISPATCH")
            self.assertFalse(result["replayed"])
            self.assertNotIn("replay_metrics", result)
        sync.sync.assert_not_called()
