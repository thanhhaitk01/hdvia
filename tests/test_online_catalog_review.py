"""Exercise the actual public inventory without handing a ledger to CI."""
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from knowledge_layer import (load_typed_claims, observe_ledger_reads,
                             request_knowledge_diagnostic)
from online_catalog_review import MAX_CASES, cases, identity, review, valid_page
from qa.frozen_answer_scope import review_claims
from qa.live_selfqa_worker import run
from selfqa_catalog import catalog
from test_adaptive_training_engine import claim
from test_fixed_ledger_probe import scoped

SHA = "a" * 40
DIGEST = "b" * 64


def valid_fixture(offset=0):
    return dict(identity(SHA, offset, DIGEST), evaluated=20, ledger_reads=18,
                not_requested=2, with_evidence=10, passed=7)


def batch(answer, **opts):
    return review(**dict(dict(sha=SHA, expected_sha=SHA, approved_rows=load_typed_claims(),
                              answer=answer, enabled=lambda: True, offset=0,
                              limit=MAX_CASES, snapshot=None), **opts))


class LiveCatalogTests(TestCase):
    def test_real_public_inventory_and_reader_boundary(self):
        from self_qa_loop import evaluate_case
        row = claim(1, "fixture")
        requests, grades = [], []

        def answer(q):
            self.assertEqual(review_claims(), {})
            if requests:
                load_typed_claims()
            requests.append(q)
            return dict(ok=True, answer="private marker", intent="UNKNOWN",
                        knowledge_input_diagnostics=request_knowledge_diagnostic())

        def grade(q, d, r, **kwargs):
            self.assertEqual(review_claims(), {"fixture:1": row})
            grades.append((q, d))
            return evaluate_case(q, d, r, **kwargs)

        with scoped([row, claim(2, "other", approved=False)]) as reader:
            with patch("self_qa_loop.evaluate_case", side_effect=grade):
                page = batch(answer)
            self.assertEqual(review_claims(), {})
            self.assertEqual(page["ledger_reads"], 19)
            self.assertEqual(page["not_requested"], 1)  # Outer prefetch is not a case lookup.
            self.assertEqual(page["passed"], 0)
            self.assertTrue(valid_page(page, SHA, 0, None))
            self.assertNotIn("private", json.dumps(page))
            self.assertNotIn("fixture", json.dumps(page))
            self.assertEqual(requests, list(catalog()[:20]))
            self.assertEqual(grades, list(cases()[:20]))
            reader.assert_called_once()

    def test_hold_on_drift_or_incomplete_page(self):
        answer = Mock()
        with scoped([claim(1, "fixture")]):
            for opts in ({"expected_sha": "b" * 40}, {"limit": True}, {"limit": 1},
                         {"offset": False}, {"offset": 301}, {"offset": 5},
                         {"offset": 20}, {"snapshot": DIGEST},
                         {"offset": 20, "snapshot": DIGEST}, {"enabled": lambda: False}):
                self.assertFalse(batch(answer, **opts)["ok"])
            answer.assert_not_called()
            with patch("online_catalog_review.monotonic", side_effect=[0, 20]):
                answer.return_value = {"ok": True}
                self.assertEqual(batch(answer)["status"], "HOLD_TIME_BUDGET")
            with observe_ledger_reads() as watch:
                load_typed_claims()
            load_typed_claims()
            self.assertEqual(watch["lookups"], 1)
            def wrong_reader(_):
                load_typed_claims()
                return {"knowledge_input_diagnostics": {"state": "LEDGER_UNAVAILABLE"}}
            self.assertEqual(batch(wrong_reader)["status"], "HOLD_LEDGER_UNAVAILABLE")

    def test_cannot_publish_or_forward_answer_material(self):
        good = valid_fixture()
        self.assertTrue(valid_page(good, SHA, 0, None))
        for change in ({"evaluated": 19}, {"passed": True}, {"passed": 21},
                       {"ledger_reads": 1}, {"authority": "PACKAGED_FILE"},
                       {"training_credit": True}, {"publication_authorized": 0},
                       {"release_authorized": True}, {"answer": "private"},
                       {"offset": False}, {"catalog_sha": DIGEST}, {"sha": "b" * 40}):
            self.assertFalse(valid_page({**good, **change}, SHA, 0, None))
        self.assertFalse(valid_page(good, SHA, 20, DIGEST))

    def test_full_worker_exactly_once_and_stops_on_mismatch(self):
        check = Mock()
        calls = []
        def remote(body):
            calls.append(body)
            return valid_fixture(body["offset"])
        result = run(SHA, remote, check=check)
        self.assertEqual(check.call_count, 2)
        self.assertEqual([r["offset"] for r in calls], list(range(0, 300, 20)))
        self.assertEqual([r["snapshot"] for r in calls], [None] + [DIGEST] * 14)
        self.assertEqual(result["evaluated"], 300)
        self.assertEqual(result["passed"], 105)
        self.assertFalse(result["training_credit"])
        calls.clear()
        def changed(body):
            row = remote(body)
            if row["offset"] == 20:
                row["snapshot_sha256"] = "d" * 64
            return row
        with self.assertRaises(ValueError):
            run(SHA, changed, check=check)
        self.assertEqual(len(calls), 2)
        with self.assertRaises(ValueError):
            run(SHA, lambda body: valid_fixture(), check=check)
        with self.assertRaises(ValueError):
            run(SHA, remote, check=Mock(side_effect=[True, ValueError("version changed")]))
