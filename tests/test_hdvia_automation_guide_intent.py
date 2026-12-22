import unittest
from unittest.mock import patch
from conversation_engine import ConversationIntelligenceEngine
from selfqa_feedback_loop import offline


class GuideIntent(unittest.TestCase):
    def test_current_price_does_not_add_overview(self):
        with offline():
            engine = ConversationIntelligenceEngine()
            answer = engine.answer("Giá vé tham quan Hà Nội hôm nay là bao nhiêu?",
                                   allow_inline_research=False)
            self.assertIn("giá", answer["answer"].lower())
            self.assertNotIn("Tổng quan:", answer["answer"])

    def test_symbolic_question_preserves_literal_media_search(self):
        with offline():
            engine = ConversationIntelligenceEngine()
            with patch("knowledge_cognition.plan_query", return_value={"action": "EXPLAIN"}):
                query = "Ý nghĩa hình ảnh đôi bờ Hiền Lương tại Quảng Trị là gì?"
                self.assertEqual(engine._primary_intent(query, ["MEDIA"]), "GENERAL_QA")
                self.assertEqual(engine._primary_intent("Cho tôi xem hình ảnh Quảng Trị", ["MEDIA"]), "MEDIA")
