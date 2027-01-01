"""Offline checks against the existing calendar-scoped planning and briefing path."""
from copy import deepcopy

from journey_language import english_summary
from journey_operations import review_schedule
from journey_workspace_view import workspace_view
from tests.test_supplied_weather_plan import PROGRAM, analyze, road_receipt


def summary(result, **options):
    before = deepcopy(result)
    text = english_summary(result, workspace_view(result), **options)
    assert result == before
    return text


def day_two(text):
    return text.split("Day 2 (2026-12-24)", 1)[1].split("Day 3 (2026-12-25)", 1)[0]


def test_actual_programme_maps_times_activities_and_driver_check_to_selected_day():
    result = analyze(route=[road_receipt("CACHE"), road_receipt("LIVE")])
    text = summary(result)
    assert "Departure date · 2026-12-23" in text
    assert "08:00–10:00 · Visit Đà Nẵng" in text
    assert "11:30–12:30 · Lunch at Đà Nẵng" in text
    second = day_two(text)
    assert "07:30–09:00 · Đà Nẵng → Hội An" in second
    assert "cached road estimate, 20.0 km, 30 min" in second
    assert "09:30–11:00 · Visit Hội An" in second
    assert "Before 07:30, ask the driver" in second
    assert "shortening the 09:30 visit to Hội An" in second
    assert "rain probability 90%" in second and "wind 7 km/h" in second
    assert "14:00" not in second and "Huế" not in second


def test_official_notice_wins_on_its_day_without_spreading_to_other_days():
    text = summary(analyze(official=True))
    notice = "Cảnh báo thử nghiệm"
    assert text.count(notice) == 1 and "Official alerts" in text
    assert text.count("Official alert ·") == 1
    second = day_two(text)
    assert "Official alert · Follow the bulletin" in second
    assert "Backup plan" not in second and "ask the driver" not in second
    assert "forecast risk" not in second
    assert "before the 08:00 visit" in text


def test_corridor_alerts_without_place_alerts_also_override_weather_plan():
    result = analyze()
    result["operations"]["days"][1]["route_hazard_reviews"] = [
        {"date": "2026-12-24", "messages": ["Bản tin dọc tuyến giả lập."]},
        {"date": "2026-12-29", "messages": ["Sai ngày."]}]
    second = day_two(summary(result))
    assert "Bản tin dọc tuyến giả lập." in second and "Sai ngày" not in second
    assert "Backup plan" not in second and "ask the driver" not in second


def test_never_carry_forecast_or_planning_instructions_from_a_different_day():
    result = analyze()
    for invalid in ({"forecast_dates": ["2026-12-23"]}, {"forecast_basis": "forecast_slot"},
                    {"forecast_missing_places": ["Hội An"]}, {"forecast_status": "UNKNOWN"},
                    {"incomplete_metric_places": ["Đà Nẵng"]}):
        sample = deepcopy(result)
        sample["weather_impact"][1].update(invalid)
        second = day_two(summary(sample))
        assert "Forecast coverage is incomplete" in second
        assert "90%" not in second and "forecast risk" not in second and "ask the driver" not in second
    result["plan_b"][1]["forecast_dates"] = ["2026-12-25"]
    assert "ask the driver" not in day_two(summary(result))


def test_timing_conflicts_and_missing_departure_cannot_promote_a_backup():
    result = analyze()
    result["operations"]["issues"].append({"day": 2, "code": "TIME_OVERLAP", "severity": "HIGH"})
    text = summary(result)
    assert "Activities overlap" in text
    assert "ask the driver" not in day_two(text)
    result["operations"]["start_date"] = None
    text = summary(result)
    assert "Departure date unconfirmed" in text
    assert "rain probability" not in text and "forecast risk" not in text


def test_source_preserved_for_cancelled_unknown_and_optional_events():
    result = analyze(PROGRAM.replace("Tham quan Hội An", "Tham quan Hội An (đã hủy)"))
    second = day_two(summary(result))
    assert "Tham quan Hội An (đã hủy)" in second
    assert "Visit Hội An" not in second and "shortening the 09:30 visit" not in second
    source = ("08:00 (Optional): Visit Hue\nMorning: Check-in\n"
              "12:00: Ăn trưa\n13:00: Hoạt động riêng theo thỏa thuận\n14:00: Nghỉ ngơi")
    ops = review_schedule("Day 1\n" + source, [{"day": 1, "text": source, "places": []}])
    text = summary({"operations": ops})
    assert "08:00 · Confirm choice or extra cost · Visit Hue" in text
    assert "Morning · Check-in" in text
    assert "12:00 · Lunch" in text and "14:00 · Rest" in text
    assert "Original activity — Hoạt động riêng theo thỏa thuận" in text


def test_shared_window_appears_once_and_does_not_imply_individual_times():
    source = ("08:00–13:00: Train from Hue to Da Nang, then bus from Da Nang to Hoi An\n"
              "13:30: Lunch")
    places = [{"name": name} for name in ("Huế", "Đà Nẵng", "Hội An")]
    ops = review_schedule("Day 1\n" + source, [{"day": 1, "text": source, "places": places}])
    text = summary({"operations": ops})
    assert text.count("08:00–13:00") == 1 and "Shared transfer window" in text
    assert "Huế → Đà Nẵng · Train" in text and "Đà Nẵng → Hội An · Road transfer" in text
    assert "road estimate" not in text and text.index("Train ·") < text.index("13:30 · Lunch")


def test_archived_and_pending_replies_do_not_replay_weather_or_transfer_estimates():
    result = analyze(official=True, route=[road_receipt("CACHE"), road_receipt("LIVE")])
    for text in (summary(result, archived=True), summary({**result, "pending_clarification": True})):
        assert "cached road estimate" not in text and "rain probability" not in text
        assert "Cảnh báo thử nghiệm" not in text and "ask the driver" not in text


def test_conflicting_calendar_and_invalid_measurements_are_not_guessed():
    result = analyze()
    result["weather_impact"][1].update(max_rain_probability=105, max_wind_kmh=True, max_temperature_c=None)
    assert "Daily maxima" not in day_two(summary(result))
    result["operations"]["start_date"] = "2026-12-22"
    assert "Forecast coverage is incomplete" in day_two(summary(result))
    assert "ask the driver" not in day_two(summary(result))


def test_partial_forecast_retains_elevated_risk_and_unmapped_warning():
    result = analyze()
    result["weather_impact"][1].update(forecast_status="PARTIAL", incomplete_metric_places=["Hội An"])
    result["operations"]["issues"].append({"code": "FUTURE_WARNING", "day": 2, "severity": "HIGH",
                                            "message": "Giữ nguyên cảnh báo này."})
    text = summary(result)
    assert "Original warning — Giữ nguyên cảnh báo này." in text
    second = day_two(text)
    assert "elevated risk" in second
    assert "Daily maxima" not in second and "ask the driver" not in second


def test_unknown_transport_does_not_make_up_mode_or_distance():
    source = "8 AM: Transfer from Hue to Hoi An\n10 AM: Visit Hoi An"
    places = [{"name": name} for name in ("Huế", "Hội An")]
    ops = review_schedule("Day 1\n" + source, [{"day": 1, "text": source, "places": places}])
    text = summary({"operations": ops})
    assert "08:00 · Huế → Hội An · confirm transport and duration" in text
    assert "10:00 · Visit Hoi An" in text
    assert "Road transfer" not in text and " km" not in text
