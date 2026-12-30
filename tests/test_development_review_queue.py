"""Offline triage, using actual campaign plans/receipts and synthetic edge cases."""
import gzip
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import campaign_rollover_worker as worker
import development_review_queue as review
from campaign_rollover import step, valid_step
from test_campaign_rollover import p, rows, SHA, gap

A, B = sorted(review.CODES - {"UNMAPPED"})[:2]


def fresh(snapshot="c"*64):
    return dict(worker.empty_state(), scope_sha=SHA, snapshot=snapshot)


def add(s, i, bit=0, result="GAP", code=A, split="development"):
    c = {"family": "%064x" % i, "case_id": "%064x" % (10000 + i*24 + bit),
         "bit": bit, "province_code": code, "split": split}
    case = dict(c, canonical=bit == 0, countable=result != "ERROR",
                development_result=result, domain="private text")
    r = dict(sha=SHA, snapshot_sha256=s["snapshot"], cases=[case])
    q = review.prepare_review(s, [c], r)
    if case["countable"]:
        worker.record(s, c)
    s["development_review"] = q
    worker.validate_state(s)
    return c


class ReviewQueueTests(TestCase):
    def test_campaign_receipt_join_and_offline_cli(self):
        plan = p()
        wanted = [next(c for c in plan["cases"] if c["split"] == k)
                  for k in ("acceptance", "development")]
        ids = [c["case_id"] for c in wanted]
        s = fresh(plan["snapshot_sha256"])
        r = step(sha=SHA, expected_sha=SHA, approved_rows=rows(), enabled=lambda: True,
                 answer=gap, snapshot=s["snapshot"], case_ids=ids)
        self.assertTrue(valid_step(r, SHA, s["snapshot"], ids))
        s["development_review"] = review.prepare_review(s, wanted, r)
        for c in wanted:
            worker.record(s, c)
        self.assertTrue(valid_step(r, SHA, s["snapshot"], ids))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"checkpoint.gz"
            path.write_bytes(gzip.compress(json.dumps(s).encode()))
            output = subprocess.check_output([sys.executable, "-B", review.__file__, str(path)], text=True)
        self.assertIn(ids[1], output)
        self.assertNotIn(ids[0], output)
        self.assertNotIn(wanted[0]["family"], output)
        self.assertEqual(json.loads(output)["families_retained"], 1)
        for field, value in (("split", "development"), ("case_id", ids[1]), ("canonical", False)):
            modified = deepcopy(r)
            modified["cases"][0][field] = value
            with self.assertRaises(ValueError):
                review.prepare_review(s, wanted, modified)

    def test_variants_replay_and_priority(self):
        s = fresh()
        add(s, 1, 1)
        add(s, 1, 1)
        add(s, 1, 0)
        add(s, 2)
        add(s, 3, code=B)
        top = add(s, 4, 5, "UNMATCHED_VERIFIED")
        add(s, 4, 0, "PARTIAL")
        add(s, 5, result="PASS")
        add(s, 6, result="ERROR")
        add(s, 7, result=None, split="acceptance")
        summary = review.review_summary(s)
        self.assertEqual((summary["families_retained"], summary["variants_retained"]), (4, 6))
        self.assertEqual([int(item["family"], 16) for item in summary["priorities"]], [4, 1, 3, 2])
        self.assertEqual(summary["priorities"][0]["case_id"], top["case_id"])
        self.assertEqual(summary["priorities"][0]["route"], "CHECK_EVIDENCE_MATCH")
        self.assertNotIn("private text", json.dumps(s["development_review"]))
        self.assertEqual(review.review_summary(s, 0)["priorities"], [])
        with self.assertRaises(ValueError):
            add(s, 1, 1, "PARTIAL")

    def test_sample_stable_across_order_and_resume(self):
        with patch.object(review, "MAX_FAMILIES", 2):
            one, two = fresh(), fresh()
            for i in (4, 1, 2, 3):
                add(one, i, 2)
            for i in (3, 2, 1, 4):
                add(two, i, 2)
            a = review.review_summary(json.loads(json.dumps(one)))
            self.assertEqual(a, review.review_summary(two))
            self.assertTrue(a["truncated"])
            self.assertEqual(a["by_route"], {"COMPARE_VARIANT_TO_BASE": 2})

    def test_reject_corrupt_or_wrong_scope_and_accept_legacy(self):
        s = fresh()
        worker.validate_state(s)
        self.assertFalse(review.review_summary(s)["available"])
        family = add(s, 1)["family"]
        for bad in ({"GAP": 2}, {"GAP": True}, {"GAP": 1 << 24}, {"PARTIAL": 1},
                    {"raw": "sensitive"}, {"province_code": "bogus"}, {"case_id": "bad"}):
            state = deepcopy(s)
            state["development_review"]["families"][family].update(bad)
            with self.assertRaises(ValueError):
                worker.validate_state(state)
        for bad in ({"snapshot": "f"*64}, {"scope_sha": "d"*40}, {"development_review": None}):
            with self.assertRaises(ValueError):
                worker.validate_state({**s, **bad})
