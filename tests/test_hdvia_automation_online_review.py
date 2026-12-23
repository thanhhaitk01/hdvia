import unittest
from unittest.mock import patch

from online_learning_review import CASES, review, valid_receipt


class OnlineReviewTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.rows = [{"knowledge_id": c[1], "revision": 1,
                      "publication_authorized": True,
                      "publication_status": "APPROVED_FOR_PUBLICATION",
                      "value": "reviewed fact"} for c in CASES]

    def run_review(self, rows, answer, **kwargs):
        params = dict(sha=self.sha, expected_sha=self.sha, approved_rows=rows,
                      answer=answer, enabled=lambda: True, limit=4)
        params.update(kwargs)
        with patch("knowledge_claims.has_public_evidence", return_value=True), patch(
                "learning_recheck.traceable", side_effect=lambda result, row: result.get("trace") is True):
            return review(**params)

    def test_real_result_classified_without_payload_export(self):
        answers = iter([{"ok": True, "answer": "reviewed fact", "trace": True},
                        {"ok": True, "answer": "missing detail"},
                        {"ok": True, "answer": "reviewed fact"},
                        {"ok": False, "answer": "private-payload"}])
        result = self.run_review(self.rows, lambda _: next(answers))
        self.assertTrue(valid_receipt(result, self.sha, 4))
        self.assertEqual([x["state"] for x in result["cases"]],
                         ["PASS_VERIFIED","RETRIEVAL_GAP","EVIDENCE_GAP","ENGINE_ERROR"])
        self.assertNotIn("private-payload", str(result))
        self.assertNotIn("reviewed fact", str(result))
        self.assertFalse(result["release_authorized"])

    def test_unapproved_and_missing_held(self):
        result = self.run_review([], lambda _: {"ok": True, "answer": "draft"})
        self.assertTrue(all(x["state"] == "MISSING_REVIEWED_CLAIM" for x in result["cases"]))
        self.assertTrue(valid_receipt(result,self.sha,4))

    def test_stop_and_version_prevent_execution(self):
        def forbidden(_):
            self.fail("answer should not execute")
        for overrides in ({"expected_sha": "b"*40}, {"enabled": lambda: False}, {"limit": 5}):
            self.assertFalse(self.run_review(self.rows, forbidden, **overrides)["ok"])
        state = {"enabled": True}
        def stop(_):
            state["enabled"] = False
            return {"ok": True, "answer": "reviewed fact"}
        result = self.run_review(self.rows, stop, enabled=lambda: state["enabled"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["evaluated"], 0)

    def test_receipt_requires_exact_inventory_and_no_extra_content(self):
        result = self.run_review(self.rows, lambda _: {"ok": True, "answer": "reviewed fact","trace": True})
        self.assertTrue(valid_receipt(result,self.sha,4))
        result["cases"][0]["raw_answer"] = "not allowed"
        self.assertFalse(valid_receipt(result,self.sha,4))
