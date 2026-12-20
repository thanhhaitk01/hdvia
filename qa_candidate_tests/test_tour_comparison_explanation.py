"""Expose existing scenario decisions without asserting operational feasibility."""
from copy import deepcopy
from journey_operations import guest_guidance_text


def test_weather_risk_explained_even_without_guest_tasks():
    result={"tour_intelligence":{"selected":"WEATHER_SAFE","comparison":{
        "weather_risk_days":[3,2,2],"weather_incomplete":True,
        "official_alert_hold":False}}}
    before=deepcopy(result)
    answer=guest_guidance_text(result)
    assert "Ngày 2, 3" in answer
    assert "chi phí trước khi chốt" in answer
    assert "Chưa đủ dự báo" in answer
    assert result==before


def test_official_hold_overrides_adaptive_design():
    result={"tour_intelligence":{"selected":"ADAPTIVE_PACE","comparison":{
        "official_alert_hold":True,"weather_risk_days":[2]}},
        "pre_tour_brief":{"guest_requirements":[{"task":"Xác nhận lối vào",
        "status":"NEEDS_CONFIRMATION"}]}}
    answer=guest_guidance_text(result)
    assert "Chưa chọn phương án" in answer
    assert "Xác nhận lối vào" in answer
    assert "ưu tiên phương án linh hoạt" not in answer
    assert "Ưu tiên phương án có thời gian nghỉ" not in answer


def test_no_weather_or_guest_diagnostics_keeps_old_response():
    assert guest_guidance_text({})==""
    assert guest_guidance_text({"tour_intelligence":{"status":"SUPPLIED_TOUR"}})==""
