"""Offline source → evidence checks. No access to a real provider or publisher."""
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from evidence_engine import EvidenceEngine
from source_freshness import evidence_request_instant
from source_research_engine import SourceResearchEngine

# Local midnight in Vietnam, still the previous date in UTC.
NOW = datetime(2026, 12, 29, 17, 5, tzinfo=timezone.utc)
TASK = {"domain": "WEATHER", "entity": "Đà Nẵng", "question": "Dự báo thời tiết?",
        "lat": 16.06, "lon": 108.22, "review_source_allowlist": ["open_meteo"]}


def forecast():
    return {"ok": True, "provider": "open_meteo", "fetched_at": "2026-12-29T17:04:00Z",
            "status_code": 200, "data": {
                "timezone": "Asia/Ho_Chi_Minh", "utc_offset_seconds": 25200,
                "daily_units": {"time": "iso8601", "weather_code": "wmo code",
                                "temperature_2m_min": "°C", "temperature_2m_max": "°C",
                                "precipitation_probability_max": "%", "wind_speed_10m_max": "km/h"},
                "daily": {"time": ["2026-12-30", "2026-12-31"], "weather_code": [0, 95],
                          "temperature_2m_min": [19, 22], "temperature_2m_max": [25, 29],
                          "precipitation_probability_max": [0, 100], "wind_speed_10m_max": [0, 35]}}}


