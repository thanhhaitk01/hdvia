"""Exercise the actual existing journey proposal selector without live calls."""
from copy import deepcopy
from journey_engine import JourneyIntelligenceEngine


def inputs():
    places=[{"name":"Huế"}]
    return [{"day":1,"places":places},{"day":2,"places":places}],places


def impact(day, level="LOW", **kwargs):
    return {"day":day,"level":level,"forecast_basis":"calendar_date",
            "forecast_dates":["2027-01-0"+str(day)],**kwargs}


def run(raw, impacts):
    days,places=inputs()
    before=deepcopy((days,places,impacts))
    result=JourneyIntelligenceEngine(weather_provider=lambda p:[]).build_tour_intelligence(
        "Tour Huế", raw, days, places, weather_impact=impacts)
    assert (days,places,impacts)==before
    assert result["comparison"]["confirmed_feasible"] is False
    assert result["comparison"]["cost_verified"] is False
    assert result["comparison"]["duration_verified"] is False
    assert result["comparison"]["safety_confirmed"] is False
    return result


def test_weather_change_changes_proposal_not_day_structure():
    normal=run("Tour Huế 2 ngày",[impact(1),impact(2)])
    changed=run("Tour Huế 2 ngày",[impact(1),impact(2,"HIGH")])
    assert normal["selected"]=="EXPERIENCE"
    assert changed["selected"]=="WEATHER_SAFE"
    assert changed["comparison"]["weather_risk_days"]==[2]
    assert changed["status"]=="REVIEW_REQUIRED"
    chosen=next(x for x in changed["candidates"] if x["style"]==changed["selected"])
    assert [x["day"] for x in chosen["daily_plan"]]==[1,2]
    assert "phương án thay thế" in chosen["daily_plan"][1]["instruction"]
    assert "phương án thay thế" not in chosen["daily_plan"][0]["instruction"]


def test_weather_and_explicit_pace_both_retained():
    result=run("Tour Huế 2 ngày, ít đi bộ",[impact(1),impact(2,"HIGH")])
    assert result["selected"]=="ADAPTIVE_PACE"
    chosen=next(x for x in result["candidates"] if x["style"]==result["selected"])
    assert "nghỉ xen kẽ" in chosen["daily_plan"][1]["instruction"]
    assert "phương án thay thế" in chosen["daily_plan"][1]["instruction"]
    assert not chosen["constraint_review"]["unaddressed_design_constraints"]


def test_official_alert_prevents_style_selection():
    result=run("Tour Huế 2 ngày",[impact(1),impact(2,official_alerts=[{"fixture":True}])])
    assert result["selected"]=="NONE"
    assert result["status"]=="REVIEW_REQUIRED"
    assert result["comparison"]["official_alert_hold"] is True


def test_missing_or_unmapped_weather_is_not_a_clearance():
    result=run("Tour Huế 2 ngày",[impact(1),impact(2,forecast_basis="forecast_slot")])
    assert result["comparison"]["weather_incomplete"] is True
    assert result["status"]=="REVIEW_REQUIRED"


def test_other_day_signal_does_not_change_selection():
    result=run("Tour Huế 2 ngày",[impact(1),impact(2),impact(3,"HIGH")])
    assert result["selected"]=="EXPERIENCE"
    assert result["comparison"]["weather_risk_days"]==[]


def test_legacy_design_only_ready_is_not_weather_clearance():
    # None means the caller asked only to create design proposals.
    # [] means the operational caller attempted weather evaluation but lacks data.
    design=run("Tour Huế 2 ngày", None)
    operational=run("Tour Huế 2 ngày", [])
    assert design["status"]=="READY"
    assert operational["status"]=="REVIEW_REQUIRED"
    assert design["comparison"]["weather_incomplete"] is True
    assert operational["comparison"]["weather_incomplete"] is True


def test_combined_constraints_keep_scope_and_explain_decision():
    from journey_operations import guest_guidance_text
    result=run("Tour Huế 2 ngày, ít đi bộ",[impact(1),impact(2,"HIGH")])
    chosen=next(x for x in result["candidates"] if x["style"]==result["selected"])
    assert chosen["style"]=="ADAPTIVE_PACE"
    assert [x["weather_adjustment_required"] for x in chosen["daily_plan"]]==[False,True]
    assert all(x["guest_checks"] for x in chosen["daily_plan"])
    assert chosen["tradeoff"] and chosen["comparison_checks"]
    answer=guest_guidance_text({"tour_intelligence":result,
        "pre_tour_brief":{"guest_requirements":result["guest_requirements"]}})
    assert "Ngày 2:" in answer and "Ngày 1:" not in answer
    assert "chi phí trước khi chốt" in answer
    assert "chưa chốt giờ nghỉ" in answer
    assert "Chuẩn bị theo nhu cầu đoàn khách" in answer
