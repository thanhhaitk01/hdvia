import unittest
from pathlib import Path
import self_qa_engine as qa


class LiveWarehouseSelfQATest(unittest.TestCase):
    def test_current_verified_knowledge_passes_strict_provenance_audit(self):
        path = qa.ROOT / "data" / "warehouse" / "validated_knowledge.jsonl"
        result = qa.audit_jsonl(path, qa.validate_knowledge, required=True, min_records=1)
        self.assertTrue(result["passed"], result)
        self.assertGreater(result["records"], 0)

    def test_current_research_memory_passes_strict_schema_audit(self):
        path = qa.ROOT / "data" / "warehouse" / "research_memory.jsonl"
        result = qa.audit_jsonl(path, qa.validate_research_memory, required=True, min_records=1)
        self.assertTrue(result["passed"], result)
        self.assertGreater(result["records"], 0)

    def test_report_exposes_warehouse_counts(self):
        report = qa.run()
        self.assertIn("verified_knowledge_records", report)
        self.assertIn("research_memory_records", report)


if __name__ == "__main__":
    unittest.main()
