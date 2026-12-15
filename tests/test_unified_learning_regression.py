import unittest
from unittest.mock import patch
from knowledge_gap_engine import KnowledgeGapEngine
from knowledge_claims import has_public_evidence

class UnifiedLearningRegressionTests(unittest.TestCase):
    def test_reference_and_stale_answers_generate_domain_specific_gap(self):
        for state in ("REFERENCE","STALE","REVOKED","EXPIRED"):
            result=KnowledgeGapEngine().from_record({"query":"Lịch sử Huế","answer":"Thông tin tham khảo đủ dài.",
                "intent":"HISTORY","confidence":"MEDIUM","sources":["Danh mục"],"data_status":state})
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]["domain"],"HISTORY")
            self.assertIn("INCOMPLETE_OR_UNVERIFIED_ANSWER",result[0]["reason"])

    def test_approved_claim_must_be_effective(self):
        url="https://example.invalid/source"
        row={"knowledge_id":"qa:fact","entity_id":"qa:entity","topic_id":"topic:09","status":"VERIFIED",
            "publication_status":"APPROVED_FOR_PUBLICATION","sources":[url],
            "provenance":[{"url":url,"source":"QA","locator":"Mục mẫu"}]}
        self.assertTrue(has_public_evidence(row))
        for bound in ("9998-01-01","invalid","2020-01-01T12:00:00",123):
            self.assertFalse(has_public_evidence({**row,"valid_from":bound}))
        self.assertTrue(has_public_evidence({**row,"valid_from":"2000-01-01"}))

    def test_retained_review_reads_are_bounded_and_rotating(self):
        from qa.completed_research_answer_review import retained_pending
        saved=[{"identity":{"task_id":str(n)},"review":{"completion_id":str(n),
            "next_action":"RETEST_EXACT_PUBLISHED_ANSWER" if n<50 else "REVIEW_EXACT_CANDIDATE"}} for n in range(100)]
        class Ledger:
            def __init__(self): self.calls=[]
            def pending_quality_review(self,identity):
                n=identity["task_id"]
                self.calls.append(n)
                return {"completion_id":n}
        with patch("continuous_learning_worker.load_candidate_queue",return_value={"quality_review":saved}):
            a,b=Ledger(),Ledger()
            self.assertEqual(len(retained_pending(".",a,run_number=1)),48)
            self.assertEqual(len(retained_pending(".",b,run_number=2)),48)
            self.assertNotEqual(a.calls,b.calls)
            self.assertLessEqual(len(a.calls),48)
