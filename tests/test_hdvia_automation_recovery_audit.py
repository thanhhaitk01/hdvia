import unittest
from unittest.mock import patch
from recovery_audit import compare, run


class Audit(unittest.TestCase):
    def test_transition_counts_and_privacy(self):
        keys = [("A", "HISTORY", f"private-{i}") for i in range(300)]
        old = {k:i%2 == 0 for i,k in enumerate(keys)}
        new = {k:i%4 < 2 for i,k in enumerate(keys)}
        report = compare(old, new)
        self.assertEqual(report["lost"], 75)
        self.assertEqual(report["gained"], 75)
        self.assertEqual(report["both_failed"], 75)
        self.assertNotIn("private-", str(report))
        self.assertFalse(report["release_authorized"])

    def test_incomparable(self):
        old = {("A","B",i):True for i in range(300)}
        with self.assertRaises(ValueError):
            compare(old, {})
        with self.assertRaises(ValueError):
            compare(old, {**old, ("A","B",0):1})

    def test_stop(self):
        with patch("recovery_audit.enabled", return_value=False), self.assertRaises(SystemExit):
            run([])

    def test_reference_transitions_no_payload(self):
        from recovery_audit import compare_references
        from self_qa_loop import UNESCO_INSCRIPTION_CASES
        from qa.release_reference_cases import CASES, TOUR_CASES
        def report():
            return {"cases":[{"case_id":k,"status":"PASS","observed_answer":"private-payload"} for k in UNESCO_INSCRIPTION_CASES],
                    "independent":{"cases":[{"case_id":k,"status":"PASS","observed":"private-payload"} for k in (*CASES, *TOUR_CASES)]}}
        base, trial = report(), report()
        base["cases"][0]["status"] = "EVIDENCE_GAP"
        trial["independent"]["cases"][0]["status"] = "FACT_MISMATCH"
        base["independent"]["cases"][1]["status"] = "INSUFFICIENT_DATA"
        trial["independent"]["cases"][1]["status"] = "EVIDENCE_GAP"
        result = compare_references(base, trial)
        self.assertEqual(result["packaged_passed"], 13)
        self.assertEqual(result["snapshot_passed"], 13)
        self.assertEqual(result["gained"], [base["cases"][0]["case_id"]])
        self.assertEqual(result["lost"], [trial["independent"]["cases"][0]["case_id"]])
        self.assertEqual(result["unresolved"], {
            trial["independent"]["cases"][0]["case_id"]: "FACT_MISMATCH",
            trial["independent"]["cases"][1]["case_id"]: "EVIDENCE_GAP",
        })
        self.assertNotIn("private-payload", str(result))
        self.assertFalse(result["release_authorized"])

    def test_reference_rejects_invalid_or_missing(self):
        from recovery_audit import compare_references
        from self_qa_loop import UNESCO_INSCRIPTION_CASES
        from qa.release_reference_cases import CASES, TOUR_CASES
        from copy import deepcopy
        base = {"cases":[{"case_id":k,"status":"PASS"} for k in UNESCO_INSCRIPTION_CASES],
                "independent":{"cases":[{"case_id":k,"status":"PASS"} for k in (*CASES, *TOUR_CASES)]}}
        for bad in ("missing", "duplicate", "unknown", "invalid-status", "wrong-group"):
            with self.subTest(bad=bad):
                trial = deepcopy(base)
                if bad == "missing":
                    trial["cases"].pop()
                elif bad == "duplicate":
                    trial["cases"][0] = trial["cases"][1]
                elif bad == "unknown":
                    trial["cases"][0]["case_id"] = "not-a-reference"
                elif bad == "invalid-status":
                    trial["cases"][0]["status"] = "UNKNOWN"
                else:
                    trial["cases"][0], trial["independent"]["cases"][0] = trial["independent"]["cases"][0], trial["cases"][0]
                with self.assertRaises(ValueError):
                    compare_references(base, trial)
