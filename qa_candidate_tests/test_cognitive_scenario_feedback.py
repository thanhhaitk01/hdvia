"""Scenario scope must reach the existing feedback and reliability paths."""
import copy
import pytest
from cognitive_control import attach
from knowledge_gap_engine import KnowledgeGapEngine
from chat_context import answer_reliability_notice, relevant_suggestions


def scenario():
    return {
        "question": "Điều chỉnh tour Huế cho khách lớn tuổi, ăn chay, ngân sách hạn chế",
        "intent": "ITINERARY",
        "answer": "Chương trình tham khảo đã được tổng hợp.",
        "confidence": "HIGH",
        "data_status": "VERIFIED",
        "sources": ["fixture"],
        "places": [{"name": "Huế"}],
        "place": "Huế",
        "days": [{"day": 1}],
    }


def test_missing_scenario_requirements_reach_existing_gap_engine():
    record = scenario()
    # Even a stale audit claiming complete coverage must not conceal a gap.
    record["central_nervous_system"] = {"cognitive_control": {
        "status": "COVERAGE_PRESENT", "coverage_unknown": []}}
    before = copy.deepcopy(record)
    gaps = KnowledgeGapEngine().from_record(record)
    assert any("MISSING_REQUESTED_SCOPE" in g["reason"] for g in gaps)
    assert record == before


def test_traceable_legacy_scope_does_not_add_spurious_scenario_gap():
    record = scenario()
    record["knowledge_evidence"] = [
        {"status": "VERIFIED", "source": "fixture", "subject": "Huế",
         "claim_key": dim, "fact": "Dữ liệu kiểm thử phạm vi"}
        for dim in ("accessibility", "food", "price")
    ]
    gaps = KnowledgeGapEngine().from_record(record)
    assert not any("MISSING_REQUESTED_SCOPE" in g["reason"] for g in gaps)


def test_scenario_notice_and_suggestion_boundary():
    record = scenario()
    cns = attach({}, record["question"], record["intent"], [], record["places"], record)
    record["central_nervous_system"] = cns
    before = copy.deepcopy(record)
    notice = answer_reliability_notice(record)
    assert all(x in notice for x in ("khả năng tiếp cận", "nhu cầu ăn uống", "ngân sách"))
    assert relevant_suggestions(record, record["question"]) == []
    assert record == before


@pytest.mark.parametrize("malformed", [None, {}, {"scenario_requirements": [None, {}, "unknown"]}])
def test_no_notice_for_malformed_scenario(malformed):
    record = scenario()
    record["central_nervous_system"] = {"cognitive_control": {
        "status": "NEEDS_REVIEW", "coverage_unknown": ["price"],
        "problem_structure": malformed}}
    assert answer_reliability_notice(record) == ""
