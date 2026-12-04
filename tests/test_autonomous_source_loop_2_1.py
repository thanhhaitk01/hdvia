import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence_orchestrator import IntelligenceOrchestrator

class TestAutonomousSourceLoop21(unittest.TestCase):
    def test_research_is_executed_and_verified_into_memory(self):
        with tempfile.TemporaryDirectory() as td:
            orch = IntelligenceOrchestrator(Path(td))
            cycle = orch.build_cycle([{"entity_id":"e1","name":"Hội An","lat":15.88,"lon":108.33}], limit_per_entity=2, max_tasks=2)
            fake = {"ok":True,"version":"2.4.0","entity":"Hội An","question":cycle["research"]["tasks"][0]["question"],"domain":"HISTORY","sources":[{"source":"wikipedia","ok":True,"result":{}}],"observations":[{"claim_key":"Hội An|x","entity":"Hội An","question":"x","source":"wikipedia","value":"Lịch sử Hội An","confidence":0.92}],"source_registry":{}}
            with patch.object(orch.collector, "collect", return_value=fake):
                result = orch.execute_research_cycle(cycle, max_tasks=1, source_limit=2)
            self.assertEqual(result["executed_tasks"], 1)
            self.assertEqual(result["remembered_claims"], 1)
            self.assertEqual(result["verified_claims"], 0)
            self.assertGreater(result["next_research_tasks"], 0)
            memory = Path(td)/"data"/"warehouse"/"autonomous_learning_memory.json"
            self.assertTrue(memory.exists())
            self.assertTrue(json.loads(memory.read_text(encoding="utf-8"))["claims"])

    def test_committed_autonomous_learning_memory_is_preserved(self):
        memory = Path(__file__).resolve().parents[1] / "data" / "warehouse" / "autonomous_learning_memory.json"
        self.assertTrue(memory.exists(), "committed autonomous learning memory must not be dropped")
        data = json.loads(memory.read_text(encoding="utf-8"))
        self.assertTrue(data.get("claims"), "claim history must be preserved")
        self.assertTrue(data.get("tasks"), "research task history must be preserved")

if __name__ == "__main__":
    unittest.main()
