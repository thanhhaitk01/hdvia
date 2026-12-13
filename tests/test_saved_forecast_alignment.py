import pytest
from chat_context import operational_followup


def saved_tour(day_date, forecast_dates, action="FORECAST_ACTION"):
    return {"operations": {"kind": "SUPPLIED_TOUR", "days": [{"day": 2, "date": day_date}]},
            "weather_impact": [{"day": 2, "action": action, "forecast_dates": forecast_dates}]}


@pytest.mark.parametrize("day_date, dates, action, visible", [
    ("2026-12-20", ["2026-12-20"], "FORECAST_ACTION", True),
    ("2026-12-20", ["2026-12-20", "2026-12-20"], "FORECAST_ACTION", True),
    ("2026-12-20", ["2026-12-19"], "FORECAST_ACTION", False),
    ("2026-12-20", ["2026-12-20", "2026-12-19"], "FORECAST_ACTION", False),
    ("2026-12-20", [], "FORECAST_ACTION", False),
    ("2026-12-20", None, "FORECAST_ACTION", False),
    ("2026-12-20", "2026-12-20", "FORECAST_ACTION", False),
    (None, ["2026-12-20"], "FORECAST_ACTION", False),
    ("2026-02-30", ["2026-02-30"], "FORECAST_ACTION", False),
    ("2026-12-20", ["2026-12-20"], "", False),
])
def test_saved_forecast_requires_exact_day(day_date, dates, action, visible):
    result = operational_followup("Ngày 2 thời tiết thế nào?", saved_tour(day_date, dates, action))
    answer = result["answer"]
    assert result["data_status"] == "REFERENCE"
    assert ("FORECAST_ACTION" in answer) is visible
    if visible:
        assert "Ngày dự báo trong hồ sơ: " + day_date in answer
    else:
        assert "Chưa có đánh giá thời tiết đúng ngày" in answer
        assert "Ngày dự báo trong hồ sơ:" not in answer


def test_conditional_does_not_present_saved_forecast():
    result = operational_followup("Ngày 2 nếu mưa thì sao?", saved_tour("2026-12-20", ["2026-12-20"]))
    assert "tình huống giả định" in result["answer"]
    assert "FORECAST_ACTION" not in result["answer"]


def test_official_alert_path_stays_separate():
    journey = saved_tour("2026-12-20", ["2026-12-19"])
    journey["weather_impact"][0]["official_messages"] = ["OFFICIAL_ALERT"]
    journey["plan_b"] = [{"day": 2, "official_alerts": [{"source_url": "https://example.invalid/alert"}],
                           "action": "ALERT_ACTION", "plan_c": "ALERT_PLAN_C"}]
    result = operational_followup("Ngày 2 thời tiết thế nào?", journey)
    assert "OFFICIAL_ALERT" in result["answer"]
    assert "FORECAST_ACTION" not in result["answer"]
    assert result["sources"] == ["https://example.invalid/alert"]
