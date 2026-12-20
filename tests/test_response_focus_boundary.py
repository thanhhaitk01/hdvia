"""Narrow focus guard; general architectural evidence is not misconception proof."""
import unittest
from answer_focus import explicit_focus_gap, focus_gap_notice

class FocusAnswerBoundary(unittest.TestCase):
    def test_explicit_misconception(self):
        for q in ("Kiến trúc Hội An có điểm nào dễ bị hiểu sai?",
                  "Chi tiết kiến trúc nào hay nhầm?",
                  "Kiến trúc ở đây dễ nhầm lẫn ở đâu?"):
            self.assertTrue(explicit_focus_gap(q,"ARCHITECTURE"))
    def test_general_architecture_unaffected(self):
        self.assertIsNone(explicit_focus_gap("Kiến trúc Hội An có gì đặc biệt?","ARCHITECTURE"))
        self.assertIsNone(explicit_focus_gap("Giải thích kiến trúc Hội An","ARCHITECTURE"))
    def test_other_intents_unaffected(self):
        for intent in ("HISTORY","MEDIA","ROUTE","GUIDE_SCRIPT","WEATHER"):
            self.assertIsNone(explicit_focus_gap("Điều gì dễ bị hiểu sai?",intent))
    def test_notice_distinguishes_background(self):
        message=focus_gap_notice(explicit_focus_gap("Kiến trúc dễ bị hiểu sai?","ARCHITECTURE"))
        self.assertIn("thông tin nền",message)
        self.assertIn("chưa đủ căn cứ",message)
    def test_actual_answer_retains_specific_gap_when_general_fallback_used(self):
        import os
        from unittest.mock import patch
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        q="Kiến trúc Hội An có điểm nào dễ bị hiểu sai?"
        with offline(),patch.dict(os.environ,FLAGS):
            answer=ConversationIntelligenceEngine().answer(q,allow_inline_research=False)
        if answer.get("intent")=="ARCHITECTURE" and (answer.get("cognition") or {}).get("action") not in ("EXPLAIN","RELATION"):
            self.assertNotEqual(answer.get("data_status"),"VERIFIED")
            self.assertIn("chưa đủ căn cứ",answer["answer"].lower())
if __name__=="__main__":
    unittest.main()
