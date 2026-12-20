from unittest import TestCase
from unittest.mock import patch

from journey_operations import DAY, guide_decision_answer, review_schedule
from tour_briefing import attach_tour_briefing


class SuppliedScheduleReviewTests(TestCase):
    def setUp(self):
        self.enterContext(patch("journey_operations._candidate_name_index", return_value={}))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Unexpected network call")))
        self.enterContext(patch("socket.socket.connect_ex", side_effect=AssertionError("Unexpected network call")))

    def review(self, raw):
        marks = list(DAY.finditer(raw))
        days = [
            {"day": int(mark[1]), "text": raw[mark.end():marks[i + 1].start() if i + 1 < len(marks) else len(raw)],
             "places": []}
            for i, mark in enumerate(marks)
        ]
        # The normal engine sorts its parsed days by ordinal but retains the raw programme.
        sorted_days = sorted(days, key=lambda day: day["day"])
        ops = review_schedule(raw, sorted_days, start_date="2099-01-01")
        self.assertEqual([d["source_text"] for d in ops["days"]], [d["text"] for d in sorted_days])
        self.assertTrue(ops["source_preserved"])
        self.assertEqual(ops["status"], "REVIEW_REQUIRED")
        return ops

    def test_scheduled_gap_counts_union_within_boundaries_only(self):
        raw = ("Ngày 1\n08:00–09:00: Xe đón đoàn.\n"
               "08:50–09:20: Tham quan khu mẫu.\n09:10–09:40: Ăn sáng.\n"
               "09:00–10:00: Nghỉ ngơi tùy chọn.\n09:45: Hướng dẫn tập hợp.\n"
               "10:00–11:00: Tàu cao tốc.")
        result = {"operations": self.review(raw)}
        day = result["operations"]["days"][0]
        gap = day["transfer_time_review"][0]
        self.assertEqual(gap["window_gap_minutes"], 60)
        self.assertEqual(gap["scheduled_activity_minutes"], 40)
        self.assertEqual(gap["remaining_window_upper_bound_minutes"], 20)
        self.assertEqual(gap["scheduled_activity_indices"], [1, 2])
        self.assertEqual(gap["feasibility"], "UNCONFIRMED")
        self.assertIsNone(gap["check_in_deadline"])
        self.assertIsNone(gap["required_transfer_minutes"])
        message = next(i["message"] for i in result["operations"]["issues"] if i["code"] == "TRANSFER_TIME_REVIEW")
        self.assertIn("tối đa 20 phút", message)
        self.assertIn(message, guide_decision_answer(result))
        attach_tour_briefing(result, {})
        self.assertIn(message, day["guide_briefing"]["handoff"]["before"])

    def test_split_gap_exposes_continuous_upper_bound_in_guide_handoff(self):
        raw = ("Ngày 1\n06:30–07:30: Xe đón đoàn.\n"
               "07:40–08:15: Ăn sáng.\n08:05–08:25: Tham quan khu mẫu.\n"
               "08:40: Tập hợp ở cổng.\n"
               "08:50: Gặp riêng tùy chọn.\n"
               "09:05–09:20: Nghỉ ngơi.\n09:35–11:00: Tàu cao tốc.")
        result = {"operations": self.review(raw)}
        day = result["operations"]["days"][0]
        gap = day["transfer_time_review"][0]
        self.assertEqual(gap["remaining_window_upper_bound_minutes"], 65)
        self.assertEqual(gap["longest_unoccupied_window_minutes"], 25)
        self.assertEqual(gap["scheduled_appointment_indices"], [3])
        self.assertEqual(gap["feasibility"], "UNCONFIRMED")
        self.assertIn("khoảng liên tục dài nhất là 25 phút", guide_decision_answer(result))
        attach_tour_briefing(result, {})
        self.assertTrue(any("khoảng liên tục dài nhất là 25 phút" in item
                            for item in day["guide_briefing"]["handoff"]["before"]))

    def test_fully_occupied_gap_surfaces_conditional_options_and_preserves_alert_priority(self):
        raw = ("Ngày 1\n08:00–09:00: Xe đón đoàn.\n09:00–10:00: Ăn sáng.\n"
               "10:00–11:00: Tàu cao tốc.")
        result = {"operations": self.review(raw)}
        day = result["operations"]["days"][0]
        gap = day["transfer_time_review"][0]
        self.assertEqual(gap["status"], "WINDOW_OCCUPIED")
        self.assertEqual(gap["remaining_window_upper_bound_minutes"], 0)
        issue = next(i for i in result["operations"]["issues"] if i["code"] == "TRANSFER_GAP_OCCUPIED")
        self.assertEqual(issue["severity"], "HIGH")
        option = next(a for a in day["operational_profile"]["alternatives"] if "khung giờ" in a["trigger"])
        self.assertEqual(option["status"], "CONDITIONAL_NOT_CONFIRMED")
        attach_tour_briefing(result, {})
        self.assertIn(issue["message"], day["guide_briefing"]["handoff"]["priority_checks"])
        self.assertIn(option["plan_b"], guide_decision_answer(result))

        result["weather_impact"] = [{"day": 1, "official_messages": ["Cảnh báo giả lập"]}]
        attach_tour_briefing(result, {})
        self.assertEqual(day["guide_briefing"]["handoff"]["priority_checks"][0], "Cảnh báo giả lập")
        self.assertNotIn(option["plan_b"], guide_decision_answer(result))

    def test_overnight_activities_preclude_same_day_gap_arithmetic(self):
        raw = ("Ngày 1\n19:00–20:00: Xe đón đoàn.\n23:00–01:00: Nghỉ ngơi.\n"
               "02:00–03:00: Tàu cao tốc.")
        ops = self.review(raw)
        gap = ops["days"][0]["transfer_time_review"][0]
        self.assertEqual(gap["status"], "DATE_OR_TIME_RANGE_REVIEW")
        self.assertIsNone(gap["window_gap_minutes"])
        self.assertNotIn("scheduled_activity_minutes", gap)
        codes = {issue["code"] for issue in ops["issues"]}
        self.assertIn("TIME_RANGE_REVIEW", codes)
        self.assertNotIn("TIME_SEQUENCE_REVIEW", codes)
        self.assertNotIn("TRANSFER_TIME_OVERLAP", codes)

    def test_day_and_clock_order_use_source_and_keep_optional_items(self):
        raw = ("Ngày 2\n15:00: Tham quan điểm giả lập Hai.\n09:00: Nghỉ ngơi tùy chọn.\n"
               "14:00: Ăn trưa.\nNgày 1\n08:00: Xe đón đoàn.\n10:00: Nghỉ ngơi.")
        ops = self.review(raw)
        self.assertEqual(ops["source_day_order"], [2, 1])
        day_order_issue = next(i for i in ops["issues"] if i["code"] == "DAY_ORDER_REVIEW")
        self.assertIsNone(day_order_issue["day"])
        events = ops["days"][1]["events"]
        self.assertEqual([e["start"] for e in events], ["15:00", "09:00", "14:00"])
        clock_issues = [i for i in ops["issues"] if i["code"] == "TIME_SEQUENCE_REVIEW"]
        self.assertEqual(len(clock_issues), 1)
        self.assertEqual(clock_issues[0]["day"], 2)
        self.assertIn("Mốc 14:00", clock_issues[0]["message"])
        answer = guide_decision_answer({"operations": ops})
        self.assertIn(day_order_issue["message"], answer)
        self.assertIn(clock_issues[0]["message"], answer)

    def test_engine_applies_conflicts_to_tour_validation_and_guide_preparation(self):
        from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER

        raw = ("Đoàn mẫu đi bộ ít, có khách sử dụng xe lăn.\n"
               "Ngày 2\n08:00–09:00: Xe đón đoàn.\n09:00–10:00: Ăn sáng.\n10:00–11:00: Tàu cao tốc.\n"
               "Ngày 1\n08:00: Đón khách.\n10:00: Nghỉ ngơi.")
        engine = JourneyIntelligenceEngine()
        with (
            patch("journey_engine.engine._reference_revision", return_value="synthetic"),
            patch("official_hazard_alerts.read_reviewed_snapshot", return_value={}),
            patch.object(engine, "detect_places", return_value=[]),
            patch.object(engine, "_ordered_route_stops", return_value=[]),
            patch.object(engine, "resolve_place_mentions", return_value={"ambiguous": []}),
            patch.object(engine, "weather_provider") as weather,
            patch.object(OPEN_API_ADAPTER, "route") as route,
        ):
            result = engine.analyze("Hành trình giả lập", raw, start_date="2099-01-01")
        route.assert_not_called()
        weather.assert_not_called()
        self.assertEqual(result["itinerary"], raw)
        self.assertEqual(result["operations"]["source_day_order"], [2, 1])
        self.assertEqual(result["feasibility"]["status"], "REVIEW_REQUIRED")
        self.assertTrue({"DAY_ORDER_REVIEW", "TRANSFER_GAP_OCCUPIED"}
                        <= {issue["code"] for issue in result["pre_tour_brief"]["validation_high"]})
        self.assertEqual({need["code"] for need in result["pre_tour_brief"]["guest_requirements"]},
                         {"GENTLE_PACE", "WHEELCHAIR_ACCESS"})
        self.assertIn("chiếm toàn bộ 60 phút", guide_decision_answer(result))
