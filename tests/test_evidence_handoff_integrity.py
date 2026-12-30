"""Offline reconciliation across evidence, typed review and research feedback."""
from copy import deepcopy
import tempfile
import unittest
from unittest.mock import patch
from cognitive_evidence_bridge import typed_review
from intelligence_orchestrator import IntelligenceOrchestrator
from knowledge_sync_engine import confirm_cognition_selection
from knowledge_recognition import normalize


PLACE = dict(name="Điểm Lam", entity_id="qa:lam", entity_type="DESTINATION", recognition_status="CATALOG")


def sample():
    evidence = dict(entity_id="qa:lam", claim_key="topic:09", claim_slot="event",
                    status="VERIFIED", source="HDVIA Verified Knowledge Warehouse",
                    source_urls=["https://example.invalid/test"], claim_ids=["qa:one"],
                    claim_revisions=[{"knowledge_id":"qa:one", "revision":2}],
                    fact="Dữ kiện giả lập.", event_year=1951)
    scope = dict(entity_id="qa:lam", topic_id="topic:09", status="AVAILABLE", fact_count=1)
    return dict(data_status="VERIFIED", subjects=[PLACE], answer="Dữ kiện giả lập.",
                knowledge_evidence=[evidence],
                cognition=dict(action="LOOKUP", complete=True, fulfilled=1, total=1,
                               coverage=[scope], requested_year="1951"))


