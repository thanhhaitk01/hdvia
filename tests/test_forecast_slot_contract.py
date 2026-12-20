"""Date-bound itinerary regression, no external data calls."""
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from weather_tour_analysis import align_forecast_slots
from journey_engine.engine import JourneyIntelligenceEngine

class ForecastSlotContract(unittest.TestCase):
    def test_gap_preserves_later_forecast_date(self):
        rows=[{"date":"2026-12-14","rain":10,"wind":5,"code":0},
              {"date":"2026-12-16","rain":90,"wind":45,"code":95}]
        out=align_forecast_slots(rows,date(2026,12,14))
        self.assertEqual(len(out),7)
        self.assertEqual(out[1]["date"],"2026-12-15")
        self.assertIsNone(out[1]["rain"])
        self.assertEqual(out[1]["provider_state"],"ERROR")
        self.assertEqual(out[2]["rain"],90)
        self.assertEqual(out[2]["date"],"2026-12-16")
        self.assertEqual(len(rows),2)
    def test_conflicting_duplicate_not_used(self):
        rows=[{"date":"2026-12-14","rain":10},{"date":"2026-12-14","rain":90}]
        self.assertIsNone(align_forecast_slots(rows,"2026-12-14")[0]["rain"])
    def test_outside_horizon_ignored(self):
        rows=[{"date":"2026-12-13","rain":99},{"date":"2026-12-21","rain":99},{"date":"bad","rain":99}]
        self.assertTrue(all(r["rain"] is None for r in align_forecast_slots(rows,"2026-12-14")))
    def test_journey_normalizer_real_day_selection(self):
        e=JourneyIntelligenceEngine()
        rows=[{"date":"2026-12-14","rain":10,"wind":5,"code":0},
              {"date":"2026-12-16","rain":90,"wind":45,"code":95}]
        weather={"Điểm mẫu":e._normalize_weather(rows)}
        self.assertIsNone(e._forecast_for_day("Điểm mẫu",2,weather)[0]["rain"])
        self.assertEqual(e._forecast_for_day("Điểm mẫu",3,weather)[0]["rain"],90)
    def test_default_provider_aligns_missing_middle_day(self):
        today=datetime.now(timezone(timedelta(hours=7))).date()
        daily={"time":[today.isoformat(),(today+timedelta(days=1)).isoformat(),(today+timedelta(days=2)).isoformat()],
               "precipitation_probability_max":[10,None,90],
               "wind_speed_10m_max":[5,None,45],"weather_code":[0,None,95]}
        payload={"ok":True,"freshness":{"state":"LIVE"},"data":{"daily":daily}}
        with patch("journey_engine.engine.OPEN_API_ADAPTER.weather",return_value=payload):
            rows=JourneyIntelligenceEngine()._open_meteo({"lat":16.05,"lon":108.2})
        self.assertEqual(len(rows),7)
        self.assertEqual(rows[1]["date"],(today+timedelta(days=1)).isoformat())
        self.assertEqual(rows[1]["provider_state"],"ERROR")
        self.assertEqual(rows[2]["rain"],90)
    def test_fallback_uses_vietnam_local_day(self):
        rows=JourneyIntelligenceEngine()._fallback_weather()
        self.assertEqual(rows[0]["date"],datetime.now(timezone(timedelta(hours=7))).date().isoformat())
        self.assertTrue(all(r["provider_state"]=="ERROR" and r["rain"] is None for r in rows))
    def test_invalid_horizon(self):
        with self.assertRaises(ValueError):
            align_forecast_slots([],"2026-12-14",days=0)
if __name__=="__main__":
    unittest.main()
