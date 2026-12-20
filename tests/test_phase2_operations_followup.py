from unittest.mock import patch

import pytest

from chat_context import operational_followup
from journey_operations import guide_decision_answer, review_schedule
from tour_briefing import attach_tour_briefing, incomplete_forecast_plan


@pytest.mark.parametrize("forecast", [
    {"forecast_dates": ["2094-02-02"], "forecast_missing_places": ["Điểm Mẫu"], "level": "UNKNOWN"},
    {"forecast_dates": ["2094-02-02"], "incomplete_metric_places": ["Điểm Mẫu"], "level": "LOW"},
    {"forecast_dates": ["2094-02-01"], "level": "LOW"},
])
def test_incomplete_forecast_requires_confirmation_across_guide_surfaces(forecast):
    day = {"day": 2, "date": "2094-02-02", "places": ["Điểm Mẫu"], "operational_profile": {
        "alternatives": [{"trigger": "Thay tuyến", "plan_b": "ROUTINE_REROUTE", "plan_c": "OTHER_ROUTE"}]}}
    result = {"operations": {"kind": "SUPPLIED_TOUR", "days": [day]},
              "weather_impact": [{"day": 2, "action": "STALE_ALL_CLEAR", **forecast}],
              "plan_b": [{"day": 2, "action": "STALE_REROUTE"}]}
    attach_tour_briefing(result, {})
    plan = incomplete_forecast_plan(2)
    expected = [plan["action"], plan["plan_c"]]
    assert day["guide_briefing"]["handoff"]["conditional_backup"] == expected
    for text in (guide_decision_answer(result), operational_followup("Ngày 2 dự phòng thời tiết?", result)["answer"]):
        assert all(message in text for message in expected)
        assert not any(stale in text for stale in ("STALE_ALL_CLEAR", "STALE_REROUTE", "ROUTINE_REROUTE"))


@pytest.mark.parametrize(("arriving_event", "departing_event", "expected"), [
    ("08:00–09:00: Xe Bến Sương → Xóm Mẫu.", "08:00–09:00: Xe Bãi Mơ → Bến Sương.", True),
    ("08:00–09:00: Xe Bến Sương → Xóm Mẫu.", "08:00–09:00: Xe Xóm Mẫu → Bến Sương.", False),
    ("08:00–09:00: Xe Bến Sương → Xóm Mẫu.", "08:00–09:00: Xe Bãi Mơ → Bến Sương tùy chọn.", False),
    ("23:00–01:00: Xe Bến Sương → Xóm Mẫu.", "08:00–09:00: Xe Bãi Mơ → Bến Sương.", False),
])
def test_interday_handoff_uses_only_explicit_ordered_leg_endpoints(arriving_event, departing_event, expected):
    texts = [arriving_event, departing_event]
    places = [{"name": label, "entity_id": f"test:{i}"} for i, label in enumerate(("Bến Sương", "Xóm Mẫu", "Bãi Mơ"))]
    raw = "\n".join(f"Ngày {i}\n{event}" for i, event in enumerate(texts, 1))
    days = [{"day": i, "text": event, "places": places} for i, event in enumerate(texts, 1)]
    with patch("journey_operations._candidate_name_index", return_value={}):
        result = {"operations": review_schedule(raw, days, "2094-02-01")}
    issues = [i for i in result["operations"]["issues"] if i["code"] == "INTERDAY_CONNECTION_REVIEW"]
    assert bool(issues) is expected
    if not expected:
        return
    assert len(issues) == 1 and issues[0]["day"] == 2
    message = issues[0]["message"]
    assert "Xóm Mẫu" in message and "Bãi Mơ" in message and "xác nhận" in message
    assert message in guide_decision_answer(result)
    attach_tour_briefing(result, {})
    earlier, later = result["operations"]["days"]
    assert message not in earlier["guide_briefing"]["handoff"]["before"]
    assert message in later["guide_briefing"]["handoff"]["before"]
