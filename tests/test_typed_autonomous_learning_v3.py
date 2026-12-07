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

    def test_typed_followups_keep_review_gate_and_topic(self):
        from adaptive_research_engine import AdaptiveResearchEngine
        task={"entity_id":"qa:one","entity":"QA","domain":"HISTORY","topic_id":"topic:09","typed_research_review_required":True}
        followups=AdaptiveResearchEngine().followups(task,{"status":"CONFLICT"})
        planned=ResearchBrain().plan(followups)
        self.assertTrue(planned)
        self.assertTrue(all(t["topic_id"]=="topic:09" and t["typed_research_review_required"] for t in planned))

    def test_typed_retry_refresh_after_24_hours(self):
        import tempfile
        from datetime import timedelta
        from unittest.mock import patch
        from research_completion_ledger import ResearchCompletionLedger
        with tempfile.TemporaryDirectory() as tmp:
            ledger=ResearchCompletionLedger(tmp)
            task={"entity_id":"qa:one","domain":"HISTORY","question":"QA","topic_id":"topic:09","typed_research_review_required":True}
            outcome={"decision":"RESEARCH_AGAIN"}
            evidence={"status":"CONFLICT"}
            with patch("research_completion_ledger.datetime") as clock:
                clock.fromisoformat.side_effect=datetime.fromisoformat
                clock.now.return_value=self.now
                first=ledger.mark(task,outcome,evidence)
                clock.now.return_value=self.now+timedelta(hours=1)
                self.assertTrue(ledger.mark(task,outcome,evidence)["idempotent"])
                clock.now.return_value=self.now+timedelta(hours=25)
                later=ledger.mark(task,outcome,evidence)
            self.assertNotEqual(first["record_id"],later["record_id"])
            self.assertEqual(ResearchCompletionLedger(tmp).get(task)["observed_at"],later["observed_at"])

    def test_typed_candidate_evidence_preserves_topic_and_source(self):
        import tempfile,json
        from research_evidence_ledger import ResearchEvidenceLedger
        with tempfile.TemporaryDirectory() as tmp:
            ledger=ResearchEvidenceLedger(tmp)
            task={"entity_id":"qa:one","domain":"HISTORY","question":"QA","topic_id":"topic:09","typed_research_review_required":True}
            observation={"source":"QA","value":"QA","source_url":"https://example.invalid/a"}
            ledger.record(task,[observation,{**observation,"source_url":"https://example.invalid/b"}])
            rows=[json.loads(line) for line in ledger.path.read_text().splitlines()]
            self.assertEqual(len(rows),2)
            self.assertTrue(all(r["topic_id"]=="topic:09" and r["review_required"] and r["publication_status"]=="NOT_PUBLISHED" for r in rows))

    def test_typed_review_completion_is_not_ordinary_completion(self):
        import tempfile
        from research_completion_ledger import ResearchCompletionLedger
        with tempfile.TemporaryDirectory() as tmp:
            ledger=ResearchCompletionLedger(tmp)
            task={"entity_id":"qa:one","domain":"HISTORY","question":"QA","typed_research_review_required":True}
            ledger.mark(task,{"decision":"DONE"},{"status":"VERIFIED"})
            self.assertFalse(ledger.is_completed(task))
            ledger.mark(task,{"decision":"DONE"},{"status":"CANDIDATE_REVIEW"})
            self.assertTrue(ledger.is_completed(task))

    def test_deep_learning_exact_facet_and_same_cap(self):
        entity={"entity_id":"qa:culture","name":"Văn hóa QA","entity_type":"ARCHAEOLOGICAL_CULTURE",
                "recognition_status":"NAME_REFERENCE","topics":["topic:09"]}
        parent={"entity_id":"qa:culture","topic_id":"topic:09","status":"VERIFIED","value":"QA",
                "sources":["https://example.invalid/a"],"provenance":[{"source":"QA"}]}
        tasks,report=plan_typed_gaps(self.orch,cap=1,entities=[entity],claims=[parent],
                                     now=self.now,include_deep=True)
        self.assertEqual(len(tasks),1)
        self.assertEqual(tasks[0]["topic_id"],"topic:09/archaeological_cultures")
        self.assertTrue(tasks[0]["typed_research_review_required"])
        self.assertEqual(report["deep_scheduled"],1)
        disabled,_=plan_typed_gaps(self.orch,cap=1,entities=[entity],claims=[parent],now=self.now)
        self.assertEqual(disabled,[])

    def test_deep_learning_does_not_expand_unmatched_entity_types(self):
        entity={"entity_id":"qa:unknown","name":"QA","entity_type":"PROVINCE",
                "recognition_status":"CATALOG","topics":["topic:34"]}
        tasks,report=plan_typed_gaps(self.orch,cap=20,entities=[entity],claims=[],
                                     now=self.now,include_deep=True)
        self.assertEqual(tasks,[])
        self.assertEqual(report["deep_scheduled"],0)

    def test_deep_learning_prior_review_blocks_duplicate(self):
        entity={"entity_id":"qa:culture","name":"Văn hóa QA","entity_type":"ARCHAEOLOGICAL_CULTURE",
                "recognition_status":"NAME_REFERENCE","topics":["topic:09"]}
        self.ledger.get.return_value={"status":"COMPLETED","evidence_status":"CANDIDATE_REVIEW"}
        tasks,report=plan_typed_gaps(self.orch,cap=2,entities=[entity],claims=[],
                                     now=self.now,include_deep=True)
        self.assertEqual(tasks,[])
        self.assertEqual(report["scheduled"],0)

    def test_deep_followups_and_completion_do_not_collide(self):
        from adaptive_research_engine import AdaptiveResearchEngine
        from research_completion_ledger import ResearchCompletionLedger
        import tempfile
        common={"entity_id":"qa:one","entity":"QA","domain":"HISTORY",
                "typed_research_review_required":True}
        a={**common,"topic_id":"topic:11/capitals"}
        b={**common,"topic_id":"topic:11/institutions"}
        engine=AdaptiveResearchEngine()
        fa=ResearchBrain().plan(engine.followups(a,{"status":"CONFLICT"}))
        fb=ResearchBrain().plan(engine.followups(b,{"status":"CONFLICT"}))
        self.assertEqual(len(fa),3)
        self.assertEqual(len(fb),3)
        self.assertFalse({t["task_id"] for t in fa}&{t["task_id"] for t in fb})
        with tempfile.TemporaryDirectory() as tmp:
            ledger=ResearchCompletionLedger(tmp)
            ledger.mark(fa[0],{"decision":"DONE"},{"status":"CANDIDATE_REVIEW"})
            self.assertTrue(ledger.is_completed(fa[0]))
            self.assertFalse(ledger.is_completed(fb[0]))
            generic={**fa[0],"typed_research_review_required":False}
            generic.pop("question_id",None)
            self.assertFalse(ledger.is_completed(generic))
            ledger.mark(fb[0],{"decision":"DONE"},{"status":"CANDIDATE_REVIEW"})
            self.assertNotEqual(ledger.get(fa[0])["completion_id"],ledger.get(fb[0])["completion_id"])

    def test_legacy_typed_history_reused_only_for_matching_topic(self):
        from research_completion_ledger import ResearchCompletionLedger
        import tempfile,json
        with tempfile.TemporaryDirectory() as tmp:
            ledger=ResearchCompletionLedger(tmp)
            a={"entity_id":"qa:one","domain":"HISTORY","question":"QA",
               "topic_id":"topic:11/capitals","typed_research_review_required":True}
            b={**a,"topic_id":"topic:11/institutions"}
            record={"completion_id":ledger._completion_id(a,legacy=True),"record_id":"qa:old",
                    "status":"COMPLETED","decision":"DONE","evidence_status":"CANDIDATE_REVIEW",
                    "topic_id":a["topic_id"],"review_required":True}
            ledger.path.write_text(json.dumps(record)+"\\n",encoding="utf8")
            self.assertTrue(ledger.is_completed(a))
            self.assertFalse(ledger.is_completed(b))

if __name__=="__main__":
    unittest.main()
