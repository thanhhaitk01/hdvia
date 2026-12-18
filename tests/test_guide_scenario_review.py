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


def test_compound_current_ticket_and_hours_keep_independent_held_fields():
    from conversation_engine import ConversationIntelligenceEngine
    from selfqa_feedback_loop import offline
    from self_qa_loop import evaluate_case
    query="Giá vé và giờ mở cửa Đại Nội Huế hiện tại"
    with offline():
        engine=ConversationIntelligenceEngine()
        result=engine.answer(query,allow_inline_research=False)
    assert result["intent"]=="CURRENT_STATUS"
    assert result["data_status"]=="UNKNOWN" and not result["knowledge_evidence"]
    assert set(result["query_contract"]["requested_dimensions"])=={"price","opening_hours","current"}
    assert set(result["routing"]["data_needs"])=={"official_price_or_service_live","official_hours_or_service_live"}
    scope=result["operational_scope"]
    assert scope["state"]=="HOLD_CURRENT_EVIDENCE"
    assert {row["field"] for row in scope["fields"]}=={"price","opening_hours"}
    assert all(row["status"]=="MISSING_CURRENT_EVIDENCE" for row in scope["fields"])
    assert len({row["entity_id"] for row in scope["fields"]})==1
    assert not scope["source_read_authorized"] and not scope["publication_authorized"]
    assert "Giá vé" in result["answer"] and "Giờ mở cửa" in result["answer"]
    qa=evaluate_case(query,"CURRENT",result)
    assert not qa["ok"] and "knowledge_gap_declared" in qa["failures"]
    assert not any(code.startswith("intent:") for code in qa["failures"])
    assert "LIVE_PROVIDER_AND_FRESHNESS_REVIEW" in qa["quality_feedback"]["repair_routes"]
