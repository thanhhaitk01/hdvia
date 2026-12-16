from unittest.mock import Mock
import json
import pytest
from qa.guide_scenario_review import inventory, run_scenarios, digest


def test_guide_scenarios_are_fixed_and_do_not_certify_quality():
    cases=inventory()
    assert len(cases)==12 and len({r["case_id"] for r in cases})==12
    assert len({r["competency"] for r in cases})==6
    assert all(r["independent_criteria"] for r in cases)
    engine=Mock()
    engine.answer.return_value={"answer":"Synthetic placeholder; do not retain.",
                                 "intent":"UNKNOWN","data_status":"UNKNOWN"}
    report=run_scenarios(engine,"a"*40)
    assert report["suite_sha256"]==digest(cases)
    assert report["cases_evaluated"]==12
    assert engine.answer.call_count==12
    assert all(call.kwargs["allow_inline_research"] is False for call in engine.answer.call_args_list)
    assert all(row["state"]=="STRUCTURAL_GAP" for row in report["rows"])
    assert "Synthetic placeholder; do not retain." not in json.dumps(report)
    assert report["independent_quality_score"] is None
    assert all(item["score"] is None for item in report["rubric"])
    assert sum(item["weight"] for item in report["rubric"])==100
    for key in ("independent_evaluation_verified","runtime_verified","data_acquisition_authorized",
                "publication_authorized","release_authorized"):
        assert report[key] is False
    with pytest.raises(ValueError):
        run_scenarios(engine,"main")


def test_guide_scenario_execution_errors_remain_visible():
    engine=Mock()
    engine.answer.side_effect=RuntimeError("private error details")
    report=run_scenarios(engine,"a"*40)
    assert all(row["state"]=="EXECUTION_ERROR" for row in report["rows"])
    assert sum(group["execution_error"] for group in report["groups"].values())==12
    assert "private error details" not in json.dumps(report)


def test_legacy_guide_fallback_cannot_pass_delivery_review():
    from self_qa_loop import evaluate_case
    answer={"answer":"Hướng dẫn viên nên giới thiệu lịch sử và văn hóa Mỹ Sơn cho khách.",
            "intent":"GUIDE_SCRIPT","data_status":"REFERENCE"}
    grade=evaluate_case("Thuyết minh tại điểm Mỹ Sơn bằng tiếng Anh 5 phút","GUIDE",answer)
    assert not grade["ok"]
    assert "guide_delivery_contract" in grade["failures"]
    assert "GUIDE_TRACE_MISSING" in grade["quality_feedback"]["guide_delivery"]["gaps"]
    assert "OUTPUT_LANGUAGE_NOT_VERIFIED" in grade["quality_feedback"]["guide_delivery"]["gaps"]
