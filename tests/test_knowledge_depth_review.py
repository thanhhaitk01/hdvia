import unittest,os
from unittest.mock import patch
from knowledge_cognition import plan_query
from knowledge_recognition import recognize
from conversation_engine import ConversationIntelligenceEngine
from qa.answer_depth_review import review

class KnowledgeDepthReviewTests(unittest.TestCase):
    def test_history_paraphrases_keep_same_typed_facet(self):
        for name in ("Đà Nẵng","Đà Lạt"):
            for q in (f"Lịch sử hình thành và các mốc quan trọng của {name} là gì?",
                      f"Các mốc hình thành và biến đổi quan trọng của {name} là gì?",
                      f"Cho biết những mốc hình thành của {name}"):
                plan=plan_query(q,recognize(q),"HISTORY")
                self.assertIsNotNone(plan,q)
                self.assertIn("topic:09",plan["topics"],q)
    def test_actual_paraphrases_reuse_reviewed_knowledge(self):
        with patch.dict(os.environ,{"VERCEL_ENV":"production","HDVIA_PUBLISHED_COGNITION":"1",
                        "HDVIA_AUTO_ENTITY_RESOLVE":"0","HDVIA_AUTO_KNOWLEDGE_ENRICH":"0",
                        "HDVIA_AI_AUTO_ENRICH":"0","HDVIA_BETA3_COGNITION_PREVIEW":"0"}):
            engine=ConversationIntelligenceEngine()
            for name in ("Đà Nẵng","Đà Lạt"):
                a=engine.answer(f"Lịch sử hình thành và các mốc quan trọng của {name} là gì?",allow_inline_research=False)
                b=engine.answer(f"Các mốc hình thành và biến đổi quan trọng của {name} là gì?",allow_inline_research=False)
                def ids(r):
                    return {cid for ev in r.get("knowledge_evidence",[]) if ev.get("claim_key")=="topic:09" for cid in ev.get("claim_ids",[])}
                self.assertTrue(ids(a),name)
                self.assertEqual(ids(a),ids(b),name)
    def test_diagnostics_do_not_change_score_or_publish(self):
        rows=[{"question":"Các mốc hình thành của A?","intent":"HISTORY","answer":"A có vai trò giao thương.","data_status":"REFERENCE","evidence_count":1},
              {"question":"Lịch sử hình thành và các mốc của A?","intent":"HISTORY","answer":"A có vai trò giao thương.","data_status":"REFERENCE","evidence_count":1}]
        result=review(rows)
        self.assertEqual(len(result["identical_answer_groups"]),1)
        self.assertEqual(result["chronology_review"][0]["review_flag"],"REVIEW_CHRONOLOGY_DEPTH")
        self.assertEqual(result["score_delta"],0)
        self.assertFalse(result["publication_authorized"])

if __name__=="__main__":
    unittest.main()
