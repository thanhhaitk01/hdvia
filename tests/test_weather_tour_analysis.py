import unittest
from datetime import date, timedelta
from unittest.mock import patch
from weather_tour_analysis import daily_rows, describe_impact
from tests.test_weather_shared import sample


class WeatherTourAnalysisTests(unittest.TestCase):
    def test_same_location_changed_forecast_changes_advice(self):
        today=date(2026,12,12)
        data={"time":["2026-12-12","2026-12-13"],
              "precipitation_probability_max":[10,85],"wind_speed_10m_max":[8,45],
              "temperature_2m_max":[28,35],"weather_code":[1,95]}
        text=" ".join(describe_impact(daily_rows(data,today)))
        self.assertIn("13/12",text)
        self.assertIn("trong nhà",text)
        self.assertIn("dông",text)
        data.update(precipitation_probability_max=[10,5],wind_speed_10m_max=[8,9],
                    temperature_2m_max=[28,29],weather_code=[1,2])
        text2=" ".join(describe_impact(daily_rows(data,today)))
        self.assertNotIn("trong nhà",text2)
        self.assertNotIn("dông",text2)
        self.assertIn("không xác nhận chuyến đi an toàn",text2)

    def test_date_scope_and_invalid_data(self):
        data={"time":["2026-12-12","2026-12-13"],"precipitation_probability_max":[80,False],
              "wind_speed_10m_max":[-1,float("nan")],"weather_code":[95,1]}
        rows=daily_rows(data,"2026-12-12",selected_date="2026-12-13")
        self.assertEqual(rows,[{"date":"2026-12-13","code":1}])
        self.assertNotIn("dông"," ".join(describe_impact(rows)))
        self.assertEqual(daily_rows(data,"2026-12-13"),[])

    def test_weather_cache_expires_at_vietnam_midnight(self):
        from datetime import datetime, timezone
        from api_adapters import OpenAPIAdapter
        a=OpenAPIAdapter()
        a.live_weather=True
        a.cache_ttls["weather"]=300
        before=datetime(2026,12,12,16,59,59,tzinfo=timezone.utc).timestamp()
        after=before+2
        with patch("api_adapters.time.time",return_value=before) as clock, \
             patch("api_adapters.open_meteo_weather",side_effect=[
                 sample(start=date(2026, 12, 12)),
                 sample(start=date(2026, 12, 13))]) as provider:
            self.assertEqual(a.weather(16.05,108.2)["cache"],"miss")
            self.assertEqual(a.weather(16.05,108.2)["cache"],"hit")
            clock.return_value=after
            self.assertEqual(a.weather(16.05,108.2)["data"]["daily"]["time"][0],"2026-12-13")
            self.assertEqual(provider.call_count,2)

    def test_general_weather_ignores_misaligned_daily_values(self):
        from datetime import datetime, timezone
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        today=datetime.now(timezone(timedelta(hours=7))).date()
        data={"ok":True,"freshness":{"state":"LIVE"},"data":{"daily":{
            "time":[today.isoformat(),(today+timedelta(days=3)).isoformat()],
            "temperature_2m_min":[20,22],"temperature_2m_max":[30,29],
            "precipitation_probability_max":[10,99],"wind_speed_10m_max":[5,450],
            "weather_code":[1,95]}}}
        engine=ConversationIntelligenceEngine()
        with offline(), patch.object(engine,"_coordinates_for_place",return_value=(16.05,108.2)), patch("conversation_engine.OPEN_API_ADAPTER.weather",return_value=data):
            result=engine.answer("Thời tiết Đà Nẵng",allow_inline_research=False)
        self.assertIn("10%",result["answer"])
        self.assertNotIn("99%",result["answer"])
        self.assertNotIn("450 km/h",result["answer"])
        self.assertIn("chưa đủ 7 ngày",result["answer"])

    def test_direct_weather_checks_fifth_place_and_reports_budget_gap(self):
        from datetime import datetime, timezone
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        today=datetime.now(timezone(timedelta(hours=7))).date()
        data={"ok":True,"freshness":{"state":"LIVE"},"data":{"daily":{
            "time":[today.isoformat()],"temperature_2m_min":[20],
            "temperature_2m_max":[30],"precipitation_probability_max":[10],
            "wind_speed_10m_max":[5],"weather_code":[1]}}}
        names=["Đà Nẵng","Hội An","Huế","Hà Nội","Nha Trang"]
        question="Thời tiết "+", ".join(names)
        engine=ConversationIntelligenceEngine()
        with offline(), patch.object(engine,"_coordinates_for_place",return_value=(16.05,108.2)), patch("conversation_engine.OPEN_API_ADAPTER.weather",return_value=data) as provider:
            result=engine.answer(question,allow_inline_research=False)
            self.assertGreaterEqual(provider.call_count,5)
            for name in names:
                self.assertIn(name+" hôm nay",result["answer"])
        with offline(), patch.object(engine,"_coordinates_for_place",return_value=(16.05,108.2)), patch("conversation_engine.OPEN_API_ADAPTER.weather",return_value=data) as provider, patch("provider_budget.remaining",side_effect=[10.0,0.0]):
            result=engine.answer(question,allow_inline_research=False)
            self.assertEqual(provider.call_count,1)
            self.assertEqual(result["data_status"],"PARTIAL")
            self.assertIn("Chưa có dự báo đủ tin cậy cho:",result["answer"])

    def test_direct_dated_question_uses_current_forecast(self):
        from datetime import datetime, timezone
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        today=datetime.now(timezone(timedelta(hours=7))).date()
        tomorrow=today+timedelta(days=1)
        data={"ok":True,"freshness":{"state":"LIVE"},"data":{"daily":{
            "time":[today.isoformat(),tomorrow.isoformat()],
            "temperature_2m_min":[20,22],"temperature_2m_max":[30,29],
            "precipitation_probability_max":[10,85],"wind_speed_10m_max":[5,8],
            "weather_code":[1,61]}}}
        engine=ConversationIntelligenceEngine()
        with offline(), patch.object(engine,"_coordinates_for_place",return_value=(16.05,108.2)), patch("conversation_engine.OPEN_API_ADAPTER.weather",return_value=data) as provider:
            result=engine.answer("Thời tiết Đà Nẵng ngày "+tomorrow.strftime("%d/%m/%Y"),allow_inline_research=False)
        provider.assert_called()
        self.assertEqual(result["data_status"],"LIVE")
        self.assertIn("85%",result["answer"])
        self.assertIn("trong nhà",result["answer"])
        self.assertNotIn("10%",result["answer"])


if __name__=="__main__":
    unittest.main()
