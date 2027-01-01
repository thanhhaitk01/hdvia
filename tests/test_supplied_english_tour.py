"""Offline coverage for source-backed English schedules in the existing journey path."""
from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER
from journey_language import english_summary
from journey_operations import (
    events, modes, requested_departure, resolve_departure, supplied_tour, transfer_segments,
)
from journey_workspace_view import workspace_view


TOUR = """Departure date: 2099-04-15
Day 1: Hue
8:30 AM - 10:15 AM: Private car transfer from Hue to Da Nang
10:30 AM - 12:00 PM: Visit Da Nang
Day 2: Hoi An
1:00 PM to 2:30 PM: Coach transfer from Da Nang to Hoi An
Afternoon: Visit Hoi An"""
POINTS = [{"name": name, "entity_id": f"sample:{i}", "lat": 12+i, "lon": 100+i}
          for i, name in enumerate(("Huế", "Đà Nẵng", "Hội An"))]


class EnglishSuppliedTour(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Network attempted")))
        self.enterContext(patch("socket.socket.connect_ex", side_effect=AssertionError("Network attempted")))
        self.enterContext(patch("official_hazard_alerts.read_reviewed_snapshot", return_value={}))
        self.engine = JourneyIntelligenceEngine(geocoder=lambda _: None, weather_provider=lambda _: [])
        self.route = self.enterContext(patch.object(OPEN_API_ADAPTER, "route", return_value={
            "ok": True, "freshness": {"state": "CACHE"},
            "data": {"routes": [{"distance": 45000, "duration": 6000}]}
        }))

    def test_engine_keeps_source_dates_times_and_high_priority_warning(self):
        self.assertTrue(supplied_tour(TOUR))
        result = self.engine.analyze("Example", TOUR)
        self.assertEqual(result["itinerary"], TOUR)
        self.assertEqual(result["operations"]["kind"], "SUPPLIED_TOUR")
        first, second = result["operations"]["days"]
        self.assertEqual([first["date"], second["date"]], ["2099-04-15", "2099-04-16"])
        self.assertIn("1:00 PM to 2:30 PM", second["source_text"])
        self.assertEqual(first["events"][0]["duration_minutes"], 105)
        self.assertEqual(second["events"][0]["duration_minutes"], 90)
        self.assertEqual(second["events"][1]["part"], "Afternoon")
        self.assertIn({"from": "13:00", "to": "14:30"}, result["days"][1]["time_windows"])
        self.assertIn("transfer", result["days"][1]["activities"])
        self.assertEqual(self.route.call_count, 2)
        warnings = [v for v in result["validation"] if v["code"] == "ROAD_WINDOW_REVIEW"]
        self.assertEqual([(v["day"], v["severity"]) for v in warnings], [(2, "HIGH")])
        summary = english_summary(result, workspace_view(result))
        self.assertIn("Huế → Đà Nẵng", summary)
        self.assertIn("13:00–14:30 · Đà Nẵng → Hội An", summary)
        self.assertIn("exceeds the available time", summary)

    def test_calendar_headers_require_unambiguous_dates(self):
        for value in ("Departure date: 2099-04-15", "Departure: April 15, 2099",
                      "Start date: 15 Apr 2099", "Tour starts on 15 April 2099"):
            self.assertEqual(resolve_departure(value + "\nDay 1: Hue"), "2099-04-15")
            self.assertEqual(resolve_departure(value + "\r\nDay 1: Hue"), "2099-04-15")
        for value in ("Departure: 04/05/2099", "Departure: February 29, 2099",
                      "Departure: 15 April", "Start date: 2099-04-15\nDeparture: 2099-04-19",
                      "Khởi hành: 15/03/2099\nDeparture: 2099-04-15",
                      "Day 1: Hue\nDeparture date: 2099-04-15", "Booking date: 2099-04-15"):
            self.assertIsNone(resolve_departure(value))
        self.assertEqual(requested_departure("Depart tomorrow", date(2099,12,31)), "2100-01-01")
        self.assertEqual(resolve_departure("Khởi hành ngày 15/04/2099"), "2099-04-15")

    def test_noon_midnight_and_vietnamese_clocks(self):
        for value, start, end in (("12 AM–1:05 AM", "00:00", "01:05"),
                                  ("12:00 p.m. to 2 PM", "12:00", "14:00"),
                                  ("14:10 to 15:20", "14:10", "15:20"),
                                  ("08h15–10h00", "08:15", "10:00")):
            event, = events(value + ": Visit Hoi An")
            self.assertEqual((event["start"], event["end"]), (start, end))
            self.assertEqual(event["text"], "Visit Hoi An")

    def test_missing_meridiem_or_overnight_cannot_assert_same_day_duration(self):
        for label in ("1:00 to 2:30 PM", "13:00 PM-2:30 PM", "11 PM–1 AM"):
            result = self.engine.analyze("Tour", TOUR.replace("1:00 PM to 2:30 PM", label))
            self.assertIsNone(result["operations"]["days"][1]["events"][0]["duration_minutes"])
            self.assertIn("TIME_RANGE_REVIEW", [v["code"] for v in result["validation"]])
            self.assertNotIn("ROAD_WINDOW_REVIEW", [v["code"] for v in result["validation"]])

    def test_unspecified_transfers_and_ambiguous_spelling_never_route(self):
        callback = Mock()
        for text, places in (
                ("Transfer from Hue to Da Nang", POINTS),
                ("Coach from Hue to Da Nang Airport", POINTS),
                ("Road transfer from Hue to Da Nang via Hilltop", POINTS),
                ("Bus from Hue to Da Nang", POINTS + [{"name": "Hué", "lat": 14, "lon": 104}]),
                ("Taxi from Hue to Da Nang", [{**POINTS[0], "route_ready": False}, *POINTS[1:]])):
            leg, = transfer_segments(events("1 PM–2 PM: " + text), places, callback)
            self.assertIsNone(leg["duration_minutes"])
        optional, = transfer_segments(events("8am–9am (Optional): Coach from Hue to Da Nang"), POINTS, callback)
        self.assertTrue(optional["choice"])
        self.assertFalse(modes("Coach station"))
        callback.assert_not_called()

    def test_untimed_english_programme_does_not_turn_a_place_list_into_activities(self):
        self.assertTrue(supplied_tour("Day 1: Hue\nVisit Hue\nDay 2: Hoi An\nLunch in Hoi An"))
        self.assertFalse(supplied_tour("Day 1: Hue\nDay 2: Hoi An"))
        self.assertFalse(supplied_tour("When is the departure date for a tour?"))
