"""Tour and route handoffs use the supplied schedule, not estimated journey duration."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from journey_operations import review_schedule, resolve_departure, guide_decision_answer
from tour_connections import day_connections, road_notes, delay_advice
from tour_briefing import day_operational_guidance
from tests.test_conversation_issue59 import chat
from tests.test_user_tour_posters import HUE, LYSON, parsed
from tests.test_tour_road_windows import PLACES, estimate


def schedule(raw, provider=None):
    rows = parsed(raw)
    for row in rows:
        row["places"] = PLACES
    return {"operations": review_schedule(raw, rows, resolve_departure(raw), provider)}


ROAD = """Ngày 1: Huế
08:00–09:00: Xe từ Bãi Mơ đến Bến Sương
09:20–10:00: Tham quan bảo tàng
Ngày 2: Đà Nẵng
09:00: Ăn sáng"""


def test_hue_short_windows_are_neither_road_times_nor_confirmed_buffer():
    result = schedule(HUE)
    day = result["operations"]["days"][1]
    assert [c["gap_minutes"] for c in day_connections(result, day)] == [20, 45, 20, 0]
    text = guide_decision_answer(result)
    assert "10:15 đến 10:35 có tối đa 20 phút" in text and "nối ngay lúc 15:40" in text
    assert "16:15 đến 16:45 có tối đa 30 phút" in text
    assert "OSRM" not in text and "bao gồm năm" in text


def test_lyson_flight_followed_by_transfer_and_ferry():
    result = schedule(LYSON)
    original = deepcopy(result)
    day = result["operations"]["days"][0]
    assert [c["gap_minutes"] for c in day_connections(result, day)] == [0, 150]
    from conversation_engine import ConversationIntelligenceEngine
    reply = ConversationIntelligenceEngine().answer("Ngày 1 chuyến bay đến trễ 30 phút", journey=result)
    assert reply["late_minutes"] == 30
    assert all(token in reply["answer"] for token in ("08:40", "09:10", "120 phút", "13:00", "xuất bến"))
    assert result == original


def test_authenticated_tour_and_delayed_guide_followup(chat, monkeypatch):
    hd, user = chat
    _, post = user("tour-delay")
    monkeypatch.setattr(hd.engine, "geocoder", lambda name: None)
    tour = post(LYSON)
    assert "nối ngay lúc 08:40" in tour["answer"] and "08:40" in tour["field_brief"]
    reply = post("Ngày 1 chuyến bay đến trễ 30 phút thì sao?", tour["context_token"])
    assert all(token in reply["answer"] for token in ("09:10", "120 phút", "13:00", "xuất bến"))
    assert not reply["replace_workspace"]
    original = post("Ngày 1 đi đâu?", reply["context_token"])["answer"]
    assert "07h10 – 08h40" in original and "09:10" not in original


def test_two_legs_require_a_unique_scheduled_arrival():
    result = schedule(ROAD.replace("Ngày 2:", "11:00–11:40: Xe từ Bến Sương đến Xóm Mẫu\n11:45: Ăn trưa\nNgày 2:"))
    assert "late_minutes" not in delay_advice("Ngày 1 xe đến trễ 30 phút", result)
    assert "late_minutes" not in delay_advice("Ngày 1 xe đến trễ 30 phút theo lịch 09:40", result)
    assert delay_advice("Ngày 1 xe đến trễ 30p theo lịch 11:40", result)["late_minutes"] == 25


@pytest.mark.parametrize("delay,late,phrase", [(5, 0, "còn tối đa 15 phút"), (20, 0, "không còn thời gian đệm"),
                                               (30, 10, "muộn ít nhất 10 phút")])
def test_road_estimate_and_user_report_are_different_inputs(delay, late, phrase):
    provider = Mock(return_value=estimate(40))
    result = schedule(ROAD, provider)
    day = result["operations"]["days"][0]
    note, = road_notes(result, day)
    assert all(x in note for x in ["18 km", "40 phút", "08:40", "OSRM"])
    assert note in guide_decision_answer(result)
    reply = delay_advice(f"Ngày 1 xe đến trễ {delay} phút", result)
    assert reply["late_minutes"] == late and phrase in reply["answer"]
    assert "09:00" in reply["answer"] and "08:40" not in reply["answer"]
    provider.assert_called_once()
    day["transfer_segments"][0]["provider_state"] = "STALE"
    assert road_notes(result, day) == []


@pytest.mark.parametrize("query", ["Ngày 1 xe khởi hành trễ 15 phút", "Xe đến trễ 30 phút",
                                   "Ngày 1 xe trễ 15 phút", "Ngày 2 xe đến trễ 15 phút"])
def test_no_inferred_arrival_without_scoped_report(query):
    assert "late_minutes" not in delay_advice(query, schedule(ROAD))


@pytest.mark.parametrize("query", ["Ngày 1 xe đến trễ 30 phút do tai nạn", "Ngày 1 xe đến trễ 20 phút hoặc 30 phút",
                                   "Ngày 1 xe đến trễ 20 phút, có người ngất trên xe",
                                   "Ngày 1 xe đến trễ 20 phút, ngày 2 xe đến trễ 5 phút",
                                   "Trễ 15 phút khi tham quan", "Xe đến trễ 15 phút ngày 1/2/2027"])
def test_do_not_capture_emergencies_or_complex_inquiries(query):
    assert delay_advice(query, schedule(ROAD)) is None


@pytest.mark.parametrize("replacement", ["08:50–10:00", "09:20–00:30", "09:20–10:00 (Tùy chọn)", "Chiều"])
def test_ambiguous_or_optional_timing_has_no_connection(replacement):
    result = schedule(ROAD.replace("09:20–10:00", replacement))
    assert day_connections(result, result["operations"]["days"][0]) == []
    assert "late_minutes" not in delay_advice("Ngày 1 xe đến trễ 15 phút", result)


def test_endpoint_weather_fallback_requires_day_and_identity_and_yields_to_alerts():
    result = schedule(ROAD, Mock(return_value=estimate()))
    day = result["operations"]["days"][0]
    day["date"] = "2027-02-26"
    end_points = [{"name": p["name"], "entity_id": p["entity_id"]} for p in PLACES[:2]]
    review = {"event_index": 0, "segment_index": 0, "modes": ["ROAD"], "screening_level": "HIGH",
              "endpoints": end_points, "date": day["date"]}
    impact = {"day": 1, "forecast_dates": [day["date"]], "level": "HIGH",
              "transfer_weather_review": {"legs": [review]}}
    result["weather_impact"] = [impact]
    action = "Nhờ tài xế kiểm tra đường"
    assert action in guide_decision_answer(result)
    review["date"] = "2027-02-27"
    assert action not in guide_decision_answer(result)
    review["date"] = day["date"]
    end_points[0]["entity_id"] = "qa:other"
    assert action not in guide_decision_answer(result)
    end_points[0]["entity_id"] = PLACES[0]["entity_id"]
    impact["official_messages"] = ["Cảnh báo minh họa"]
    assert action not in str(day_operational_guidance(result, day))
    assert "OSRM" not in guide_decision_answer(result)
    reply = delay_advice("Ngày 1 xe đến trễ 30 phút", result)
    assert "Cảnh báo minh họa" in reply["answer"] and "late_minutes" not in reply
