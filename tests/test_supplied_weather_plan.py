"""Only use the supplied schedule and this day's forecast for weather alternatives."""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER
from journey_workspace_view import workspace_view
from tour_briefing import attach_tour_briefing, day_operational_guidance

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


def analyze(program=PROGRAM, rain=90, *, missing=None, official=False, route=None):
    def forecast(place):
        if place["name"] == missing:
            return None
        return [{"date": f"2026-12-{day}", "tmax": 28, "tmin": 20, "rain": rain,
                 "wind": 7, "code": 1, "rain_mm": 1, "provider_state": "CACHE"}
                for day in range(21, 28)]

    def alerts(place, *, dates, snapshot, now):
        assert now == Clock.now(timezone.utc), "one evaluation instant per journey"
        if official and place["name"] == "Hội An" and "2026-12-24" in dates:
            return {"alerts": [{"place": "Hội An"}], "messages": ["Cảnh báo thử nghiệm"]}
        return {"alerts": [], "messages": []}

    with patch("journey_engine.engine.datetime", Clock), \
         patch.object(OPEN_API_ADAPTER, "route", side_effect=route, return_value={"ok": False}), \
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


def road_receipt(state, *, duration=1800):
    """Synthetic scalar-only response. No routing or road evidence outside the test."""
    return {"ok": True, "provider": "osrm", "status_code": 200,
            "freshness": {"state": state, "age_seconds": 0, "ttl_seconds": 60},
            "data": {"code": "Ok", "routes": [{"distance": 20000, "duration": duration}]}}


