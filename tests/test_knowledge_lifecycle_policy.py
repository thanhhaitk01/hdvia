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
    def test_bare_craft_facet_is_distinct_from_current_economy(self):
        import re
        from province_data import PROVINCES_CURRENT
        for p in PROVINCES_CURRENT:
            for name in (p["name"],re.sub(r"^(?:Tỉnh|Thành phố)\s+","",p["name"])):
                for prefix in ("Làng nghề","Nghề truyền thống"):
                    q=prefix+" "+name+"?"
                    with self.subTest(q=q):
                        self.assertEqual(classify("ECONOMY",q)["kind"],"DURABLE_KNOWLEDGE")
                        self.assertFalse(classify("ECONOMY",q)["may_auto_publish"])
        for q in ("Làng nghề Tuyên Quang hiện nay","Làng nghề Đồng Nai còn hoạt động",
                  "Doanh thu làng nghề Ninh Bình","Làng nghề Ninh Bình và giá vé",
                  "Kinh tế Vĩnh Long","Làng nghề Hội An","Làng nghề Hà Giang",
                  "Làng nghề Tuyên Quang và Hà Giang"):
            self.assertEqual(classify("ECONOMY",q)["kind"],"VERSIONED_FACT")
            self.assertIsNotNone(classify("ECONOMY",q)["review_interval_hours"])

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

    def test_query_contract_has_separate_lifecycles(self):
        from conversation_engine import ConversationIntelligenceEngine
        engine=ConversationIntelligenceEngine()
        contract=engine._query_contract("Lịch sử và giá vé hiện tại của Hội An","HISTORY",[{"name":"Hội An"}])
        parts=contract["knowledge_lifecycle"]["components"]
        self.assertEqual(parts["history"]["kind"],"DURABLE_KNOWLEDGE")
        self.assertEqual(parts["price"]["kind"],"VERSIONED_FACT")
        self.assertNotIn("current",parts)
    def test_completed_live_and_service_tasks_expire(self):
        from research_completion_ledger import ResearchCompletionLedger
        with TemporaryDirectory() as tmp:
            ledger=ResearchCompletionLedger(Path(tmp))
            for domain,question in (("WEATHER","Dự báo"),("SERVICE","Dịch vụ"),("SAFETY","Cảnh báo")):
                task={"entity_id":"qa:p","entity":"Điểm mẫu","domain":domain,"question":question}
                ledger.mark(task,{"decision":"DONE"},{"status":"CANDIDATE_REVIEW"})
                ledger.get(task)["observed_at"]=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
                self.assertFalse(ledger.is_completed(task))
    def test_replay_never_inherits_another_source_clock(self):
        with TemporaryDirectory() as tmp:
            d=KnowledgeChangeDetector(Path(tmp)/"state.json")
            checked=datetime.now(timezone.utc).isoformat()
            d.observe("qa:p",100,source="a",observed_at=checked,retained=True)
            r=d.observe("qa:p",100,source="b",retained=True)
            self.assertIsNone(r["observed_at"])

if __name__=="__main__":
    unittest.main()
