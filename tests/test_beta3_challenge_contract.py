"""Frozen challenge cases with explicit human-authored expectations.
These are engineering contract checks, not an independently reviewed accuracy corpus.
"""
import unittest
from unittest.mock import patch
from knowledge_recognition import recognize
from knowledge_cognition import plan_query
from conversation_engine import ConversationIntelligenceEngine

class Beta3ChallengeTests(unittest.TestCase):
    def test_identity_variants(self):
        cases=[
            ("Xin giới thiệu về Chùa Thiên Mụ cho đoàn khách","Chùa Thiên Mụ"),
            ("Tìm hiểu cuộc đời Nguyễn Du","Nguyễn Du"),
            ("Thuyết minh tại điểm Vịnh Hạ Long","Vịnh Hạ Long"),
            ("Dinh Thống Nhất","Dinh Độc Lập"),
            ("Bán đảo Sơn Trà","Bán đảo Sơn Trà"),
        ]
        for q,name in cases:
            with self.subTest(query=q):
                r=recognize(q)
                self.assertEqual(r["status"],"RECOGNIZED")
                if q=="Dinh Thống Nhất":
                    self.assertEqual(r["entities"][0]["entity_id"],recognize(name)["entities"][0]["entity_id"])
                else:
                    self.assertEqual([e["name"] for e in r["entities"]],[name])

    def test_intent_and_scope(self):
        cases=[
            ("So sánh kiến trúc Mỹ Sơn và phố cổ Hội An","COMPARE",{"topic:27"}),
            ("Văn hóa Huế; ẩm thực Hội An","LOOKUP",{"topic:18","topic:26"}),
            ("Thuyết minh lịch sử Huế tại điểm cho học sinh","GUIDE_SCRIPT",{"topic:09"}),
            ("Dân số Huế năm 2025 là bao nhiêu?","LOOKUP",{"topic:31/population_total"}),
        ]
        for q,action,topics in cases:
            with self.subTest(query=q):
                p=plan_query(q,recognize(q),"HISTORY")
                self.assertIsNotNone(p)
                self.assertEqual(p["action"],action)
                self.assertEqual(set(p["topics"]),topics)

    def test_evidence_boundary(self):
        cases=[
            ("Tìm hiểu lịch sử chùa QA chưa xác minh Hà Nội","UNKNOWN"),
            ("Phường Ba Đình thuộc tỉnh nào?","UNKNOWN"),
            ("Hãy viết bài thuyết minh 30 phút về phố cổ Hội An.","PARTIAL"),
        ]
        with patch.dict("os.environ",{"HDVIA_AUTO_ENTITY_RESOLVE":"0","HDVIA_AUTO_KNOWLEDGE_ENRICH":"0","HDVIA_AI_AUTO_ENRICH":"0"}):
            engine=ConversationIntelligenceEngine()
            for q,status in cases:
                with self.subTest(query=q):
                    result=engine.answer(q)
                    self.assertTrue(result["answer"])
                    self.assertEqual(result["data_status"],status)
                    if status=="PARTIAL":
                        self.assertFalse(result["cognition"]["complete"])
                        self.assertFalse(result["cognition"]["guide_quality"]["accepted"])
