from unittest.mock import patch

from journey_engine.engine import OPEN_API_ADAPTER, JourneyIntelligenceEngine
from journey_operations import guide_decision_answer, proposal_schedule_text, review_schedule
from tests.test_journey_issue59 import journey_client


def selected_candidate(plan):
    return next(row for row in plan["candidates"] if row["style"] == plan["selected"])


def test_real_planner_keeps_order_and_accounts_for_shared_transfer_budget_once():
    names = ["Bãi Lụa", "Xóm Mẫu", "Bến Lá", "Bãi Lụa"]
    query = "Lập tour " + " → ".join(names) + " 2 ngày, đoàn đi bộ ít."
    locations = {name: {"name": name, "lat": i / 20, "lon": -10 - i / 20,
                        "entity_id": f"test:{i}"} for i, name in enumerate(names[:3], 1)}
    routes = []

    def route(coords):
        routes.append(coords)
        return {"ok": True, "freshness": {"state": "LIVE"}, "provider": "synthetic",
                "data": {"routes": [{"duration": len(coords.split(";")) * 1200, "distance": 10000}]}}

    planner = JourneyIntelligenceEngine(weather_provider=lambda *_: [])
    with (
        patch("journey_engine.engine._reference_revision", return_value="synthetic"),
        patch("journey_engine.engine.recognize", return_value={"entities": [], "ambiguities": []}),
        patch("journey_engine.engine.RECOGNIZED_PLACES", {}),
        patch("official_hazard_alerts.read_reviewed_snapshot", return_value={}),
        patch.object(planner, "_exact_place", side_effect=locations.get),
        patch.object(OPEN_API_ADAPTER, "route", side_effect=route),
    ):
        result = planner.analyze("Tour giả lập", query, start_date="2094-02-01")
    candidate = selected_candidate(result["tour_intelligence"])
    first, second = candidate["daily_plan"]
    assert result["itinerary"] == query and candidate["style"] == "ADAPTIVE_PACE"
    assert [row["anchor"] for day in (first, second) for row in day["activities"] if row["kind"] == "VISIT"] == names
    assert [row["kind"] for row in first["activities"]] == ["VISIT", "REST", "TRANSFER", "VISIT", "REST", "MEAL"]
    assert [row["duration_minutes"] for row in first["activities"]] == [60, 20, 40, 60, 20, 60]
    assert [(row["origin"], row["destination"], row["duration_minutes"]) for row in second["activities"]
            if row["kind"] == "TRANSFER"] == [("Xóm Mẫu", "Bến Lá", None), ("Bến Lá", "Bãi Lụa", None)]
    assert second["time_budget"] == {"planned_activity_minutes": 220, "estimated_transfer_minutes": 60,
                                     "estimated_buffer_minutes": 12, "transfer_status": "ESTIMATE_ONLY",
                                     "total_estimated_minutes": 292}
    assert first["time_budget"]["total_estimated_minutes"] == 268
    assert candidate["total_estimated_minutes"] == 560
    assert len(routes) == 2
    text = proposal_schedule_text(result)
    assert "tính trong tổng đường bộ" in text and "tổng dự kiến 292 phút" in text
    assert "đường bộ ước tính 60 phút" in text and "Nghỉ tại Bến Lá (20 phút)" in text