class SuppliedRoadIntegrationTests(unittest.TestCase):
    def test_receipts_follow_each_leg_into_plan_workspace_and_handoff(self):
        calls = []

        def route(coords):
            calls.append(coords)
            if len(calls) == 1:
                return road_receipt("LIVE")
            return road_receipt("CACHE", duration=7200)

        result = analyze(route=route)
        self.assertEqual(len(set(calls)), 2)
        self.assertEqual(len(calls), 2)
        status = result["route_provider_status"]
        self.assertEqual([status[d]["state"] for d in (1, 2, 3)], ["NOT_REQUESTED", "LIVE", "CACHE"])
        self.assertNotIn("LIVE_ROUTE_UNAVAILABLE", [x["code"] for x in result["quality"]["flags"]])
        self.assertEqual(result["feasibility"]["status"], "REVIEW_REQUIRED")
        attach_tour_briefing(result, {})
        view = workspace_view(result, 1)
        self.assertEqual(view["road_segments"], [])
        for i, start, duration, next_visit in [(1, "07:30", "30 phút", "09:30"), (2, "07:00", "120 phút", "14:00")]:
            day = result["operations"]["days"][i]
            action = view["plan_b"][i]["action"]
            self.assertIn(start, action)
            self.assertIn(duration, action)
            self.assertIn("ước tính", action)
            self.assertIn(next_visit, view["plan_b"][i]["plan_c"])
            self.assertIn(action, day["guide_briefing"]["handoff"]["conditional_backup"])
            self.assertIsNone(result["days"][i]["estimated_drive_minutes"])
            self.assertNotIn("route_evidence", day["guide_briefing"]["routes"][0])
        self.assertIn("bộ nhớ đệm", view["plan_b"][2]["action"])

    def test_failed_provider_cannot_hide_behind_valid_weather(self):
        result = analyze()
        self.assertEqual(result["external_data_state"], "MIXED_DEGRADED")
        self.assertEqual(result["confidence"], "MEDIUM")
        self.assertIn("LIVE_ROUTE_UNAVAILABLE", [x["code"] for x in result["quality"]["flags"]])
        for n in (2, 3):
            self.assertEqual(result["route_provider_status"][n]["state"], "ERROR")

    def test_invalid_or_expired_receipt_isolated_to_its_leg(self):
        stale = road_receipt("CACHE")
        stale["freshness"]["age_seconds"] = 60
        for bad in (stale, road_receipt("STALE"), road_receipt("ERROR"), road_receipt(None),
                    dict(road_receipt("LIVE"), status_code=206), dict(road_receipt("LIVE"), ok=1)):
            with self.subTest(bad=bad):
                result = analyze(route=[road_receipt("LIVE"), bad])
                self.assertEqual(result["route_provider_status"][2]["state"], "LIVE")
                self.assertEqual(result["route_provider_status"][3]["state"], "ERROR")
                self.assertEqual(result["external_data_state"], "MIXED_DEGRADED")
                leg, = result["operations"]["days"][2]["transfer_segments"]
                self.assertIsNone(leg["duration_minutes"])
                self.assertIsNone(leg["distance_km"])
                self.assertIn("chưa có dữ liệu", result["plan_b"][2]["action"])

    def test_held_routing_and_official_priority(self):
        result = analyze(route=[{"disabled": True, "ok": False}, road_receipt("CACHE")])
        self.assertEqual(result["route_provider_status"][2]["state"], "NOT_REQUESTED")
        self.assertIn("LIVE_ROUTE_UNAVAILABLE", [x["code"] for x in result["quality"]["flags"]])
        self.assertEqual(result["external_data_state"], "MIXED_DEGRADED")
        warned = analyze(route=[road_receipt("LIVE"), road_receipt("LIVE")], official=True)
        self.assertIn("hướng dẫn chính thức", warned["plan_b"][1]["action"])
        self.assertNotIn("30 phút", warned["plan_b"][1]["action"])

    def test_journey_ranking_respects_aggregate_route_status(self):
        from journey_intelligence_2_4 import JourneyIntelligence24
        for second, expected in [(road_receipt("CACHE"), "MIXED_CACHE"), ({"ok": False}, "MIXED_DEGRADED")]:
            with self.subTest(expected=expected):
                result = analyze(route=[road_receipt("LIVE"), second])
                self.assertEqual(result["external_data_state"], expected)
                ranking = JourneyIntelligence24().plan(
                    "Đà Nẵng", "Huế", 3, [], weather=result["weather"],
                    status={"resolved_places": 3, "freshness": {"state": result["external_data_state"]}})
                self.assertEqual(ranking["external_data_state"], expected)
                self.assertEqual(ranking["degraded"], expected == "MIXED_DEGRADED")

    def test_partial_day_addresses_missing_leg_before_valid_estimate(self):
        program = PROGRAM.replace("Ngày 3: Huế\n07:00-11:00:", "11:30-13:30:")
        result = analyze(program, route=[road_receipt("CACHE"), {"ok": False}])
        status = result["route_provider_status"][2]
        self.assertEqual((status["state"], status["road_legs"], status["missing_legs"]),
                         ("MIXED_DEGRADED", 2, 1))
        self.assertIn("Hội An → Huế", result["plan_b"][1]["action"])
        self.assertIn("11:30", result["plan_b"][1]["action"])
        self.assertNotIn("30 phút", result["plan_b"][1]["action"])
        self.assertIn("14:00", result["plan_b"][1]["plan_c"])

    def test_valid_receipt_never_overrules_conflict_or_unrelated_modes(self):
        result = analyze(route=[road_receipt("CACHE", duration=7200), road_receipt("LIVE")])
        self.assertIn("ROAD_WINDOW_REVIEW", [x["code"] for x in result["validation"]])
        self.assertNotIn("120 phút", result["plan_b"][1]["action"])
        calls = []
        rail = analyze(PROGRAM.replace("Xe từ", "Tàu hỏa từ"), route=lambda coords: calls.append(coords))
        self.assertFalse(calls)
        self.assertEqual(rail["route_provider_status"][2]["state"], "NOT_REQUESTED")
        self.assertNotIn("LIVE_ROUTE_UNAVAILABLE", [x["code"] for x in rail["quality"]["flags"]])