class HandoffTests(unittest.TestCase):
    def held(self, value):
        result = typed_review(value)
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertEqual(result["matrix"][0]["state"], "SOURCE_UNCONFIRMED")
        self.assertFalse(result["learning_candidates"][0]["publication_authorized"])

    def test_revision_must_match_every_unique_id_exactly(self):
        ref = dict(knowledge_id="qa:one", revision=2)
        for broken in ([], None, [None], [ref,ref], [dict(ref,knowledge_id="other")],
                       [dict(ref,revision=True)], [dict(ref,revision=0)], [dict(ref,revision=2.0)],
                       [dict(ref,revision=2**31)], [dict(ref,knowledge_id=[])]):
            with self.subTest(ref=broken):
                value=sample()
                value["knowledge_evidence"][0]["claim_revisions"]=broken
                self.held(value)

    def test_replayed_fact_and_mixed_versions_do_not_multiply_evidence(self):
        for mode in ("replayed", "versions", "same_claim_twice"):
            with self.subTest(mode=mode):
                value=sample()
                first=value["knowledge_evidence"][0]
                if mode=="same_claim_twice":
                    first["claim_ids"] *= 2
                else:
                    other=deepcopy(first)
                    if mode=="versions":
                        other["claim_revisions"][0]["revision"]=1
                        other["fact"]="Đoạn trích thứ hai."
                    value["knowledge_evidence"].append(other)
                    value["cognition"]["coverage"][0]["fact_count"]=2
                self.held(value)

    def test_historical_scope_does_not_use_another_year_or_bool(self):
        for year in (1949, None, True, "1951"):
            with self.subTest(year=year):
                value=sample()
                value["knowledge_evidence"][0]["event_year"]=year
                self.held(value)

    def test_preserve_valid_multiple_sources_legacy_omission_and_measurement_year(self):
        value=sample()
        e=value["knowledge_evidence"][0]
        e["claim_ids"].append("qa:two")
        e["claim_revisions"].insert(0,dict(knowledge_id="qa:two",revision=3))
        self.assertEqual(typed_review(value)["status"],"TRACEABLE_SCOPE")
        del e["claim_revisions"]
        self.assertEqual(typed_review(value)["status"],"TRACEABLE_SCOPE")
        e["claim_key"]=value["cognition"]["coverage"][0]["topic_id"]="topic:31/population_total"
        e["event_year"]=None
        self.assertEqual(typed_review(value)["status"],"TRACEABLE_SCOPE")

    def test_bad_year_reaches_review_plan_without_grant_or_mutation(self):
        value=sample()
        value["knowledge_evidence"][0]["event_year"]=1949
        before=deepcopy(value)
        with tempfile.TemporaryDirectory() as root, patch("knowledge_recognition.build_index",
             return_value=({False:{normalize(PLACE["name"]):{"qa:lam":PLACE}}},None)):
            orch=IntelligenceOrchestrator(root)
            final=orch.finalize_user_answer({},"Lịch sử Điểm Lam năm 1951","HISTORY",[],[PLACE],value)
            audit=final["cognitive_control"]
            self.assertEqual(audit["coverage_unknown"],["history"])
            self.assertEqual(audit["research_feedback"]["candidate_count"],1)
            self.assertFalse(audit["research_feedback"]["execution_authorized"])
            self.assertFalse(audit["research_feedback"]["retained_count"])
            self.assertFalse(orch.memory.data["tasks"])
        self.assertEqual(value,before)

    def test_bad_selection_metadata_refused_before_any_shared_io(self):
        import os
        with patch.dict(os.environ, HDVIA_TASK_CHECKPOINT_BACKEND="postgres"):
            for refs in ([None], [dict(knowledge_id="qa:one",revision=True)],
                         [dict(knowledge_id="qa:one",revision=2)]*2):
                with self.subTest(refs=refs):
                    self.assertFalse(confirm_cognition_selection("qa:lam","topic:09",
                        dict(claim_ids=["qa:one"],claim_revisions=refs)))

    def test_matching_dispatch_id_with_wrong_body_stops_file_checkpoint(self):
        import json
        from knowledge_sync_engine import KnowledgeSyncEngine
        from knowledge_event_bus import KnowledgeEventBus
        with patch.dict("os.environ",HDVIA_TASK_CHECKPOINT_BACKEND="file"), tempfile.TemporaryDirectory() as root:
            bus, sync=KnowledgeEventBus(root), KnowledgeSyncEngine(root)
            bus.publish("KNOWLEDGE_UPDATED",dict(knowledge_id="qa:one", revision=1))
            with patch.object(sync,"_atomic_write",side_effect=OSError("simulated crash")):
                with self.assertRaises(OSError):
                    sync.sync()
            path=sync.state.with_name("downstream_propagation_receipts.jsonl")
            good=path.read_bytes()
            path.write_text(json.dumps({**json.loads(good),"revision":True})+"\n")
            with self.assertRaisesRegex(ValueError,"Conflicting propagation receipt"):
                sync.sync()
            self.assertFalse(sync.state.exists())
            path.write_bytes(good)
            self.assertEqual(sync.sync()["processed"],1)
            self.assertEqual(path.read_bytes(),good)
            self.assertEqual(sync.sync()["processed"],0)

    def test_selection_cannot_move_another_tasks_quality_state(self):
        from knowledge_event_bus import KnowledgeEventBus
        from research_result_evaluator import ResearchResultEvaluator
        from research_completion_ledger import ResearchCompletionLedger
        task=dict(entity_id="qa:lam", topic_id="topic:09", domain="HISTORY", question="Lịch sử Điểm Lam", event_year=1951)
        url="https://example.invalid/test"
        claim=dict(task, knowledge_id="qa:one", revision=1, value="Dữ kiện mẫu.", status="VERIFIED",
                   sources=[url], provenance=[dict(source="Synthetic",url=url,locator="P1")])
        receipt=dict(status="SELECTED_FOR_SYNTHESIS",entity_id="qa:lam",topic_id="topic:09",
                     knowledge_id="qa:one",revision=1,consumer_confirmed=True,complete_traceable_scope=True,
                     dispatch_event_id=KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED",claim))
        evidence=dict(status="VERIFIED")
        def evaluate(current, selection):
            return ResearchResultEvaluator().evaluate(current,evidence,[],pipeline={
                "promotion":dict(promoted=True,record=claim),"sync":dict(ok=True),"consumer_check":selection})
        self.assertEqual(evaluate(task,receipt)["quality_state"],"WAITING_FULL_ANSWER_RETEST")
        self.assertEqual(evaluate(task,dict(receipt,complete_traceable_scope=False))["quality_state"],
                         "WAITING_REMAINING_SCOPE")
        for change in (dict(knowledge_id="other"),dict(revision=2),dict(revision=True),dict(entity_id="other"),
                       dict(topic_id="topic:10"),dict(dispatch_event_id="evt:wrong")):
            with self.subTest(change=change):
                result=evaluate(task,dict(receipt,**change))
                self.assertEqual(result["quality_state"],"WAITING_ACTUAL_ANSWER_RETEST")
                self.assertFalse(result["consumer_check"]["consumer_confirmed"])
                self.assertFalse(result["quality_gap_closed"])
        different=dict(task,event_year=1949)
        result=evaluate(different,receipt)
        with patch.dict("os.environ",HDVIA_TASK_CHECKPOINT_BACKEND="file"), tempfile.TemporaryDirectory() as root:
            ledger=ResearchCompletionLedger(root)
            ledger.mark(different,result,evidence)
            saved=ledger.get(different)
            self.assertEqual(saved["consumer_check"],dict(status="HOLD_CONSUMER_SCOPE",consumer_confirmed=False))
            self.assertIsNone(ledger.get(task))

    def test_shared_replay_conflicting_receipt_cannot_acknowledge_dispatch(self):
        from knowledge_ledger import LedgerUnavailable
        from knowledge_sync_engine import KnowledgeSyncEngine
        from knowledge_event_bus import KnowledgeEventBus
        from unittest.mock import Mock
        with patch.dict("os.environ",HDVIA_TASK_CHECKPOINT_BACKEND="file"), tempfile.TemporaryDirectory() as root:
            engine=KnowledgeSyncEngine(root)
            engine._shared=Mock()
            event=KnowledgeEventBus(root).publish("KNOWLEDGE_UPDATED",dict(knowledge_id="qa:id",revision=1))
            item=dict(task_key="knowledge-event:"+event["event_id"],payload=event)
            engine._shared.append.return_value="COMMITTED"
            self.assertEqual(engine._dispatch_shared_event(item),"COMMITTED")
            receipt=engine._shared.append.call_args.args[1]
            engine._shared.append.return_value="ALREADY_CURRENT"
            engine._shared.current.return_value=dict(revision=1,payload=receipt)
            self.assertEqual(engine._dispatch_shared_event(item),"ALREADY_DISPATCHED")
            for change in (dict(revision=True),dict(consumer_confirmed=True),dict(targets=["CONVERSATION"]),
                           dict(domain="FOOD"),dict(status="READY_FOR_DOWNSTREAM_CONSUMPTION")):
                with self.subTest(change=change):
                    engine._shared.current.return_value=dict(revision=1,payload=dict(receipt,**change))
                    with self.assertRaises(LedgerUnavailable):
                        engine._dispatch_shared_event(item)
