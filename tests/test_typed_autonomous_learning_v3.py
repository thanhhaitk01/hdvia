import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from autonomous_learning_loop import plan_typed_gaps
from research_brain import ResearchBrain
from internet_acquisition_pipeline import run

class TypedLearningTests(unittest.TestCase):
    def setUp(self):
        self.ledger=Mock()
        self.ledger.get.return_value=None
        self.orch=SimpleNamespace(research=ResearchBrain(),completion_ledger=self.ledger)
        self.e={"entity_id":"qa:one","name":"Địa danh QA","recognition_status":"CATALOG","topics":["topic:09","topic:18"]}
        self.now=datetime(2026,12,6,tzinfo=timezone.utc)

    def test_exact_topic_gaps_only_and_review_required(self):
        claim={"entity_id":"qa:one","topic_id":"topic:09","status":"VERIFIED","value":"QA","sources":["https://example.invalid/qa"],"provenance":[{"source":"QA"}]}
        tasks,report=plan_typed_gaps(self.orch,cap=2,entities=[self.e],claims=[claim],now=self.now)
        self.assertEqual(report["eligible_gaps"],1)
        self.assertEqual(len(tasks),1)
        self.assertEqual(tasks[0]["topic_id"],"topic:18")
        self.assertTrue(tasks[0]["typed_research_review_required"])
        self.assertEqual(tasks[0]["entity_id"],"qa:one")

    def test_pending_identity_and_recent_attempt_skipped(self):
        self.ledger.get.return_value={"status":"OPEN","observed_at":self.now.isoformat()}
        pending={**self.e,"entity_id":"qa:two","recognition_status":"PENDING_OFFICIAL_RECONCILIATION"}
        tasks,report=plan_typed_gaps(self.orch,cap=2,entities=[self.e,pending],claims=[],now=self.now)
        self.assertEqual(tasks,[])
        self.assertEqual(report["cooldown"],2)

    def test_cap_and_one_per_entity(self):
        other={**self.e,"entity_id":"qa:two","name":"Địa danh QA 2"}
        tasks,report=plan_typed_gaps(self.orch,cap=2,entities=[self.e,other],claims=[],now=self.now)
        self.assertEqual(len(tasks),2)
        self.assertEqual(len({t["entity_id"] for t in tasks}),2)
        self.assertEqual(report["eligible_gaps"],4)

    def test_even_verified_typed_candidate_cannot_publish(self):
        collector=Mock()
        collector.collect.return_value={"sources":[],"observations":[{"source":"QA","value":"QA"}]}
        validator=Mock()
        validator.validate_observations.return_value={}
        evidence=Mock()
        evidence.assess.return_value={"status":"VERIFIED","selected":{"value":"QA"}}
        promoter=Mock()
        result=run({"entity_id":"qa:one","domain":"HISTORY","typed_research_review_required":True},collector,validator,evidence,promoter)
        promoter.promote.assert_not_called()
        self.assertEqual(result["state"],"CANDIDATE_REVIEW")

if __name__=="__main__":
    unittest.main()
