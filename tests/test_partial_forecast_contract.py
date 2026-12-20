import unittest
from weather_tour_analysis import planning_metric, has_daily_planning_metrics, describe_impact
from journey_engine.engine import JourneyIntelligenceEngine
from selfqa_feedback_loop import offline

class PartialForecastContract(unittest.TestCase):
    def test_missing_and_invalid_not_zero(self):
        for value in (None,True,-1,float("nan"),101):
            self.assertIsNone(planning_metric({"rain":value},"rain"))
        self.assertEqual(planning_metric({"rain":0},"rain"),0)
        self.assertFalse(has_daily_planning_metrics([{"rain":5,"wind":None}]))
        self.assertTrue(has_daily_planning_metrics([{"rain":0,"wind":0}]))
    def test_partial_forecast_message(self):
        text=" ".join(describe_impact([{"date":"2026-12-14","rain":5,"wind":None,"tmax":None,"code":0}]))
        self.assertIn("còn thiếu",text)
        self.assertIn("không xác nhận chuyến đi an toàn",text)
    def test_partial_low_indicator_not_low_daily_risk(self):
        def forecast(p):
            return [{"date":"2026-12-14","rain":5,"wind":None,"tmin":20,"tmax":28,"code":0}]
        with offline():
            result=JourneyIntelligenceEngine(weather_provider=forecast).analyze("Tour","Ngày 1: Đà Nẵng")
        day=result["weather_impact"][0]
        self.assertEqual(day["level"],"UNKNOWN")
        self.assertIn("Đà Nẵng",day["incomplete_metric_places"])
    def test_known_high_indicator_not_suppressed(self):
        def forecast(p):
            return [{"date":"2026-12-14","rain":90,"wind":None,"tmin":20,"tmax":28,"code":65}]
        with offline():
            result=JourneyIntelligenceEngine(weather_provider=forecast).analyze("Tour","Ngày 1: Đà Nẵng")
        day=result["weather_impact"][0]
        self.assertEqual(day["level"],"HIGH")
        self.assertIn("Đà Nẵng",day["incomplete_metric_places"])
if __name__=="__main__":
    unittest.main()
