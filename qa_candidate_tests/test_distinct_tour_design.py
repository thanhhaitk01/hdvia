"""Different tour designs must supply different actionable planning policies.
No provider, persistent memory, or production execution.
"""
from copy import deepcopy
from journey_engine import JourneyIntelligenceEngine


def test_designs_are_distinct_and_preserve_explicit_stops():
    places=[{"name":"Huế"},{"name":"Hội An"}]
    days=[{"day":1,"places":[places[0]]},{"day":2,"places":[places[1]]}]
    before=deepcopy((days,places))
    result=JourneyIntelligenceEngine(weather_provider=lambda p:[]).build_tour_intelligence(
        "Tour mẫu","Tour 2 ngày, đi bộ ít",days,places)
    candidates=result["candidates"]
    assert len(candidates)==5
    assert len({c["daily_plan"][0]["design_instruction"] for c in candidates})==5
    assert len({c["tradeoff"] for c in candidates})==5
    for candidate in candidates:
        assert [d["anchors"] for d in candidate["daily_plan"]]==[["Huế"],["Hội An"]]
        assert all(d["design_instruction"] in d["instruction"] for d in candidate["daily_plan"])
        assert candidate["comparison_checks"]
        assert candidate["constraint_review"]["cost_verified"] is False
        assert candidate["constraint_review"]["duration_verified"] is False
        assert candidate["constraint_review"]["safety_confirmed"] is False
        assert candidate["status"]=="PROPOSAL"
    assert (days,places)==before
    assert result["selected"]=="ADAPTIVE_PACE"
