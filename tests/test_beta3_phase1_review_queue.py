import unittest
from scripts.build_beta3_question_review_queue import build, report, TARGETS
from scripts.beta3_review_acceptance import acceptance_report

class Beta3Phase1Tests(unittest.TestCase):
    def test_queue_unique_and_unreviewed(self):
        bank=build()
        summary=report(bank)
        self.assertEqual(summary["total"],10000)
        self.assertEqual(summary["unique_case_ids"],10000)
        self.assertEqual(summary["unique_normalized_questions"],10000)
        self.assertEqual({g:r["generated"] for g,r in summary["groups"].items()},TARGETS)
        self.assertTrue(all(r["review_status"]=="UNREVIEWED" and r["expected"] is None and not r["eligible_for_accuracy"] for r in bank))
        self.assertIsNone(acceptance_report(bank,[],[])["accuracy"])

    def test_unreviewed_outcome_cannot_count(self):
        queue=[{"case_id":"qa:1","group":"knowledge"}]
        with self.assertRaises(ValueError):
            acceptance_report(queue,[],[{"case_id":"qa:1","outcome":"PASS","review_revision":1}])

    def test_frozen_review_and_abstentions(self):
        queue=[{"case_id":"qa:1","group":"knowledge"},{"case_id":"qa:2","group":"knowledge"}]
        def review(cid):
            return {"case_id":cid,"status":"APPROVED","reviewer":"QA fixture only","reviewed_at":"2026-12-06",
                    "expected":{"value":"synthetic fixture"},"evidence":["fixture:only"],"origin":"INDEPENDENT_REVIEW","revision":1}
        reviews=[review(r["case_id"]) for r in queue]
        results=[{"case_id":"qa:1","outcome":"PASS","review_revision":1},{"case_id":"qa:2","outcome":"ABSTAIN","review_revision":1}]
        score=acceptance_report(queue,reviews,results)
        self.assertEqual(score["accuracy"],.5)
        self.assertEqual(score["groups"]["knowledge"]["abstained"],1)
        with self.assertRaises(ValueError):
            acceptance_report(queue,reviews,[{**results[0],"review_revision":2}])
