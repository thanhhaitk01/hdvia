"""Only use the supplied schedule and this day's forecast for weather alternatives."""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER
from journey_workspace_view import workspace_view
from tour_briefing import day_operational_guidance

PROGRAM = """Ngày 1: Đà Nẵng
08:00-10:00: Tham quan Đà Nẵng
11:30-12:30: Ăn trưa tại Đà Nẵng
Ngày 2: Hội An
07:30-09:00: Xe từ Đà Nẵng đến Hội An
09:30-11:00: Tham quan Hội An
Ngày 3: Huế
07:00-11:00: Xe từ Hội An đến Huế
14:00-16:00: Tham quan Huế"""


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 21, 5, tzinfo=timezone.utc).astimezone(tz)


def analyze(program=PROGRAM, rain=90, *, missing=None, official=False):
    def forecast(place):
        if place["name"] == missing:
            return None
        return [{"date": f"2026-12-{day}", "tmax": 28, "tmin": 20, "rain": rain,
                 "wind": 7, "code": 1, "rain_mm": 1, "provider_state": "CACHE"}
                for day in range(21, 28)]

    def alerts(place, *, dates, snapshot):
        if official and place["name"] == "Hội An" and "2026-12-24" in dates:
            return {"alerts": [{"place": "Hội An"}], "messages": ["Cảnh báo thử nghiệm"]}
        return {"alerts": [], "messages": []}

    with patch("journey_engine.engine.datetime", Clock), \
         patch.object(OPEN_API_ADAPTER, "route", return_value={"ok": False}), \
         patch("official_hazard_alerts.read_reviewed_snapshot", return_value={}), \
         patch("official_hazard_alerts.active_alerts", side_effect=alerts), \
         patch("socket.socket.connect", side_effect=AssertionError("offline test")) as connect:
        engine = JourneyIntelligenceEngine(weather_provider=forecast, geocoder=lambda _: None)
        result = engine.analyze("Chương trình", program, start_date="2026-12-23")
        connect.assert_not_called()
        return result


class SuppliedWeatherPlanTests(unittest.TestCase):
    def test_three_days_have_distinct_schedule_backed_contingencies(self):
        result = analyze()
        self.assertEqual(result["itinerary"], PROGRAM)
        self.assertEqual(result["tour_quality"]["status"], "REVIEW")
        view = workspace_view(result, 1)
        self.assertFalse(view["road_segments"])
        actions = [p["action"] for p in view["plan_b"]]
        self.assertEqual(len(set(actions)), 3)
        for action, expected in zip(actions, [("08:00", "Đà Nẵng"), ("07:30", "Đà Nẵng", "Hội An"),
                                              ("07:00", "Hội An", "Huế")]):
            for part in expected:
                self.assertIn(part, action)
        for day, plan in zip(result["operations"]["days"], result["plan_b"]):
            self.assertEqual(plan["forecast_dates"], [day["date"]])
            self.assertIn(plan["action"], day_operational_guidance(result, day)["backups"])
        for plan, next_visit in zip(view["plan_b"][1:], ["09:30", "14:00"]):
            self.assertIn("chưa có dữ liệu", plan["action"].lower())
            self.assertIn(next_visit, plan["plan_c"])
        self.assertNotIn("Huế", actions[1])
        self.assertNotIn("Đà Nẵng", actions[2])

    def test_no_promotion_of_unverified_or_optional_windows(self):
        for program in (PROGRAM.replace("Xe từ", "Tự túc xe từ"), PROGRAM.replace("11:30", "09:30")):
            result = analyze(program)
            day = 1 if "Tự túc" in program else 0
            self.assertNotIn(("07:30" if day else "08:00"), result["plan_b"][day]["action"])
        partial = analyze(missing="Hội An")
        self.assertNotIn("07:30", partial["plan_b"][1]["action"])
        low = analyze(rain=10)
        self.assertNotIn("07:30", low["plan_b"][1]["action"])

    def test_official_warning_wins_over_schedule(self):
        result = analyze(official=True)
        plan = result["plan_b"][1]
        self.assertTrue(plan["official_alerts"])
        self.assertIn("hướng dẫn chính thức", plan["action"])
        self.assertNotIn("07:30", plan["action"])
        self.assertIn("Dừng chặng", plan["plan_c"])

    def test_downstream_visit_must_be_required_and_match_the_arrival(self):
        for visit in ("Không tham quan Hội An", "Tham quan Huế", "Tự túc tham quan Hội An"):
            with self.subTest(visit=visit):
                result = analyze(PROGRAM.replace("Tham quan Hội An", visit), rain=60)
                plan = result["plan_b"][1]
                self.assertIn("07:30", plan["action"])
                self.assertNotIn("09:30", plan["plan_c"])

    def test_canceled_visits_are_not_recommended_or_rescheduled(self):
        for note in ("đã hủy", "huỷ", "bỏ qua", "không tham gia"):
            text = PROGRAM.replace("Tham quan Đà Nẵng", f"Tham quan Đà Nẵng ({note})")
            text = text.replace("Tham quan Hội An", f"Tham quan Hội An ({note})")
            with self.subTest(note=note):
                plans = analyze(text)["plan_b"]
                self.assertNotIn("08:00", plans[0]["action"])
                self.assertNotIn("09:30", plans[1]["plan_c"])
