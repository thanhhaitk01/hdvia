import unittest
from unittest.mock import patch
from knowledge_cognition import build_guide_narrative
from knowledge_synthesis import render_rich_overview

class AnswerLanguageAuditTests(unittest.TestCase):
    def test_student_and_family_consistent_address(self):
        fact={"value":"Dữ kiện mẫu về kiến trúc.","source_urls":["https://example.invalid/fact"],"claim_ids":["qa:fact"],"event_year":None,"slot":"example"}
        sections=[{"entity_id":"qa:p","subject":"Địa danh mẫu","facet":"topic:27","label":"Kiến trúc","facts":[fact]}]
        with patch("knowledge_cognition._guide_fact",return_value=True):
            for audience,address in (("STUDENTS","các em"),("FAMILY","cả gia đình")):
                lines,report=build_guide_narrative({"guide_audience":audience,"guide_style":"INSPIRATION"},sections)
                answer="\n".join(lines).lower()
                self.assertIn("cảm ơn "+address,answer)
                self.assertIn(address+" cùng tìm hiểu",answer)
                self.assertIn("địa danh mẫu",answer)
                self.assertNotIn("quý khách",answer)
                self.assertIn(fact["value"].lower(),answer)
                self.assertFalse(report["accepted"])

    def test_family_discovery_keeps_audience_address(self):
        fact={"value":"Dữ kiện QA.", "source_urls":["https://example.invalid/fact"],
              "claim_ids":["qa:fact"],"event_year":None,"slot":"example"}
        sections=[{"entity_id":"qa:p","subject":"Địa danh mẫu","facet":"topic:27",
                   "label":"Kiến trúc","facts":[fact]}]
        with patch("knowledge_cognition._guide_fact",return_value=True):
            lines,_=build_guide_narrative({"guide_audience":"FAMILY","guide_style":"DISCOVERY"},sections)
        answer="\n".join(lines).lower()
        self.assertIn("cả gia đình",answer)
        self.assertNotIn("quý khách",answer)

    def test_reader_oriented_lists_preserve_facts(self):
        sections=[{"entity_id":"qa:p","subject":"Địa danh mẫu","facet":"topic:36","label":"Điểm nổi bật","facts":[{"value":"Điểm A; Điểm B","event_year":None}]}]
        answer="\n".join(render_rich_overview(sections))
        self.assertIn("Điểm A; Điểm B",answer)
        self.assertIn("Những điểm bạn có thể tìm hiểu thêm",answer)

    def test_legacy_causal_background_is_not_full_explanation(self):
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        with offline(), patch.dict("os.environ",{"VERCEL_ENV":"production","HDVIA_PUBLISHED_COGNITION":"1","HDVIA_AUTO_KNOWLEDGE_ENRICH":"0","HDVIA_AUTO_ENTITY_RESOLVE":"0"}):
            result=ConversationIntelligenceEngine().answer("Vì sao Hội An có giá trị văn hóa?",allow_inline_research=False)
        # Exact verified explanations are allowed to replace the legacy fallback
        # when curated evidence is later added. Background alone is not one.
        if (result.get("cognition") or {}).get("action")!="EXPLAIN" and result.get("knowledge_evidence"):
            self.assertIn("chưa đủ căn cứ để giải thích trực tiếp",result["answer"])
            self.assertNotEqual(result["data_status"],"VERIFIED")

    def test_fixed_vietnamese_direct_chat_address(self):
        from language_interaction_engine import LanguageInteractionEngine
        from chat_context import contextualize
        engine=LanguageInteractionEngine()
        for query in ("Anh muốn hỏi về Huế", "Em là học sinh", "Tôi là hướng dẫn viên"):
            strategy=engine.analyze(query,preferred_language="vi")["response_strategy"]
            self.assertEqual(strategy["direct_chat_address"],{"user":"Bạn","assistant":"HDVIA"})
            self.assertFalse(strategy["personalized_address"])
        clarification=contextualize("Tour này thì sao?",{"subjects":["Huế"]})[2]
        self.assertIn("Bạn",clarification)
        self.assertIn("HDVIA",clarification)
        self.assertNotIn("để mình",clarification)

if __name__=="__main__":
    unittest.main()
