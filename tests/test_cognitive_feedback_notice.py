import pytest
from chat_context import answer_reliability_notice, relevant_suggestions


def response(audit=None, status="VERIFIED"):
    result = {"answer": "Thông tin kiểm thử đã được tổng hợp.", "data_status": status,
              "intent": "ITINERARY", "places": [{"name": "Huế"}],
              "days": [{"day": 2}], "weather": {"Huế": [{"rain": 0}]}}
    if audit is not None:
        result["central_nervous_system"] = {"cognitive_control": audit}
    return result


@pytest.mark.parametrize("dimension", ["weather", "route", "distance", "itinerary"])
def test_scoped_gap_is_visible_and_suppresses_suggestions(dimension):
    r = response({"status": "NEEDS_REVIEW", "day_scope_requested": True,
                  "coverage_unknown": [dimension]})
    assert "ngày hoặc điểm đến" in answer_reliability_notice(r)
    assert relevant_suggestions(r, "Ngày 2") == []
    assert r["data_status"] == "VERIFIED"  # notice never changes evidence


def test_typed_conflict_is_visible_even_when_legacy_status_is_verified():
    r = response({"status": "NEEDS_REVIEW", "typed_review": {"conflict_count": 2}})
    assert "mâu thuẫn" in answer_reliability_notice(r)
    assert relevant_suggestions(r, "Huế") == []


@pytest.mark.parametrize("audit", [None, {"status": "AUDIT_UNAVAILABLE"},
    {"status": "COVERAGE_PRESENT", "day_scope_requested": True},
    {"status": "NEEDS_REVIEW", "coverage_unknown": ["weather"]},
    {"status": "NEEDS_REVIEW", "day_scope_requested": True, "coverage_unknown": [None, {}, "history"],
     "typed_review": {"conflict_count": True}}])
def test_generic_or_malformed_audit_does_not_create_false_warning(audit):
    r = response(audit)
    assert answer_reliability_notice(r) == ""


def test_legacy_unknown_still_warns():
    assert "chưa đủ căn cứ" in answer_reliability_notice(response(status="UNKNOWN"))


def test_empty_answer_does_not_gain_notice():
    r = response({"status": "NEEDS_REVIEW", "typed_review": {"conflict_count": 1}})
    r["answer"] = ""
    assert answer_reliability_notice(r) == ""