def test_unknown_transfers_stay_unpriced_and_replacement_stays_out_of_total():
    places = [{"name": "Bãi Lụa"}, {"name": "Bến Lá"}]
    days = [{"day": i, "places": [place]} for i, place in enumerate(places, 1)]
    routes = [
        {"day": 1, "proposed_visits": [{"anchor": "Bãi Lụa", "name": "Nhà trưng bày mẫu"}],
         "proposed_alternative": {"anchor": "Bãi Lụa", "name": "Xưởng mẫu"}},
        {"day": 2, "interday_transfer_unknown": True, "estimated_drive_minutes": 40, "routing_confidence": "ESTIMATE"},
    ]
    impacts = [{"day": 1, "forecast_dates": ["2094-02-01"], "forecast_basis": "calendar_date", "level": "LOW"}]
    plan = JourneyIntelligenceEngine().build_tour_intelligence(
        "Mẫu", "Lập tour mẫu 2 ngày", days, places, route=routes, weather_impact=impacts)
    chosen = selected_candidate(plan)
    first, second = chosen["daily_plan"]
    assert first["conditional_alternative"] == {
        "replace_activity_order": 1, "label": "Xưởng mẫu",
        "condition": "Xác nhận giờ hoạt động, thời lượng và khả năng tiếp cận trước khi thay điểm.",
        "duration_minutes": None, "status": "NEEDS_CONFIRMATION", "included_in_total": False,
    }
    assert len(first["activities"]) == 2 and first["time_budget"]["total_estimated_minutes"] == 150
    assert second["activities"][0]["kind"] == "TRANSFER" and second["activities"][0]["duration_minutes"] is None
    assert second["time_budget"]["transfer_status"] == "REQUIRES_CONFIRMATION"
    assert second["time_budget"]["total_estimated_minutes"] is None and chosen["total_estimated_minutes"] is None
    assert "tổng ngày chờ xác nhận" in proposal_schedule_text({"tour_intelligence": plan})


def test_supplied_windows_keep_source_order_and_exclude_unselected_or_unknown_time():
    source = ("08:00–09:00: Xe đón đoàn.\n08:40–09:20: Ăn sáng.\n09:25–10:25: Tham quan nhà mẫu hoặc vườn mẫu.\n"
              "10:30: Nghỉ ngơi.\n23:00–02:00: Tàu hỏa.")
    raw = "Ngày 1\n" + source
    with patch("journey_operations._candidate_name_index", return_value={}):
        operations = review_schedule(raw, [{"day": 1, "text": source, "places": []}])
    day = operations["days"][0]
    assert day["source_text"] == source
    assert [event["start"] for event in day["events"]] == ["08:00", "08:40", "09:25", "10:30", "23:00"]
    assert [event["duration_minutes"] for event in day["events"]] == [60, 40, 60, None, None]
    assert day["time_budget"] == {"fixed_window_minutes": 80, "unbounded_required_items": 2,
                                 "choice_or_optional_items": 1, "overlapping_fixed_windows": True,
                                 "total_confirmed_minutes": None}
    assert "chiếm 80 phút trong chương trình" in guide_decision_answer({"operations": operations})


def test_partial_user_programme_never_gets_replaced_by_unsourced_visit_minutes():
    place = {"name": "Bãi Lụa"}
    source = "09:30–10:15: Tham quan khu mẫu."
    days = [{"day": 1, "places": [place], "day_assignment": "SUPPLIED", "text": source}]
    plan = JourneyIntelligenceEngine().build_tour_intelligence("Mẫu", "Ngày 1\n" + source, days, [place])
    day = selected_candidate(plan)["daily_plan"][0]
    assert len(day["activities"]) == 1 and day["activities"][0]["duration_minutes"] == 45
    assert day["activities"][0]["start"] == "09:30" and day["activities"][0]["end"] == "10:15"
    assert day["time_budget"]["fixed_window_minutes"] == 45
    assert "45 phút theo khung giờ gốc" in proposal_schedule_text({"tour_intelligence": plan})


def test_chat_returns_the_selected_schedule_and_labels_unavailable_transfer(journey_client, monkeypatch):
    import app

    send, _ = journey_client
    labels = ("Bãi Lụa", "Bến Lá")
    locations = {label: {"name": label, "lat": None, "lon": None, "entity_id": f"test:chat-{i}"}
                 for i, label in enumerate(labels)}
    monkeypatch.setattr(app.engine, "_exact_place", locations.get)
    result = send("Lập tour Bãi Lụa → Bến Lá 2 ngày")
    selected = selected_candidate(result["tour_intelligence"])
    assert [day["anchors"] for day in selected["daily_plan"]] == [[labels[0]], [labels[1]]]
    assert selected["total_estimated_minutes"] is None
    assert "Lịch đề xuất theo thứ tự thực hiện" in result["answer"]
    assert "Di chuyển Bãi Lụa → Bến Lá (chờ xác nhận thời lượng)" in result["answer"]
