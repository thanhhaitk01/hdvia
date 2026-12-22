import os
import unittest
from unittest.mock import patch
from guide_language import canonical
from conversation_engine import ConversationIntelligenceEngine


class ShortFestivalRoute(unittest.TestCase):
    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_before_overview(self):
        engine = ConversationIntelligenceEngine()
        for q in ("Huế có hội gì?", "Ở Hà Nội có hội chi?", "Đà Nẵng có hội nào?"):
            routed = canonical(q)
            self.assertEqual(engine._primary_intent(routed, engine.detect_intents(routed)), "FESTIVAL")
