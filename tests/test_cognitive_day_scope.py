import pytest
from cognitive_control import plan, review


def audit(query, result, primary="WEATHER", subjects=("Huế",)):
    places = [{"name": name} for name in subjects]
    result = {"answer": "Dữ liệu kiểm thử", "places": places, **result}
    return review(plan(query, primary, [], places), result)


def data():
    return {"days": [{"day": 1, "places": ["Huế"], "distance_km": 10, "routing_confidence": "LIVE"},
                     {"day": 2, "places": ["Huế"], "distance_km": 20, "routing_confidence": "LIVE"}],
            "operations": {"days": [{"day": 1, "date": "2027-01-01"}, {"day": 2, "date": "2027-01-02"}]},
            "weather": {"Huế": [{"date": "2027-01-01", "rain": 0}]}}


@pytest.mark.parametrize("q", ["ngày 2/1/2027", "ngày 2 tháng 1", "tour 2 ngày"])
def test_calendar_and_duration_not_ordinal(q):
    assert plan(q, "WEATHER", [], [])["day_refs"] == []


def test_ordinal_forms():
    assert plan("Ngày 02 và day 3", "WEATHER", [], [])["day_refs"] == [2, 3]


def test_other_day_weather_not_coverage():
    assert audit("thời tiết ngày 2", data())["coverage_unknown"] == ["weather"]


def test_correct_day_weather_zero_is_coverage():
    d = data(); d["weather"]["Huế"].append({"date": "2027-01-02", "rain": 0})
    a = audit("thời tiết ngày 2", d)
    assert a["coverage_present"] == ["weather"] and a["verified_truth"] is False


def test_day_requires_calendar_mapping():
    d = data(); d.pop("operations")
    assert audit("thời tiết ngày 1", d)["coverage_unknown"] == ["weather"]


def test_all_places_on_day_need_forecasts():
    d = data(); d["days"][0]["places"].append("Hội An")
    assert audit("thời tiết ngày 1", d, subjects=("Huế", "Hội An"))["coverage_unknown"] == ["weather"]


def test_missing_day_route_not_covered():
    d = data(); d["days"].pop()
    assert audit("khoảng cách ngày 2", d, "ROUTE")["coverage_unknown"] == ["route"]


def test_route_other_day_does_not_block_selected_day():
    d = data(); d["days"][0]["distance_km"] = None
    assert audit("khoảng cách ngày 2", d, "ROUTE")["coverage_present"] == ["route"]


def test_duplicate_day_is_ambiguous():
    d = data(); d["days"].append(d["days"][0])
    assert audit("khoảng cách ngày 1", d, "ROUTE")["coverage_unknown"] == ["route"]


def test_unscoped_verified_claim_not_day_evidence():
    d = data(); d["knowledge_evidence"] = [{"status": "VERIFIED", "subject": "Huế", "source": "catalog", "fact": "Dự báo", "claim_key": "weather"}]
    assert audit("thời tiết ngày 2", d)["coverage_unknown"] == ["weather"]
