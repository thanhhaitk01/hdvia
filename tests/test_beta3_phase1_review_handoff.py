import tempfile
import unittest
from pathlib import Path
from scripts.beta3_phase1_review_handoff import export_batches,gate,digest,read_jsonl

class ReviewHandoffTests(unittest.TestCase):
    def setUp(self):
        self.queue=[{"case_id":"qa:1","question":"QA only","group":"knowledge"}]
        self.review={"case_id":"qa:1","question_digest":digest("QA only"),"status":"APPROVED",
                     "expected":{"value":"fixture"},"evidence":[{"url":"https://example.invalid/qa","locator":"fixture"}],
                     "reviewer":"synthetic fixture","reviewed_at":"2026-12-06","origin":"INDEPENDENT_REVIEW","revision":1}
        self.outcome={"case_id":"qa:1","review_digest":digest(self.review),"review_revision":1,
                      "outcome":"PASS","evaluator":"fixture evaluator","answer_digest":digest("fixture")}

    def test_export_blank_and_blocked(self):
        with tempfile.TemporaryDirectory() as path:
            m=export_batches(self.queue,path,200)
            self.assertEqual(m["total"],1)
            self.assertEqual(m["approved"],0)
            row=read_jsonl(Path(path)/"review-001.jsonl")[0]
            self.assertEqual(row["status"],"UNREVIEWED")
            self.assertIsNone(row["expected"])
        self.assertEqual(gate(self.queue,[],[])["status"],"BLOCKED_PENDING_REVIEW_OR_SCORING")

    def test_gate_requires_unchanged_question_and_review(self):
        self.assertEqual(gate(self.queue,[self.review],[self.outcome])["status"],"READY_FOR_HUMAN_ACCEPTANCE_DECISION")
        self.assertFalse(gate(self.queue,[self.review],[self.outcome])["phase_locked"])
        with self.assertRaises(ValueError):
            gate([{**self.queue[0],"question":"changed"}],[self.review],[self.outcome])
        with self.assertRaises(ValueError):
            gate(self.queue,[{**self.review,"expected":"changed"}],[self.outcome])

    def test_gate_rejects_unreviewed_and_unsourced(self):
        with self.assertRaises(ValueError):
            gate(self.queue,[],[self.outcome])
        with self.assertRaises(ValueError):
            gate(self.queue,[{**self.review,"evidence":[{"url":"https://example.invalid"}]}],[])
