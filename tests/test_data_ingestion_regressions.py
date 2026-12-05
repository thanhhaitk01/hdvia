from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import self_qa_engine
from smart_knowledge_acquisition import _mapping, _provider_rows


class ProviderPayloadNormalizationTests(unittest.TestCase):
    def test_mapping_unwraps_nested_list(self):
        self.assertEqual(_mapping([[[{"ok": True, "data": {"value": 7}}]]]), {
            "ok": True, "data": {"value": 7}
        })

    def test_provider_rows_unwraps_nested_provider_envelopes(self):
        payload = [[{"data": {"results": [{"latitude": 16.05, "longitude": 108.2}]}}]]
        rows = _provider_rows(payload, "results", ("latitude", "longitude"))
        self.assertEqual(rows, [{"latitude": 16.05, "longitude": 108.2}])


class ResearchMemoryAuditTests(unittest.TestCase):
    def _temp_jsonl(self, rows):
        temp_dir = tempfile.TemporaryDirectory(dir=self_qa_engine.ROOT / "data")
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / "research_memory.jsonl"
        path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
        return path

    def test_legacy_240_record_without_entity_is_valid(self):
        row = {
            "memory_id": "rm:legacy-1",
            "question": "Lịch sử hình thành địa danh này là gì?",
            "domain": "HISTORY",
            "decision": "RESEARCH_AGAIN",
            "source_stats": {"source_count": 1, "source_families": 1, "status": "CANDIDATE"},
            "version": "2.4.0",
        }
        result = self_qa_engine.audit_research_memory(self._temp_jsonl([row]))
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["failed_records"], 0)

    def test_current_repository_research_memory_passes_legacy_aware_audit(self):
        path = self_qa_engine.ROOT / "data" / "warehouse" / "research_memory.jsonl"
        result = self_qa_engine.audit_research_memory(path)
        self.assertTrue(result["exists"], result)
        self.assertEqual(result["records"], 36, result)
        self.assertTrue(result["passed"], result)

    def test_invalid_source_stats_is_rejected(self):
        row = {
            "memory_id": "rm:bad-1",
            "question": "Câu hỏi",
            "entity": "Đà Nẵng",
            "domain": "HISTORY",
            "decision": "RESEARCH_AGAIN",
            "source_stats": [],
        }
        result = self_qa_engine.audit_research_memory(self._temp_jsonl([row]))
        self.assertFalse(result["passed"])
        self.assertEqual(result["failed_records"], 1)

    def test_duplicate_id_only_fails_when_content_conflicts(self):
        row = {"memory_id": "rm:same", "question": "A"}
        identical = self_qa_engine.audit_unique_ids(self._temp_jsonl([row, row]), "memory_id")
        conflicting = self_qa_engine.audit_unique_ids(
            self._temp_jsonl([row, {"memory_id": "rm:same", "question": "B"}]),
            "memory_id",
        )
        self.assertTrue(identical["passed"], identical)
        self.assertFalse(conflicting["passed"], conflicting)


if __name__ == "__main__":
    unittest.main()
