import unittest,json
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime,timedelta,timezone
from knowledge_lifecycle_policy import classify
from knowledge_change_detector import KnowledgeChangeDetector
from research_brain import ResearchBrain

class KnowledgeLifecycleTests(unittest.TestCase):
    def test_kind_by_requested_fact_not_subject(self):
        cases=[("HISTORY","Lịch sử Hội An","DURABLE_KNOWLEDGE"),
               ("WEATHER","Thời tiết Hội An","LIVE_OBSERVATION"),
               ("PRICE","Giá vé Hội An","VERSIONED_FACT"),
               ("SERVICE","Dịch vụ Hội An","VERSIONED_FACT"),
               ("FESTIVAL","Nguồn gốc lễ hội","DURABLE_KNOWLEDGE"),
               ("FESTIVAL","Chương trình lễ hội năm 2027","VERSIONED_FACT"),
               ("MEDIA","Ảnh Hội An","IDENTITY_VERIFIED_MEDIA")]
        for domain,q,expected in cases:
            with self.subTest(domain=domain,q=q):
                self.assertEqual(classify(domain,q)["kind"],expected)
                self.assertFalse(classify(domain,q)["may_auto_publish"])
    def test_replay_does_not_refresh_and_change_keeps_revision(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"state.json"
            detector=KnowledgeChangeDetector(path)
            checked=(datetime.now(timezone.utc)-timedelta(days=3)).isoformat()
            detector.observe("qa:price",100,observed_at=checked,retained=True)
            replay=detector.observe("qa:price",100,retained=True)
            self.assertEqual(replay["observed_at"],checked)
            self.assertEqual(detector.classify(replay,max_age_hours=24),"STALE")
            change=detector.observe("qa:price",120,retained=True)
            self.assertIsNone(change["observed_at"])
            self.assertEqual(detector.classify(change),"MATERIAL_CHANGE")
            self.assertEqual(json.loads(path.read_text())["recent_revisions"]["qa:price"][0]["value"],100)
    def test_planner_uses_policy_without_granting_permission(self):
        task,=ResearchBrain().plan([{"entity_id":"qa:place","entity":"Điểm mẫu","domain":"PRICE","question":"Giá vé"}])
        self.assertEqual(task["knowledge_lifecycle"]["kind"],"VERSIONED_FACT")
        self.assertFalse(task["curator_approved_for_publication"])
        self.assertEqual(classify("HISTORY","Thông tin mới nhất về Hội An")["kind"],"MIXED_OR_UNRESOLVED")

if __name__=="__main__":
    unittest.main()
