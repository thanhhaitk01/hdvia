"""Offline regressions through the conversation engine, planner and answer contract."""
from copy import deepcopy
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

from answer_focus import service_focus_guidance
from cognitive_control import plan
from conversation_engine import ConversationIntelligenceEngine
from selfqa_feedback_loop import offline
from weather_tour_analysis import LOCAL


class SpecialistJourneyFocus(TestCase):
    def setUp(self):
        self.engine = ConversationIntelligenceEngine()
        self.now = datetime.now(LOCAL)
        self.journey = {"weather": {"Đà Nẵng": [
            {"date": (self.now.date() + timedelta(days=i)).isoformat(),
             "rain": rain, "wind": 8, "tmin": 21, "tmax": 30, "code": code,
             "provider_state": "CACHE", "fetched_at": self.now.isoformat()}
            for i, (rain, code) in enumerate(((10, 95), (85, 1)))
        ]}}

    def ask(self, question, expected, journey=None):
        with offline(), patch("conversation_engine.datetime", wraps=datetime) as clock, \
                patch("conversation_engine.OPEN_API_ADAPTER.weather") as provider:
            clock.now.return_value = self.now
            result = self.engine.answer(question, journey=journey, allow_inline_research=False)
            provider.assert_not_called()
            baseline = plan(question, result["intent"], result["intents"], result["places"])
        self.assertEqual(result["query_contract"]["requested_focuses"], expected)
        self.assertEqual(baseline["requested_focuses"], expected)
        return result

    def test_short_location_must_match_whole_subject(self):
        for q in ("Quảng Ngãi ở đâu?", "Quang Ngai nam o dau?"):
            result = self.ask(q, ["LOCATION"])
            self.assertIn("Tỉnh Quảng Ngãi", result["answer"])
            self.assertNotIn("POI", result["answer"])
            self.assertEqual(result["data_status"], "VERIFIED")
        nearby = self.ask("Các địa danh lân cận Quảng Ngãi ở đâu?", ["NEARBY_POI"])
        self.assertIn("chưa có danh sách POI", nearby["answer"])
        self.assertEqual(nearby["data_status"], "UNKNOWN")
        self.assertEqual(plan("Trạm xe buýt Quảng Ngãi ở đâu?", "GEOGRAPHY", [],
                              [{"name": "Quảng Ngãi"}])["requested_focuses"], [])

    def test_service_groups_do_not_fall_back_to_generic_or_unrelated_essentials(self):
        result = self.ask("Dịch vụ ăn uống và khách sạn nào còn hoạt động tại Đà Nẵng?",
                          ["RECOMMENDATIONS"])
        self.assertIn("thực đơn", result["answer"])
        self.assertIn("tình trạng phòng", result["answer"])
        self.assertNotIn("nhà thuốc", result["answer"])
        self.assertEqual(result["data_status"], "UNKNOWN")
        mixed = self.ask("Dịch vụ thiết yếu, homestay và quà lưu niệm tại Đà Nẵng?",
                         ["RECOMMENDATIONS", "ESSENTIALS"])
        self.assertIn("nhà thuốc", mixed["answer"])
        self.assertIn("tình trạng phòng", mixed["answer"])
        self.assertIn("mua sắm", mixed["answer"])
        self.assertNotIn("thực đơn", mixed["answer"])
        self.assertEqual(" ".join(service_focus_guidance("khach san va homestay")).count("tình trạng phòng"), 1)

    def test_dated_weather_selects_just_one_day_and_retains_focus(self):
        before = deepcopy(self.journey)
        forecast = self.ask("Dự báo thời tiết Đà Nẵng ngày mai", ["FORECAST"], self.journey)
        hazard = self.ask("Thời tiết Đà Nẵng ngày mai có rủi ro nào cần lưu ý?",
                          ["HAZARDS"], self.journey)
        self.assertEqual(forecast["data_status"], hazard["data_status"])
        self.assertEqual(hazard["data_status"], "CACHE")
        self.assertIn("85%", forecast["answer"])
        self.assertNotIn("trong nhà", forecast["answer"])
        self.assertIn("trong nhà", hazard["answer"])
        self.assertNotIn("có dông", hazard["answer"])
        self.assertNotIn("10%", hazard["answer"])
        self.assertEqual(before, self.journey)

    def test_whole_journey_preserves_both_focuses(self):
        result = self.ask("Dự báo thời tiết Đà Nẵng có rủi ro nào cần lưu ý?",
                          ["HAZARDS", "FORECAST"], self.journey)
        self.assertIn("mưa 10%", result["answer"])
        self.assertIn("mưa 85%", result["answer"])
        self.assertIn("có dông", result["answer"])
        self.assertIn("không phải xác nhận an toàn", result["answer"])

    def test_stale_or_conflicting_data_cannot_drive_advice(self):
        q = "Thời tiết Đà Nẵng ngày mai có rủi ro nào cần lưu ý?"
        rows = self.journey["weather"]["Đà Nẵng"]
        rows[1]["fetched_at"] = (self.now - timedelta(minutes=20)).isoformat()
        stale = self.ask(q, ["HAZARDS"], self.journey)
        self.assertEqual(stale["data_status"], "REFERENCE")
        self.assertNotIn("trong nhà", stale["answer"])
        rows[1]["fetched_at"] = self.now.isoformat()
        rows.append(dict(rows[1], rain=1))
        conflict = self.ask(q, ["HAZARDS"], self.journey)
        self.assertEqual(conflict["data_status"], "UNKNOWN")
        self.assertNotIn("85%", conflict["answer"])
        self.assertNotIn("trong nhà", conflict["answer"])
