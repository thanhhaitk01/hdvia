import unittest
from source_research_engine import SourceResearchEngine


class SourceResearchClaimNormalizationTest(unittest.TestCase):
    def test_open_meteo_daily_forecast_gets_comparable_claim_value(self):
        data = {
            "timezone": "Asia/Ho_Chi_Minh",
            "daily": {
                "time": ["2026-12-05", "2026-12-06"],
                "weather_code": [3, 61],
                "temperature_2m_max": [25.0, 24.0],
                "temperature_2m_min": [19.0, 20.0],
                "precipitation_probability_max": [10, 70],
                "wind_speed_10m_max": [15.0, 22.0],
            },
        }
        row = SourceResearchEngine._observation(
            "open_meteo", "Huế", "Dự báo 7 ngày Huế",
            {"ok": True, "data": data}, domain="WEATHER",
        )
        self.assertIn("claim_value", row)
        self.assertEqual(row["confidence"], 0.85)
        self.assertEqual(row["normalization"], "OPEN_METEO_DAILY_FORECAST_V1")

    def test_unrelated_marine_and_sunrise_payloads_are_not_normalized_as_weather(self):
        for source, data in (
            ("open_meteo_marine", {"hourly": {"wave_height": [0.8]}}),
            ("sunrise_sunset", {"sunrise": "06:00", "sunset": "17:30"}),
        ):
            row = SourceResearchEngine._observation(
                source, "Huế", "Dự báo 7 ngày Huế",
                {"ok": True, "data": data}, domain="WEATHER",
            )
            self.assertNotIn("claim_value", row)
            self.assertEqual(row["confidence"], 0.55)

    def test_osrm_route_metrics_get_comparable_claim_value(self):
        data = {"routes": [{"distance": 12000, "duration": 1800}]}
        row = SourceResearchEngine._observation(
            "osrm", "Đà Nẵng", "Đà Nẵng đến Hội An",
            {"ok": True, "data": data}, domain="ROUTE",
        )
        self.assertIn('"distance_m":12000', row["claim_value"])
        self.assertEqual(row["confidence"], 0.85)
        self.assertEqual(row["normalization"], "OSRM_ROUTE_METRICS_V1")

    def test_incomplete_forecast_is_not_promoted_as_normalized(self):
        data = {"daily": {"time": ["2026-12-05"], "temperature_2m_max": [25]}}
        row = SourceResearchEngine._observation(
            "open_meteo", "Huế", "Dự báo 7 ngày Huế",
            {"ok": True, "data": data}, domain="WEATHER",
        )
        self.assertNotIn("claim_value", row)
        self.assertEqual(row["confidence"], 0.55)


if __name__ == "__main__":
    unittest.main()
