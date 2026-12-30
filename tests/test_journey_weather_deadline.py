"""A queued weather task may expire before the provider wrapper even runs."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

from journey_engine import JourneyIntelligenceEngine
from provider_budget import provider_budget, submit_with_budget
from weather_tour_analysis import LOCAL


class JourneyWeatherDeadlineTests(TestCase):
    def analyze(self, expired, *, bulletin=False):
        now = datetime.now(timezone.utc)
        day = (now.astimezone(LOCAL).date() + timedelta(days=1)).isoformat()
        text = ("Điểm Đầu - Điểm Cuối\n08:00 - 10:00: Đi xe từ Điểm Đầu đến Điểm Cuối"
                "\n10:00 - 11:00: Tham quan Điểm Cuối")
        places = [
            dict(name="Điểm Đầu", entity_id="test:a", lat=15, lon=105),
            dict(name="Điểm Cuối", entity_id="test:b", lat=15.1, lon=105.1),
        ]
        weather = Mock(return_value=[dict(date=day, rain=5, wind=8, tmax=27, code=1,
                                          provider_state="CACHE")])
        engine = JourneyIntelligenceEngine(weather_provider=weather, geocoder=lambda _: None)
        route = dict(ok=True, provider="osrm", freshness={"state": "CACHE"},
                     data={"routes": [{"distance": 18000, "duration": 1800}]})
        snapshot = {}
        if bulletin:
            alert = dict(publisher_id="nchmf", source_url="https://nchmf.gov.vn/test-fixture",
                         bulletin_id="fixture", revision=1, issued_at=now.isoformat(),
                         status="ACTIVE", review_status="REVIEWED_OFFICIAL_BULLETIN",
                         valid_from=now.isoformat(), valid_to=(now + timedelta(days=2)).isoformat(),
                         exact_affected_entity_ids=["test:b"], hazard_type="Test", advice="Test")
            snapshot = dict(schema_version=1, checked_at=now.isoformat(), records=[alert])

        def submit(pool, func, place):
            # Exercise the real deadline guard without sleeps or thread ordering.
            if place["entity_id"] in expired:
                with provider_budget(0.001):
                    return submit_with_budget(pool, func, place)
            return submit_with_budget(pool, func, place)

        with (
            patch.object(engine, "parse_days", return_value=[dict(day=1, text=text, places=places)]),
            patch.object(engine, "resolve_place_mentions", return_value={"ambiguous": []}),
            patch("journey_operations.activity_mentions", return_value=[]),
            patch("journey_engine.engine.OPEN_API_ADAPTER.route", return_value=route) as road,
            patch("journey_engine.engine.submit_with_budget", side_effect=submit),
            patch("official_hazard_alerts.read_reviewed_snapshot", return_value=snapshot),
            patch("historical_hazard_review._load", return_value=()),
        ):
            result = engine.analyze("Test", "Ngày 1: " + text, start_date=day)
        road.assert_called_once_with("105,15;105.1,15.1")
        leg, = result["operations"]["days"][0]["transfer_segments"]
        self.assertEqual(leg["duration_minutes"], 30)
        self.assertCountEqual([c.args[0]["entity_id"] for c in weather.call_args_list],
                              [p["entity_id"] for p in places if p["entity_id"] not in expired])
        return result

    def test_expired_destination_preserves_origin_and_exact_segment(self):
        result = self.analyze({"test:b"})
        self.assertEqual(result["weather_provider_status"], {"Điểm Đầu": "CACHE", "Điểm Cuối": "ERROR"})
        self.assertEqual(set(result["weather"]), {"Điểm Đầu"})
        day, = result["weather_impact"]
        self.assertEqual((day["forecast_status"], day["level"]), ("PARTIAL", "UNKNOWN"))
        leg, = day["transfer_weather_review"]["legs"]
        self.assertEqual([(e["entity_id"], e["level"]) for e in leg["endpoints"]],
                         [("test:a", "LOW"), ("test:b", "UNKNOWN")])
        self.assertFalse(leg["endpoint_scope_complete"])
        self.assertFalse(leg["safety_clearance"])

    def test_all_expired_keeps_exact_official_alert(self):
        result = self.analyze({"test:a", "test:b"}, bulletin=True)
        self.assertEqual(result["weather"], {})
        day, = result["weather_impact"]
        self.assertEqual((day["forecast_status"], day["level"]), ("UNKNOWN", "HIGH"))
        self.assertEqual(day["official_alerts"][0]["entity_id"], "test:b")
        self.assertEqual(result["plan_b"][0]["official_alerts"][0]["bulletin_id"], "fixture")

    def test_normal_forecasts_still_available(self):
        result = self.analyze(set())
        self.assertEqual(result["weather_impact"][0]["forecast_status"], "AVAILABLE")
        self.assertEqual(result["weather_provider_status"], {"Điểm Đầu": "CACHE", "Điểm Cuối": "CACHE"})