class SourceHandoffIntegrityTests(unittest.TestCase):
    def collect(self, response):
        with patch("source_research_engine.weather", return_value=response) as weather:
            observations = SourceResearchEngine().collect(TASK)["observations"]
        weather.assert_called_once_with(TASK["lat"], TASK["lon"], 7)
        eligible, rejected = EvidenceEngine.partition_task_observations(
            TASK, observations, requires_live=True, now=NOW)
        self.assertEqual(rejected, [])
        self.assertEqual(len(eligible), 1)
        self.assertEqual(eligible[0]["value"], response["data"])
        return eligible[0], EvidenceEngine().assess(eligible, "WEATHER", now=NOW)

    def test_valid_v1_forecast_keeps_format_and_vietnam_date(self):
        response = forecast()
        observation, evidence = self.collect(response)
        self.assertEqual(evidence["status"], "VERIFIED")
        self.assertEqual(observation["normalization"], "OPEN_METEO_DAILY_FORECAST_V1")
        self.assertEqual(json.loads(observation["claim_value"]),
                         {"forecast_days": 2, "timezone": "Asia/Ho_Chi_Minh",
                          "daily": response["data"]["daily"]})

    def test_snapshot_without_units_keeps_v1_but_never_invents_a_fetch_time(self):
        response = forecast()
        data = response["data"]
        del data["daily_units"], data["utc_offset_seconds"], response["fetched_at"]
        with patch("source_research_engine.weather", return_value=response):
            rows = SourceResearchEngine().collect(TASK)["observations"]
        self.assertIn("claim_value", rows[0])
        eligible, rejected = EvidenceEngine.partition_task_observations(
            TASK, rows, requires_live=True, now=NOW)
        self.assertEqual(eligible, [])
        self.assertEqual(rejected[0]["reason"], "MISSING_ACCESS_TIME")
        data["daily"]["time"][0] = None
        self.assertIsNone(SourceResearchEngine._normalized_claim("open_meteo", data, "WEATHER"))

    def test_bad_forecast_cannot_gain_a_vote_from_recent_fetch(self):
        for field, value in (
            ("time", ["2026-12-29", "2026-12-30"]), ("time", ["2026-12-30"] * 2),
            ("time", ["2026-12-30", "2027-01-01"]), ("time", ["bad-date", "2026-12-31"]),
            ("weather_code", [0, 444]), ("temperature_2m_min", [19, 35]),
            ("wind_speed_10m_max", [1, -1]), ("temperature_2m_max", [None, 29]),
            ("precipitation_probability_max", [0, 300]), ("wind_speed_10m_max", [0, True]),
            ("wind_speed_10m_max", [0, 10**400]), ("temperature_2m_max", [25, float("inf")]),
        ):
            with self.subTest(field=field, value=value):
                response = forecast()
                response["data"]["daily"][field] = value
                row, evidence = self.collect(response)
                self.assertNotIn("claim_value", row)
                self.assertEqual(evidence["status"], "UNVERIFIED")
                self.assertEqual(evidence["source_families"], 0)

    def test_mismatched_response_metadata(self):
        for where, field, value in (
            ("response", "provider", "different"), ("response", "status_code", 500),
            ("data", "error", True), ("data", "timezone", "UTC"),
            ("data", "utc_offset_seconds", 0), ("daily_units", "wind_speed_10m_max", "mph"),
        ):
            with self.subTest(field=field):
                response = forecast()
                target = {"response": response, "data": response["data"],
                          "daily_units": response["data"]["daily_units"]}[where]
                target[field] = value
                _, evidence = self.collect(response)
                self.assertEqual(evidence["status"], "UNVERIFIED")

    def test_invalid_forecast_never_published_or_synchronized(self):
        from internet_acquisition_pipeline import run
        from validation_brain import ValidationBrain

        response = forecast()
        response["data"]["daily"]["precipitation_probability_max"][1] = 300
        promoter, bus, sync = Mock(), Mock(), Mock()
        promoter.promote.return_value = {"promoted": False}
        token = evidence_request_instant.set(NOW)
        try:
            with patch("source_research_engine.weather", return_value=response), \
                 patch("research_task_admission.research_stopped", return_value=False), \
                 patch("official_authority_review.review_task", return_value={}):
                result = run(TASK, SourceResearchEngine(), ValidationBrain(),
                             EvidenceEngine(), promoter, bus, sync)
        finally:
            evidence_request_instant.reset(token)
        self.assertEqual(result["validation"]["status"], "UNVERIFIED")
        self.assertEqual(result["evidence"]["status"], "UNVERIFIED")
        self.assertEqual(result["events"], [])
        promoter.promote.assert_not_called()
        bus.publish.assert_not_called()
        sync.sync.assert_not_called()

    def test_route_metrics_require_valid_status_and_positive_finite_numbers(self):
        normalize = SourceResearchEngine._normalized_claim
        data = {"code": "Ok", "routes": [{"duration": 42.5, "distance": 425}]}
        self.assertEqual(json.loads(normalize("osrm", data, "ROUTE")),
                         {"distance_m": 425, "duration_seconds": 42.5})
        self.assertIsNone(normalize("osrm", {"routes": data["routes"]}, "ROUTE"))
        self.assertIsNone(normalize("osrm", {**data, "code": "NoRoute"}, "ROUTE"))
        for field in ("duration", "distance"):
            for value in (False, 0, -1, float("nan"), float("inf"), 10**400):
                with self.subTest(field=field, value=value):
                    route = {**data["routes"][0], field: value}
                    self.assertIsNone(normalize("osrm", {**data, "routes": [route]}, "ROUTE"))

    def test_legacy_route_has_no_live_authority_and_never_masks_explicit_failure(self):
        task = {"entity": "Đà Nẵng", "question": "Đến Hội An", "domain": "ROUTE"}
        data = {"routes": [{"distance": 12000, "duration": 1800}]}
        def observe(response):
            return SourceResearchEngine._observation(
                "osrm", task["entity"], task["question"], response, domain="ROUTE")
        snapshot = {"ok": True, "data": data}
        row = observe(snapshot)
        self.assertEqual(row["normalization"], "OSRM_ROUTE_METRICS_V1")
        eligible, rejected = EvidenceEngine.partition_task_observations(
            task, [row], requires_live=True, now=NOW)
        self.assertFalse(eligible)
        self.assertTrue(rejected)
        for extra in ({"data": {**data, "code": "NoRoute"}}, {"ok": False},
                      {"provider": "osrm"}, {"status_code": 200}, {"fetched_at": NOW.isoformat()}):
            with self.subTest(extra=extra):
                self.assertNotIn("claim_value", observe({**snapshot, **extra}))


if __name__ == "__main__":
    unittest.main()
