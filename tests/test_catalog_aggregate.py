"""Offline integration with the original 300 questions. Fake input only."""

import json
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from knowledge_layer import load_typed_claims, request_knowledge_diagnostic
import online_review_metrics as met
from online_catalog_review import cases, valid_page
from qa.live_selfqa_worker import run
from request_timing import timed_phase
from test_adaptive_training_engine import claim
from test_fixed_ledger_probe import scoped
from test_online_catalog_review import SHA, batch, valid_fixture


class AggregateTest(TestCase):
    def test_all_pages_with_original_evaluator(self):
        calls = []

        @timed_phase("untrusted_example")
        def empty_answer(_query):
            load_typed_claims()
            calls.append(1)
            return {
                "answer": "",
                "intent": "untrusted_example",
                "ok": False,
                "knowledge_input_diagnostics": request_knowledge_diagnostic(),
            }

        def remote(body):
            return batch(empty_answer, offset=body["offset"], snapshot=body["snapshot"])

        with scoped([claim(1, "fixture")]):
            data = run(SHA, remote, check=lambda *a, **kw: True)
        self.assertEqual(len(calls), len(cases()))
        self.assertEqual((len(calls), data["evaluated"], data["passed"]), (300, 300, 0))
        self.assertFalse(data["release_authorized"] or data["training_credit"])
        self.assertNotIn("untrusted_example", json.dumps(data))
        diag = data["diagnostics"]
        self.assertEqual(
            [diag[k + "_total"] for k in ("stable", "operational", "media")],
            [192, 88, 20],
        )
        self.assertEqual(diag["read1_evidence0_pass0"], 300)
        self.assertEqual(diag["fail_empty_answer"], 300)
        self.assertEqual(sum(diag["issue_" + k] for k in met.EVIDENCE), 300)

    def test_cross_counts_on_separate_evidence_paths(self):
        result = met.empty()
        for i in range(8):
            met.record(
                result,
                bool(i & 4),
                bool(i & 2),
                {
                    "ok": bool(i & 1),
                    "evidence_layer": "STABLE_KNOWLEDGE",
                    "failures": ["intent:untrusted_example"],
                    "quality_feedback": {"evidence_issue": "untrusted_example"},
                },
            )
        self.assertTrue(all(result[k] == 1 for k in met.CELLS))
        self.assertEqual(result["fail_intent"], 4)
        self.assertEqual(result["issue_other"], 8)
        self.assertNotIn("untrusted_example", json.dumps(result))

    def test_tamper_and_mixed_schemas_fail_closed(self):
        with scoped([claim(1, "fixture")]):
            page = batch(lambda q: {"answer": "", "ok": False})
        self.assertTrue(valid_page(page, SHA, 0, None))
        for key, val in (
            ("stable_passed", 1),
            ("raw", "not exported"),
            ("answer_ms", -1),
            ("grade_ms", 99999),
            ("media_total", True),
            ("issue_missing", None),
            ("fail_empty_answer", 0),
            ("read1_evidence1_pass1", 1),
        ):
            broken = deepcopy(page)
            broken["diagnostics"][key] = val
            self.assertFalse(valid_page(broken, SHA, 0, None))
        legacy = valid_fixture(20)
        legacy["snapshot_sha256"] = page["snapshot_sha256"]
        with self.assertRaisesRegex(ValueError, "Mixed"):
            run(
                SHA,
                lambda req: page if not req["offset"] else legacy,
                check=lambda *a, **kw: True,
            )

    def test_page_rejects_count_and_timing_inconsistency(self):
        with scoped([claim(1, "fixture")]):
            page = batch(lambda q: {"answer": "", "ok": False})
        for key in ("with_evidence", "passed"):
            self.assertFalse(valid_page({**page, key: 1}, SHA, 0, None))
        self.assertFalse(valid_page({**page, "diagnostics": False}, SHA, 0, None))
