"""Offline route and time-budget cases for supplied, unmodified itineraries."""
from unittest import TestCase
from unittest.mock import Mock, patch

from journey_operations import (
    events, guide_decision_answer, modes, review_schedule, transfer_segments,
)
from tour_briefing import attach_tour_briefing


PLACES = [
    {"name": label, "entity_id": f"test:{i}", "lat": 11 + i, "lon": 105 + i}
    for i, label in enumerate(("Bãi Mơ", "Bến Sương", "Xóm Mẫu"))
]
SHARED = "Xe từ Bãi Mơ đến Bến Sương, sau đó xe từ Bến Sương đến Xóm Mẫu"


def estimate(minutes=40):
    return {"ok": True, "freshness": {"state": "LIVE"},
            "data": {"routes": [{"distance": 18000, "duration": minutes * 60}]}}


class TourRoadWindowTests(TestCase):
    def setUp(self):
        self.enterContext(patch("journey_operations._candidate_name_index", return_value={}))
        self.provider = Mock(return_value=estimate())

    def review(self, text, places=PLACES):
        ops = review_schedule("Ngày 1\n" + text, [{"day": 1, "text": text, "places": places}],
                              start_date="2099-02-01", route_provider=self.provider)
        self.assertEqual(ops["days"][0]["source_text"], text)
        self.assertTrue(ops["source_preserved"])
        self.assertEqual(ops["status"], "REVIEW_REQUIRED")
        return ops, [i for i in ops["issues"] if i["code"] == "ROAD_WINDOW_REVIEW"]

    def test_sum_connected_road_legs_once_and_handoff_without_rescheduling(self):
        ops, conflicts = self.review("08:00–09:00: " + SHARED)
        self.assertEqual(self.provider.call_count, 2)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["severity"], "HIGH")
        message = conflicts[0]["message"]
        for token in ("80 phút", "60 phút", "20 phút", "08:00", "09:00"):
            self.assertIn(token, message)
        day = ops["days"][0]
        self.assertEqual(day["time_budget"]["fixed_window_minutes"], 60)
        self.assertTrue(all(s["time_scope"] == "SHARED_EVENT_WINDOW" for s in day["transfer_segments"]))
        self.assertFalse(day["transfer_delay_scenarios"]["schedule_changed"])
        self.assertTrue(all(not s["cases"] for s in day["transfer_delay_scenarios"]["segments"]))
        result = {"operations": ops}
        self.assertIn(message, guide_decision_answer(result))
        attach_tour_briefing(result, {})
        self.assertIn(message, day["guide_briefing"]["handoff"]["priority_checks"])
        self.assertEqual(self.provider.call_count, 2)

    def test_no_sum_across_missing_estimate_or_endpoint_identity(self):
        self.provider.side_effect = [estimate(), {"ok": False}]
        self.assertFalse(self.review("08:00–09:00: " + SHARED)[1])
        self.provider.side_effect = None
        anonymous = [{**place, "entity_id": None} for place in PLACES]
        self.assertFalse(self.review("08:00–09:00: " + SHARED, anonymous)[1])
        disconnected = SHARED.replace("từ Bến Sương", "từ Bãi Mơ")
        self.assertFalse(self.review("08:00–09:00: " + disconnected)[1])
        self.assertFalse(self.review("08:00–09:20: " + SHARED)[1])
        self.assertFalse(self.review("23:30–00:30: " + SHARED)[1])

    def test_keep_single_leg_overrun_even_if_other_estimate_missing(self):
        self.provider.side_effect = [estimate(90), {"ok": False}]
        _, conflicts = self.review("08:00–09:00: " + SHARED)
        self.assertEqual(len(conflicts), 1)
        self.assertIn("Bến Sương", conflicts[0]["message"])

    def test_next_required_appointment_bounds_open_transfer_without_inventing_end(self):
        text = ("08:00: Xe từ Bãi Mơ đến Bến Sương\n"
                "08:10 (Tùy chọn): Ăn sáng\n08:30: Tập hợp")
        ops, conflicts = self.review(text)
        self.assertEqual(len(conflicts), 1)
        self.assertIn("08:30", conflicts[0]["message"])
        self.assertIn("10 phút", conflicts[0]["message"])
        day = ops["days"][0]
        self.assertIsNone(day["events"][0]["end"])
        self.assertIsNone(day["transfer_segments"][0]["end"])
        self.assertIsNone(day["time_budget"]["fixed_window_minutes"])

    def test_open_transfer_not_bounded_by_optional_unknown_or_reversed_time(self):
        text = "08:00: Xe từ Bãi Mơ đến Bến Sương\n"
        for tail in ("08:10 (Tùy chọn): Ăn sáng", "07:45: Tập hợp", "08:15–01:00: Nghỉ",
                     "Sáng: Ăn sáng\n08:10: Tập hợp", "08:40: Tập hợp"):
            with self.subTest(tail=tail):
                self.assertFalse(self.review(text + tail)[1])

    def test_optional_slot_annotation_never_spends_route_budget(self):
        for label in ("Tùy chọn", "Tự túc", "Optional", "At own expense"):
            with self.subTest(label=label):
                text = f"08:00–09:00 ({label}): Xe từ Bãi Mơ đến Bến Sương"
                ops, conflicts = self.review(text)
                day = ops["days"][0]
                self.assertEqual(day["time_budget"]["choice_or_optional_items"], 1)
                self.assertIsNone(day["time_budget"]["fixed_window_minutes"])
                self.assertEqual(day["transfer_segments"][0]["status"], "CHOICE_OR_MODE_REQUIRED")
                self.assertFalse(conflicts)
                self.provider.assert_not_called()

    def test_optional_overlap_is_for_confirmation_and_does_not_consume_required_time(self):
        text = ("08:00–09:00 (Tùy chọn): Xe từ Bãi Mơ đến Bến Sương\n"
                "08:30–09:00: Ăn sáng")
        ops, _ = self.review(text)
        self.assertEqual(ops["days"][0]["time_budget"]["fixed_window_minutes"], 30)
        self.assertEqual([i["severity"] for i in ops["issues"] if i["code"] == "TIME_OVERLAP"], ["MEDIUM"])
        self.provider.assert_not_called()

    def test_repeated_route_uses_cache_without_merging_separate_events(self):
        text = ("08:00–08:40: Xe từ Bãi Mơ đến Bến Sương\n"
                "11:00–11:30: Bus from Bãi Mơ to Bến Sương")
        _, conflicts = self.review(text)
        self.assertEqual(len(conflicts), 1)
        self.assertIn("11:00", conflicts[0]["message"])
        self.provider.assert_called_once()

    def test_english_transfer_and_sequence_use_existing_mode_and_provider_rules(self):
        text = ("08:00–09:00: Bus from Bãi Mơ to Bến Sương, then taxi from Bến Sương to Xóm Mẫu\n"
                "10:00: Train from Xóm Mẫu to Bãi Mơ\n11:00: Ferry from Bãi Mơ to Bến Sương\n"
                "12:00: Flight from Xóm Mẫu to Bãi Mơ")
        ops, conflicts = self.review(text)
        legs = ops["days"][0]["transfer_segments"]
        self.assertEqual([leg["modes"] for leg in legs], [["ROAD"], ["ROAD"], ["RAIL"], ["SEA"], ["AIR"]])
        self.assertEqual(self.provider.call_count, 2)
        self.assertEqual(len(conflicts), 1)
        for label in ("bus station", "ferry terminal", "train station", "cable car station", "car park"):
            self.assertEqual(modes(label), [])
        self.assertEqual(modes("Cable car from Bãi Mơ to Xóm Mẫu"), ["CABLE"])

    def test_no_direct_route_for_ambiguous_stops_or_partial_facility_names(self):
        for phrase in ("Xe từ Bãi Mơ đến Bến Sương qua đèo Mây",
                       "Xe từ Bãi Mơ đến Bến Sương, ghé Xóm Mẫu",
                       "Xe từ Bãi Mơ đến Bến Sương, Xóm Mẫu",
                       "Xe từ Bãi Mơ đến Bến Sương via Hilltop",
                       "Taxi from Bãi Mơ to Bến Sương International Airport",
                       "Bus from Bãi Mơ to Bến Sương train station",
                       "Taxi from Hotel Bãi Mơ to Bến Sương",
                       "Taxi from Bãi Mơ to Bến Sương / Hilltop",
                       "Car from Bãi Mơ to Bến Sương or Xóm Mẫu"):
            with self.subTest(phrase=phrase):
                legs = transfer_segments(events("08:00: " + phrase), PLACES, self.provider)
                self.assertEqual(len(legs), 1)
                self.assertIsNone(legs[0]["origin"])
                self.provider.assert_not_called()
        airport = {**PLACES[2], "name": "Bến Sương International Airport"}
        leg, = transfer_segments(events("08:00: Taxi from Bãi Mơ to " + airport["name"]),
                                 [*PLACES, airport], self.provider)
        self.assertEqual(leg["destination_entity_id"], airport["entity_id"])
        self.provider.assert_called_once()
