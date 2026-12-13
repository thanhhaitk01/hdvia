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

    def test_catalog_proposals_are_local_and_do_not_replace_supplied_tour(self):
        route = [
            {"day": 1, "day_assignment": "PROPOSAL", "places": ["Đà Nẵng"], "activities": []},
            {"day": 2, "day_assignment": "PROPOSAL", "places": ["Hội An"], "activities": []},
            {"day": 3, "day_assignment": "SUPPLIED", "places": ["Huế"], "activities": []},
        ]
        JourneyIntelligenceEngine.propose_catalog_visits(route)
        self.assertEqual(route[0]["proposed_visits"][0]["anchor"], "Đà Nẵng")
        self.assertEqual(route[1]["proposed_visits"][0]["anchor"], "Hội An")
        self.assertIn("Chưa chốt", route[0]["proposed_schedule"])
        self.assertEqual(route[0]["activities"], [])
        self.assertNotIn("proposed_visits", route[2])

    def test_catalog_proposals_do_not_invent_unknown_places(self):
        route = [{"day": 1, "day_assignment": "PROPOSAL", "places": ["Uncatalogued QA location"], "activities": []}]
        JourneyIntelligenceEngine.propose_catalog_visits(route)
        self.assertNotIn("proposed_visits", route[0])

    def test_malformed_osrm_success_is_not_live(self):
        engine = JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: None)
        with patch("journey_engine.engine.OPEN_API_ADAPTER.route", return_value={"ok": True, "data": {"routes": [{"duration": 100}]}}):
            result = engine.analyze("QA", "Lập lịch trình Đà Nẵng – Hội An 2 ngày")
        self.assertEqual(result["route_provider_status"][2]["state"], "ERROR")
        self.assertEqual(result["days"][1]["routing_confidence"], "ESTIMATE")

    def test_cached_osrm_geometry_is_not_claimed_live(self):
        from journey_workspace_view import workspace_view
        engine = JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: None)
        geometry = {"type": "LineString", "coordinates": [[108.2022,16.0544],[108.338,15.8801]]}
        response = {"ok": True, "freshness": {"state": "CACHE"}, "data": {"routes": [
            {"distance": 30000, "duration": 2700, "geometry": geometry}]}}
        with patch("journey_engine.engine.OPEN_API_ADAPTER.route", return_value=response):
            result = engine.analyze("QA", "Lập lịch trình Đà Nẵng – Hội An 2 ngày")
        self.assertEqual(result["days"][1]["routing_confidence"], "CACHE")
        self.assertEqual(result["days"][1]["routing_source"], "osrm-cache")
        self.assertEqual(workspace_view(result)["days"][1]["route_geometry_status"], "CACHE_OSRM_GEOJSON")
