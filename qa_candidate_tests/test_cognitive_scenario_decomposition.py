"""Cognitive Core phase one: test new scenarios without providers or storage."""
import pytest
from cognitive_control import plan, review, attach


@pytest.mark.parametrize("question,expected", [
    ("Điều chỉnh tour Huế, trời mưa, khách lớn tuổi, ăn chay, một điểm đóng cửa và ngân sách hạn chế",
     {"weather", "accessibility", "food", "opening_hours", "price"}),
    ("Lập tour cho khách cao tuổi, cần suất chay và giới hạn chi phí",
     {"accessibility", "food", "price"}),
    ("Nếu mưa lớn thì đổi lịch, khách dùng xe lăn và cần đổi xe",
     {"weather", "accessibility", "transport"}),
    ("Tìm phương án vì khách sạn hết phòng và trễ chuyến",
     {"accommodation", "transport"}),
])
def test_scenario_decomposition_retains_constraints(question, expected):
    baseline = plan(question, "ITINERARY", [], [{"name": "Huế"}])
    assert set(baseline["scenario_requirements"]) == expected
    assert set(baseline["requested"]) == expected | {"itinerary"}
    payload = {"answer": "Chương trình tham khảo", "places": [{"name": "Huế"}],
               "days": [{"day": 1}], "data_status": "PARTIAL"}
    before = repr(payload)
    audit = attach({}, question, "ITINERARY", [], [{"name": "Huế"}], payload)["cognitive_control"]
    structure = audit["problem_structure"]
    assert expected <= set(audit["coverage_unknown"])
    assert set(structure["review_order"]) == set(audit["coverage_unknown"])
    assert structure["decision_state"] == "HOLD_FOR_EVIDENCE_REVIEW"
    assert structure["strategy"] == "DECOMPOSE_AND_COMPARE"
    assert structure["verified_truth"] is False
    assert structure["execution_authorized"] is False
    assert structure["publication_authorized"] is False
    assert structure["solution_executed"] is False
    assert audit["provider_calls"] == 0
    assert repr(payload) == before


def test_stable_historical_question_does_not_infer_operational_constraints():
    baseline = plan("Lịch sử ngân sách xây dựng và văn hóa ăn chay thời xưa",
                    "HISTORY", [], [{"name": "Huế"}])
    assert baseline["requested"] == ["history"]
    assert baseline["scenario_requirements"] == []


def test_hypothetical_conditions_are_not_facts_or_clearance():
    q = "Điều chỉnh tour nếu điểm đóng cửa và khách ăn chay"
    audit = attach({}, q, "PLAN_B", [], [], {"answer": "Tham khảo"})["cognitive_control"]
    structure = audit["problem_structure"]
    assert structure["review_order"].index("opening_hours") < structure["review_order"].index("plan_b")
    assert structure["decision_state"] == "HOLD_FOR_EVIDENCE_REVIEW"
    assert not structure["verified_truth"]


def test_unverified_service_evidence_does_not_resolve_scenario():
    q = "Điều chỉnh tour vì ngân sách hạn chế"
    baseline = plan(q, "ITINERARY", [], [{"name": "Huế"}])
    audit = review(baseline, {"answer": "Tham khảo", "days": [{"day": 1}],
                  "places": [{"name": "Huế"}],
                  "knowledge_evidence": [{"status": "CANDIDATE", "source": "fixture",
                     "fact": "Giá tham khảo", "subject": "Huế", "claim_key": "PRICE"}]})
    assert "price" in audit["coverage_unknown"]
