
import pytest
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from selfqa_feedback_loop import offline
from source_reference_catalog import discovered_publisher_references
from memory_brain import MemoryBrain
from intelligence_orchestrator import IntelligenceOrchestrator


class SourceDiscoveryCycleTest(unittest.TestCase):
    def test_provider_metadata_is_host_only_and_held(self):
        results = [
            {"source": "openverse", "ok": True, "data": {"results": [
                {"foreign_landing_url": "https://museum.example.org/gallery?token=private",
                 "url": "https://unrelated.example.com/raw.jpg"}]}},
            {"source": "overpass_osm", "ok": True, "data": {"elements": [
                {"tags": {"tourism": "museum", "website": "https://heritage.example.org/a"}},
                {"tags": {"website": "https://not-tourism.example.org/a"}}]}},
            {"source": "wikipedia", "ok": True, "data": {"query": {"pages": {"1": {
                "extlinks": [{"*": "https://museum.example.org/other"},
                             {"*": "http://127.0.0.1/private"},
                             {"*": "https://user:secret@example.org/private"}]}}}}},
            {"source": "unknown", "ok": True, "data": {"results": [
                {"foreign_landing_url": "https://untrusted.example.org/a"}]}},
        ]
        with offline():
            refs = discovered_publisher_references(results)
        self.assertEqual({r["locator"] for r in refs}, {
            "https://museum.example.org/", "https://heritage.example.org/"})
        self.assertTrue(all(not r["claim_verified"] and not r["automatic_collection"]
                            and not r["publication_authorized"] for r in refs))
        with tempfile.TemporaryDirectory() as tmp:
            mem = MemoryBrain(Path(tmp))
            first = mem.remember_source_references(refs)
            again = MemoryBrain(Path(tmp)).remember_source_references(refs)
            self.assertEqual((first["new"], again["new"], again["total"]), (2, 0, 2))
            self.assertEqual(MemoryBrain(Path(tmp)).data["claims"], {})

    @pytest.mark.usefixtures("model_research_stop")
    def test_real_orchestrator_discovery_stays_outside_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, offline():
            orch = IntelligenceOrchestrator(Path(tmp))
            task = {"task_id": "r:review-fixture", "question_id": "q:fixture",
                    "entity_id": "dst:hoi-an", "entity": "Hội An",
                    "domain": "HISTORY", "question": "Lịch sử Hội An",
                    "publication_policy": "REVIEW_REQUIRED",
                    "curator_approved_for_publication": False}
            orch.collector.collect = Mock(return_value={
                "sources": [{"source": "wikipedia", "result": {"ok": True,
                    "data": {"query": {"pages": {"1": {"extlinks": [
                        {"*": "https://heritage.example.org/record?session=x"}]}}}}}}],
                "observations": []})
            report = orch.execute_research_cycle({"research": {"tasks": [task]}},
                                                 max_tasks=1, source_limit=1)
            self.assertEqual(orch.collector.collect.call_count, 1)
            self.assertEqual(report["source_discovery"]["new_references"], 1)
            self.assertEqual(report["source_discovery"]["additional_external_calls"], 0)
            self.assertEqual(report["verified_claims"], 0)
            self.assertEqual(report["promoted_claims"], 0)
            saved = MemoryBrain(Path(tmp)).data["source_references"]
            self.assertEqual(len(saved), 1)
            self.assertEqual(next(iter(saved.values()))["locator"], "https://heritage.example.org/")
            self.assertFalse((Path(tmp) / "data/warehouse/validated_knowledge.jsonl").exists())
            print("SOURCE_DISCOVERY_REAL_ORCHESTRATOR_REPLAY 1 held reference; no extra network or publication")


    def test_reloaded_exact_scope_and_bounded_review_queue(self):
        with tempfile.TemporaryDirectory() as tmp, offline():
            root = Path(tmp)
            task = {"entity_id": "dst:hoi-an", "domain": "HISTORY", "topic_id": "topic:09"}
            refs = discovered_publisher_references([{
                "source": "wikipedia", "ok": True, "data": {"query": {"pages": {"1": {
                    "extlinks": [{"*": "https://local-history.example.org/record"}]}}}}}])
            mem = MemoryBrain(root)
            first = mem.remember_source_references(refs, task=task)
            self.assertEqual(first["new_scope_links"], 1)
            reloaded = MemoryBrain(root)
            rid = first["reference_ids"][0]
            self.assertEqual(reloaded.reference_ids_for_task(task), [rid])
            for other in ({**task, "entity_id": "dst:hue"}, {**task, "domain": "CULTURE"},
                          {**task, "topic_id": "topic:12"}, {**task, "related_entity_id": "dst:hue"},
                          {**task, "identity_resolution_status": "HOLD_AMBIGUOUS"}):
                self.assertEqual(reloaded.reference_ids_for_task(other), [])
            stamp = reloaded.path.read_bytes()
            self.assertEqual(reloaded.remember_source_references(refs, task=task)["new_scope_links"], 0)
            self.assertEqual(reloaded.path.read_bytes(), stamp)
            queue = reloaded.source_review_queue([task], limit=500)
            self.assertIn(rid, [r["reference_id"] for r in queue["rows"] if r["task_relevance_hint"]])
            first_page = reloaded.source_review_queue([task], limit=1)
            second_page = reloaded.source_review_queue([task], limit=1,
                             exclude_ids=[first_page["rows"][0]["reference_id"]])
            self.assertNotEqual(first_page["rows"][0]["reference_id"], second_page["rows"][0]["reference_id"])
            self.assertTrue(all(not r["read_authorized"] and not r["publication_authorized"]
                                for r in queue["rows"]))
            self.assertEqual(reloaded.data["claims"], {})
            print("SOURCE_DISCOVERY_RESTART_SCOPE_REPLAY 1/1; held reference, no extra network")

