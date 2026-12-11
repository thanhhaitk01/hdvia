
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
