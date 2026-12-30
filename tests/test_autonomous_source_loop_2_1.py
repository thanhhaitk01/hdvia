import pytest
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intelligence_orchestrator import IntelligenceOrchestrator

class TestAutonomousSourceLoop21(unittest.TestCase):
    @pytest.mark.usefixtures("model_research_stop")
    def test_research_is_executed_and_verified_into_memory(self):
        with tempfile.TemporaryDirectory() as td:
            orch = IntelligenceOrchestrator(Path(td), runtime_root=Path(td))
            cycle = orch.build_cycle([{"entity_id":"qa-e1","name":"Điểm Mẫu A","lat":15.88,"lon":108.33}], limit_per_entity=2, max_tasks=2)
            task = cycle["research"]["tasks"][0]
            scope = {key: task[key] for key in ("entity", "entity_id", "question", "domain")}
            observation = {**scope, "claim_key": "qa-location", "source": "wikipedia",
                           "value": "Bản đồ giả lập đặt Điểm Mẫu A ở lối vào phía đông.", "confidence": 0.92}
            unrelated = {**observation, "question": "Lịch mở cửa của Điểm Mẫu A là gì?"}
            fake = {"ok": True, "version": "2.4.0", **scope, "source_registry": {},
                    "sources": [{"source": "wikipedia", "ok": True, "result": {}}],
                    "observations": [observation, unrelated]}
            with patch.object(orch.collector, "collect", return_value=fake):
                result = orch.execute_research_cycle(cycle, max_tasks=1, source_limit=2)
            self.assertEqual(result["executed_tasks"], 1)
            self.assertEqual(result["remembered_claims"], 1)
            self.assertEqual(result["verified_claims"], 0)
            fetch = result["collected"][0]["internet_pipeline"]["fetch"]
            self.assertEqual(fetch["rejected_observations"], [{"reason": "WRONG_SCOPE", "observation": unrelated}])
            self.assertGreater(result["next_research_tasks"], 0)
            memory = Path(td)/"data"/"warehouse"/"autonomous_learning_memory.json"
            self.assertTrue(memory.exists())
            self.assertTrue(json.loads(memory.read_text(encoding="utf-8"))["claims"])

if __name__ == "__main__":
    unittest.main()
