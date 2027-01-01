from unittest import TestCase

from chat_context import contextualize
from conversation_engine import ConversationIntelligenceEngine
from english_request import route_english_request
from journey_engine.engine import JourneyIntelligenceEngine


SUGGESTIONS = [
    ("Plan a three-day trip from Da Nang to Hoi An and Hue",
     "Lập hành trình Đà Nẵng – Hội An – Huế 3 ngày", "ITINERARY"),
    ("Check the seven-day weather forecast in Da Nang", "Xem thời tiết Đà Nẵng 7 ngày tới", "WEATHER"),
    ("Tell me about the history of Hoi An", "Giới thiệu lịch sử Hội An", "HISTORY"),
    ("Prepare a guide talk about the Imperial City of Hue",
     "Soạn bài thuyết minh về Đại Nội Huế", "GUIDE_SCRIPT"),
]


class EnglishRequestTests(TestCase):
    def test_suggestions_take_the_same_route_without_prior_subject(self):
        engine = ConversationIntelligenceEngine()
        for source, expected, intent in SUGGESTIONS:
            with self.subTest(source=source):
                q = route_english_request(source)
                self.assertEqual(q, expected)
                self.assertEqual(engine._primary_intent(q, engine.detect_intents(q)), intent)
                old = {"journey_id": "old", "subject": "Nam Định"}
                self.assertEqual(contextualize(q, old, explicit_subject=True), (expected, False, ""))

    def test_proposed_days_and_order(self):
        engine = JourneyIntelligenceEngine(geocoder=lambda _: None, weather_provider=lambda _: [])
        days = engine.parse_days(route_english_request(SUGGESTIONS[0][0]))
        self.assertEqual([d["text"] for d in days], ["Đà Nẵng", "Hội An", "Huế"])
        self.assertTrue(all(d["day_assignment"] == "PROPOSAL" for d in days))

    def test_other_duration_and_destinations(self):
        self.assertEqual(route_english_request("Please plan an itinerary from Hanoi to Hue for 2 days."),
                         "Lập hành trình Hà Nội – Huế 2 ngày")
        self.assertEqual(route_english_request("Write a guide script about Đà Nẵng!"),
                         "Soạn bài thuyết minh về Đà Nẵng")

    def test_unhandled_requests_remain_verbatim(self):
        for q in (
            "Day 1: Hue\nDay 2: Hoi An", "Plan a 2-day trip in Hue\nDay 1: Hoi An",
            "Plan a 2-day trip from Hue", "Plan a trip in Hue", "Plan a trip in Hue for 2 days by bus",
            "Plan a 2-day trip in Hue for 3 days", "Plan a 3-day trip from Hue to Neverland",
            "Tell me about the history of my son", "Tell me about the history of Hoi An in 1900",
            "Check the ten-day weather forecast in Da Nang", "Write a guide script about it",
            "  Hãy thuyết minh về Hội An.  ", "Yes", "Change the second day to Hue",
        ):
            with self.subTest(q=q):
                self.assertEqual(route_english_request(q), q)
