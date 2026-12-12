"""Fixed independent reviewed repair case from Self-QA run 430.

No live calls, no source promotion and no changes to rotating score. This is
a regression on actual engine output after a manually reviewed claim update.
"""
import unittest
from unittest.mock import patch
from conversation_engine import ConversationIntelligenceEngine
from selfqa_feedback_loop import offline

class ReviewedPersonaRepairTests(unittest.TestCase):
    def test_hue_historical_scope_reanswer(self):
        question="Tại sao Thành phố Huế lại có diện mạo như ngày nay? Kể mình nghe những mốc lịch sử đáng nhớ."
        with patch.dict("os.environ",{"VERCEL_ENV":"production","HDVIA_PUBLISHED_COGNITION":"1",
                       "HDVIA_PREVIEW_TYPED_SEED":"0","HDVIA_BETA3_COGNITION_PREVIEW":"0",
                       "HDVIA_AUTO_ENTITY_RESOLVE":"0","HDVIA_AUTO_KNOWLEDGE_ENRICH":"0",
                       "HDVIA_AI_AUTO_ENRICH":"0"}),offline():
            result=ConversationIntelligenceEngine().answer(question,allow_inline_research=False)
        answer=result.get("answer","")
        for year in ("1802","1945","1993"):
            self.assertIn(year,answer)
        self.assertIn("địa giới",answer)
        evidence=[r for r in result.get("knowledge_evidence",[]) if r.get("entity_id")=="adm:46"]
        self.assertTrue(any(set(r.get("source_urls",[])) >= {
            "https://whc.unesco.org/en/list/678",
            "https://dsvh.gov.vn/quan-the-di-tich-co-do-hue-475"} for r in evidence))
        self.assertIn(result.get("data_status"),{"VERIFIED","PARTIAL"})
        print("PERSONA_REVIEWED_REANSWER "+__import__("json").dumps({"question":question,"before_status":"UNKNOWN","after_status":result.get("data_status"),"after_answer":answer,"source_urls":sorted({u for r in evidence for u in r.get("source_urls",[])}),"baseline_run":48924837625,"manual_review":True,"production_writes":0},ensure_ascii=False))

    def test_van_mieu_history_followup(self):
        from chat_context import issue_context,read_context,contextualize
        with patch.dict("os.environ",{"VERCEL_ENV":"production","HDVIA_PUBLISHED_COGNITION":"1",
                       "HDVIA_PREVIEW_TYPED_SEED":"0","HDVIA_BETA3_COGNITION_PREVIEW":"0",
                       "HDVIA_AUTO_ENTITY_RESOLVE":"0","HDVIA_AUTO_KNOWLEDGE_ENRICH":"0",
                       "HDVIA_AI_AUTO_ENRICH":"0"}),offline():
            engine=ConversationIntelligenceEngine()
            first=engine.answer("Giới thiệu về Văn Miếu Quốc Tử Giám",allow_inline_research=False)
            token=issue_context("isolated-qa","fixture","1",first)
            context=read_context("isolated-qa",token,"fixture","1")
            query,journey,clarification=contextualize("Còn lịch sử thì sao?",context)
            self.assertFalse(clarification)
            self.assertFalse(journey)
            result=engine.answer(query,allow_inline_research=False)
        for year in ("1070","1076","1484","2012"):
            self.assertIn(year,result.get("answer",""))
        self.assertTrue(any(r.get("entity_id")=="rec:ab1ffcbfe6ade4db2285" and r.get("claim_ids") and set(r.get("source_urls",[])) >= set(["https://vanmieu.gov.vn/en/introduction/site-history","https://dsvh.gov.vn/di-tich-lich-su-va-kien-truc-nghe-thuat-van-mieu-quoc-tu-giam-2953"]) for r in result.get("knowledge_evidence",[])))
        self.assertEqual(result.get("data_status"),"VERIFIED")

    def test_vinh_long_reviewed_craft_record(self):
        from knowledge_layer import load_typed_claims
        from knowledge_cognition import plan_query,synthesize
        from knowledge_recognition import recognize
        question="Làng nghề truyền thống của Tỉnh Vĩnh Long"
        with patch.dict("os.environ",{"VERCEL_ENV":"production","HDVIA_PUBLISHED_COGNITION":"1",
                    "HDVIA_PREVIEW_TYPED_SEED":"0","HDVIA_BETA3_COGNITION_PREVIEW":"0"}),offline():
            plan=plan_query(question,recognize(question),"CULTURE")
            self.assertTrue(any(j["entity"]["entity_id"]=="adm:86" and j["facet"]=="topic:25" for j in plan["jobs"]))
            result=synthesize(plan)
        answer=result.get("answer","")
        for name in ("Mang Thít","kẹo dừa","dệt chiếu","1887"):
            self.assertIn(name,answer)
        self.assertTrue(any(e.get("entity_id")=="adm:86" and "https://nongthon.vietnamtourism.gov.vn/mo-hinh-du-lich-cong-dong-tai-cac-lang-nghe-truyen-thong-o-vinh-long/" in e.get("source_urls",[]) and "https://portal.vinhlong.gov.vn/portal/wplienhiephoi/lienhiephoi/page/xemtin.cpx?item=672ad9926e97bb40cb99d169" in e.get("source_urls",[]) for e in result.get("knowledge_evidence",[])))

if __name__=="__main__":
    unittest.main()
