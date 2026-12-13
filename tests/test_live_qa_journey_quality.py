import unittest
from unittest.mock import patch
from journey_engine import JourneyIntelligenceEngine

class LiveQAJourneyQualityTests(unittest.TestCase):
    def test_incomplete_proposal_cannot_score_perfectly(self):
        engine = JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: None)
        with patch("journey_engine.engine.OPEN_API_ADAPTER.route", return_value={"ok": False, "provider": "osrm"}):
            result = engine.analyze("QA", "Lập lịch trình Đà Nẵng – Hội An – Huế 3 ngày")
        self.assertEqual(len(result["days"]), 3)
        codes = {f["code"] for f in result["quality"]["flags"]}
        self.assertTrue({"VISIT_PROGRAM_INCOMPLETE", "LIVE_ROUTE_UNAVAILABLE", "DEPARTURE_UNCONFIRMED"} <= codes)
        self.assertLess(result["quality"]["score"], 100)
        self.assertEqual(result["tour_quality"]["status"], "REVIEW")
        self.assertEqual(result["feasibility"]["status"], "REVIEW_REQUIRED")

    def test_traffic_live_without_evidence_fails_quality(self):
        engine = JourneyIntelligenceEngine()
        quality = engine.build_tour_quality({"feasibility": {"traffic": "LIVE"}})
        check = next(c for c in quality["checks"] if c["id"] == "trust_boundary")
        self.assertFalse(check["passed"])
