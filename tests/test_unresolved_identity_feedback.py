"""Unresolved place identities must not seed research about one candidate."""
import os
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from cognitive_control import attach
from continuous_learning_worker import run_once
from conversation_engine import ConversationIntelligenceEngine
from intelligence_orchestrator import IntelligenceOrchestrator
from research_brain import ResearchBrain
from selfqa_feedback_loop import offline


class IdentityFeedbackTests(unittest.TestCase):
    def test_regional_context_requires_clarification_before_feedback(self):
        query = "Giá trị văn hóa, phong tục và nghề truyền thống tại Quảng Ngãi là gì?"
        url = "https://example.invalid/regional"
        rows = [{"entity": "Tỉnh Quảng Ngãi", "entity_id": "adm:51", "topic_id": "topic:18",
                 "knowledge_id": "qa:regional", "revision": 1, "domain": "CULTURE",
                 "value": "Dữ kiện mẫu cấp tỉnh.", "status": "VERIFIED",
                 "publication_authorized": True, "publication_status": "APPROVED_FOR_PUBLICATION",
                 "sources": [url], "provenance": [{"source": "QA", "url": url, "locator": "P1"}]}]
        with offline(), TemporaryDirectory() as tmp, patch.dict(os.environ, {
                "HDVIA_AUTOMATION_STOP": "1", "HDVIA_TASK_CHECKPOINT_BACKEND": "file",
                "HDVIA_PRODUCTION_LEDGER_READ": "0"}), \
             patch("conversation_engine.exact_place_claims", return_value=[]), \
             patch("conversation_engine._published_cognition_enabled", return_value=True), \
             patch("conversation_engine.shared_knowledge_authority", return_value=True), \
             patch("knowledge_cognition.shared_knowledge_authority", return_value=True), \
             patch("knowledge_cognition.load_typed_claims", return_value=rows), \
             patch("knowledge_layer.load_typed_claims", return_value=rows):
            result = ConversationIntelligenceEngine().answer(query, allow_inline_research=False)
            self.assertEqual(result["scope_resolution"]["state"], "UNRESOLVED_IDENTITY")
            self.assertEqual(result["data_status"], "REFERENCE")
            original = deepcopy(result)
            orchestrator = IntelligenceOrchestrator(tmp)
            final = orchestrator.finalize_user_answer(
                {}, query, result["intent"], result["intents"], result["subjects"],
                result, retain_feedback=True)
            self.assertEqual(result, original)
            self.assertFalse(orchestrator.memory.data["tasks"])
        audit = final["cognitive_control"]
        self.assertTrue(audit["identity_scope_unresolved"])
        self.assertEqual(audit["metacognition"]["state"], "SCOPE_UNCERTAIN")
        self.assertEqual(audit["next_action"], "RESOLVE_SCOPE")
        self.assertEqual(audit["problem_structure"]["tasks"], [])
        self.assertEqual(audit["problem_structure"]["review_order"], [])
        self.assertEqual(audit["quality_review"]["review_actions"], ["REVIEW_SCOPE"])
        self.assertEqual(audit["typed_review"]["learning_candidate_count"], 0)
        feedback = audit["research_feedback"]
        self.assertEqual(feedback["state"], "NO_EXACT_RESEARCH_SCOPE")
        self.assertEqual(feedback["candidate_count"], 0)
        self.assertEqual(feedback["retained_count"], 0)
        self.assertFalse(feedback["execution_authorized"])
        self.assertNotIn("candidate_entity_ids", str(audit))

    def test_either_unresolved_signal_blocks_research_before_catalog_lookup(self):
        typed = {"action": "LOOKUP", "matrix": [
            {"entity_id": "qa:local", "topic_id": "topic:18", "state": "MISSING"}]}
        flag = {"identity_scope_unresolved": True}
        with patch("knowledge_recognition.build_index", return_value=({}, None)) as lookup:
            for evidence, audit in (({**typed, **flag}, {}), (typed, flag)):
                self.assertEqual(ResearchBrain().answer_gap_questions(evidence, audit, []), [])
            lookup.assert_not_called()

    def test_resolved_lookup_still_schedules_review_only(self):
        place = {"entity_id": "qa:local", "name": "Bến Mẫu", "recognition_status": "CATALOG"}
        typed = {"action": "LOOKUP", "identity_scope_unresolved": False, "matrix": [
            {"entity_id": "qa:local", "topic_id": "topic:18", "state": "MISSING"}]}
        index = {False: {"bến mẫu": {"qa:local": place}}}
        with patch("knowledge_recognition.build_index", return_value=(index, None)):
            task, = ResearchBrain().answer_gap_questions(typed, {}, [place])
        self.assertEqual(task["entity_id"], "qa:local")
        self.assertTrue(task["review_only"])
        self.assertFalse(task["execution_authorized"])
        self.assertFalse(task["publication_authorized"])

    def test_untyped_clarification_precedes_coverage_and_advisory_review(self):
        place = {"entity_id": "qa:local", "name": "Bến Mẫu"}
        result = {"answer": "Hỏi về tỉnh hay điểm đến?", "data_status": "VERIFIED",
                  "subjects": [place], "scope_resolution": {"state": "UNRESOLVED_IDENTITY"},
                  "knowledge_evidence": [{"entity_id": "qa:local", "subject": place["name"],
                      "claim_key": "CULTURE", "fact": "Dữ kiện mẫu.",
                      "source": "QA", "status": "VERIFIED"}]}
        gateway = Mock()
        with patch.dict(os.environ, {"VERCEL_ENV": "preview", "HDVIA_COGNITIVE_PREVIEW": "1",
                        "HDVIA_COGNITIVE_BUDGET_APPROVED": "1", "HDVIA_COGNITIVE_PROVIDER": "qa"}):
            for intents in ([], ["HISTORY"]):
                audit = attach({}, "Bến Mẫu?", "CULTURE", intents, [place], result,
                               gateway=gateway)["cognitive_control"]
                self.assertEqual(audit["status"], "NEEDS_REVIEW")
                self.assertEqual(audit["next_action"], "RESOLVE_SCOPE")
                self.assertEqual(audit["quality_review"]["next_action"], "REVIEW_SCOPE")
                self.assertEqual(audit["provider_calls"], 0)
            gateway.ask_cognitive.assert_not_called()

    def test_worker_holds_only_ambiguous_records_before_gap_and_refresh(self):
        ambiguous = {"query": "Hỏi về Bến Mẫu hay tỉnh Bến Mẫu?", "intent": "CULTURE",
                     "data_status": "REFERENCE", "entity_id": "qa:ambiguous",
                     "scope_resolution": {"state": "UNRESOLVED_IDENTITY"},
                     "knowledge_key": "qa:wrong-observation", "knowledge_value": "qa:wrong-value"}
        resolved = {"query": "Lịch sử của Bến Mẫu?", "intent": "HISTORY",
                    "entity": "Bến Mẫu", "entity_id": "qa:known", "data_status": "UNKNOWN",
                    "scope_resolution": {"state": "EXPLICIT_REVIEWED_LOCALITY_ONLY"},
                    "review_only": True, "execution_authorized": False, "publication_authorized": False}
        records = [ambiguous, resolved]
        # The isolated worker uses a disposable file queue and no sockets.
        with offline(), TemporaryDirectory() as tmp, patch.dict(os.environ, {
                "HDVIA_AUTOMATION_STOP": "1", "HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            self.assertEqual(run_once(records, sandbox_root=tmp)["state"], "HOLD_AUTOMATION_STOPPED")
            with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0"}):
                cycle = run_once(records, sandbox_root=tmp)
                replay = run_once([ambiguous, {**ambiguous, "scope_resolution": None,
                                              "identity_scope_unresolved": True}], sandbox_root=tmp)
            self.assertEqual(cycle["task_count"], 1)
            self.assertEqual(cycle["changed_candidates"], 0)
            self.assertEqual(cycle["skipped_unresolved_identity_records"], 1)
            self.assertEqual(replay["task_count"], 0)
            self.assertEqual(replay["skipped_unresolved_identity_records"], 2)
            task, = cycle["tasks"]
            self.assertEqual(task["entity_id"], "qa:known")
            self.assertFalse(task["execution_authorized"])
            self.assertFalse(task["publication_authorized"])
            persisted = "".join(p.read_text(encoding="utf-8") for p in Path(tmp).rglob("*.json"))
            self.assertIn("qa:known", persisted)
            self.assertNotIn("qa:ambiguous", persisted)
            self.assertNotIn("qa:wrong-observation", persisted)
            self.assertNotIn(ambiguous["query"], persisted)
