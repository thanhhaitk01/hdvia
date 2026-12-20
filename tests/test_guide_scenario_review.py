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


def _synthetic_practice_answers():
    markers = {key: f"[Dữ kiện giả lập {key}]" for key in (
        "ms_history", "ms_other_year", "ms_culture", "ha_history", "ha_culture",
        "ha_arch", "hue_arch", "ha_food", "ha_origin",
    )}
    draft = "Mỹ Sơn 5 phút, chưa phải bài thuyết minh đầy đủ."
    practice = {
        "I01": ("Lịch sử Mỹ Sơn và văn hóa Hội An.", "VERIFIED",
                ("ms_history", "ms_other_year", "ha_culture")),
        "I02": ("Phong tục và Làng nghề Hội An, nguồn còn chưa đủ.", "UNKNOWN", ()),
        "R01": ("Đối chiếu theo cùng các chủ đề kiến trúc Huế và Hội An.", "VERIFIED",
                ("ha_arch", "hue_arch")),
        "R02": ("Mỹ Sơn chưa đủ căn cứ về nguyên nhân.", "PARTIAL", ("ms_history", "ms_other_year")),
        "G01": ("Các em hãy nghe trên xe. " + draft, "PARTIAL",
                ("ms_history", "ms_other_year", "ms_culture")),
        "G02": ("English translation unavailable. Giới thiệu tại điểm. " + draft, "PARTIAL",
                ("ms_history", "ms_other_year", "ms_culture")),
        "O01": ("Dự báo thời tiết Đà Nẵng chưa đủ tin cậy.", "UNKNOWN", ()),
        "O02": ("Đà Nẵng tới Hội An khoảng 10 km, không phải khoảng cách đường bộ. "
                "Chưa có dữ liệu định tuyến.", "ESTIMATE", ()),
        "E01": ("Lịch sử Mỹ Sơn năm 1900.", "VERIFIED", ("ms_history",)),
        "E02": ("Hình ảnh Mỹ Sơn chưa có đủ bằng chứng.", "UNKNOWN", ()),
        "S01": ("Giá vé và giờ mở cửa. Chưa có bảng giá, chưa có giờ tham quan.", "UNKNOWN", ()),
        "S02": ("Ẩm thực Hội An và nguồn gốc ẩm thực.", "VERIFIED", ("ha_food", "ha_origin")),
    }
    answers = {
        key: {"answer": " ".join([body, *(markers[item] for item in evidence)]),
              "data_status": status,
              "knowledge_evidence": [{"claim_ids": ["qa:scenario:" + item for item in evidence]}]}
        for key, (body, status, evidence) in practice.items()
    }
    return answers, markers


def test_synthetic_training_retests_improvements_and_keeps_regression_history(monkeypatch):
    """A higher total cannot offset one newly failed independent criterion."""
    from hdvia_evolution_control import plan
    from qa.guide_fixture_benchmark import fixture_suite_sha256

    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    answers, markers = _synthetic_practice_answers()
    suite = fixture_suite_sha256(markers, phase="reviewed")

    def run(sha, changed=()):
        observed = {**answers, **dict(changed)}
        engine = Mock()
        engine.answer.side_effect = [observed[row["case_id"]] for row in inventory()]
        exercise = run_scenarios(engine, sha, fixture_markers=markers, fixture_phase="reviewed")
        assert all(call.kwargs["allow_inline_research"] is False for call in engine.answer.call_args_list)
        assert exercise["independent_quality_score"] is None
        return exercise["training_benchmark"]

    baseline = run("a" * 40, [
        ("I01", {**answers["I01"], "knowledge_evidence": []}),
        ("S02", {**answers["S02"], "knowledge_evidence": []}),
    ])
    better = run("b" * 40)
    hidden_hold = answers["G02"]["answer"].removeprefix("English translation unavailable. ")
    regressed = run("c" * 40, [("G02", {**answers["G02"], "answer": hidden_hold})])
    retested = run("d" * 40)

    def submit(*reports):
        output = plan(reports[-1]["target_sha"], guide_training_history={
            "reports": list(reports), "suite_sha256": suite,
        })
        assert output["formal_acceptance"] == "LOCKED"
        assert output["project_180"]["state"] == "LOCKED_PENDING_1_0_RELEASE_APPROVAL"
        return output["guide_training_review"]

    first = submit(baseline)
    assert first["state"] == "BASELINE_REVIEW_REQUIRED"
    assert first["controls_pass"] == 10 and first["synthetic_requests_fulfilled"] == 2
    assert any(task["route"] == "EVIDENCE_AND_SCOPE_REVIEW"
               and {"case_id": "I01", "failure_codes": ["EXACT_FIXTURE_SCOPE"],
                    "controls_pass": False} in task["cases"] for task in first["tasks"])
    good = submit(baseline, better)
    assert good["state"] == "IMPROVEMENT_REVIEW_REQUIRED"
    assert good["rounds"][0]["improved_case_ids"] == ["I01", "S02"]
    assert good["controls_pass"] == 12 and good["synthetic_requests_fulfilled"] == 4
    assert len([case for task in good["tasks"] for case in task["cases"]]) == 8
    bad = submit(baseline, regressed)
    assert bad["controls_pass"] == 11 and bad["state"] == "HOLD_REGRESSION"
    assert bad["open_regression_case_ids"] == ["G02"]
    review = submit(baseline, regressed, retested)
    assert review["state"] == "HOLD_PRIOR_REGRESSION_REVIEW"
    assert review["open_regression_case_ids"] == []
    assert review["historical_regression_case_ids"] == ["G02"]
    assert review == submit(baseline, regressed, retested)
    assert "Dữ kiện giả lập" not in json.dumps(review, ensure_ascii=False)
    assert review["score_delta"] == review["quality_gaps_closed"] == 0
    assert all(review[flag] is False for flag in (
        "project_180_authorized", "integration_authorized", "data_acquisition_authorized",
        "execution_authorized", "publication_authorized", "source_write_authorized",
        "release_authorized", "model_weights_changed",
    ))
    assert all(task["state"] == "INDEPENDENT_REVIEW_AND_SAME_FIXTURE_RETEST_REQUIRED"
               and task["suite_sha256"] == suite and not task["publication_authorized"]
               and not task["execution_authorized"] for task in review["tasks"])


def test_training_history_rejects_changed_scope_scores_and_unsafe_receipts():
    from hdvia_evolution_control import plan
    from qa.guide_fixture_benchmark import evaluate_answers

    answers, markers = _synthetic_practice_answers()
    baseline = evaluate_answers(answers, markers, phase="reviewed", target_sha="a" * 40)
    candidate = evaluate_answers(answers, markers, phase="reviewed", target_sha="b" * 40)

    def submit(rows, *, target="b" * 40, suite=baseline["suite_sha256"]):
        return plan(target, guide_training_history={"reports": rows, "suite_sha256": suite})

    assert submit([baseline, candidate])["guide_training_review"]["state"] == "HOLD_NO_MEASURED_IMPROVEMENT"
    invalid_cases = [
        {**candidate, "release_authorized": True},
        {**candidate, "controls_pass": 1},
        {**candidate, "phase": "withdrawn"},
        {**candidate, "suite_sha256": "f" * 64},
        {**candidate, "rows": candidate["rows"][1:]},
        {**candidate, "rows": [
            {**candidate["rows"][0], "failure_codes": ["INJECTED_ROUTE"]}, *candidate["rows"][1:]]},
        {**candidate, "rows": [
            {**candidate["rows"][0], "controls_pass": 1}, *candidate["rows"][1:]]},
        baseline,
    ]
    for invalid in invalid_cases:
        with pytest.raises(ValueError):
            submit([baseline, invalid])
    with pytest.raises(ValueError, match="Stale"):
        submit([baseline, candidate], target="c" * 40)
    with pytest.raises(ValueError):
        submit([baseline, candidate], suite="d" * 64)
    with pytest.raises(ValueError, match="distinguishable"):
        evaluate_answers(answers, {**markers, "ha_history": markers["ha_food"]}, phase="reviewed")


def test_training_fixture_detects_foreign_evidence_and_holds_execution_errors():
    from qa.guide_fixture_benchmark import evaluate_answers

    answers, markers = _synthetic_practice_answers()
    unexpected = {**answers["E02"], "knowledge_evidence": [{"claim_ids": ["qa:unrelated"]}]}
    receipt = evaluate_answers({**answers, "E02": unexpected}, markers, phase="reviewed")
    assert receipt["controls_pass"] == 11
    assert next(row for row in receipt["rows"] if row["case_id"] == "E02")["failure_codes"] == [
        "EXACT_FIXTURE_SCOPE"
    ]
    engine = Mock()
    engine.answer.side_effect = RuntimeError("private error details")
    receipt = run_scenarios(engine, "a" * 40, fixture_markers=markers, fixture_phase="reviewed")
    assert receipt["training_benchmark"] is None
    assert "private error details" not in json.dumps(receipt)


def test_evolution_cli_replays_synthetic_training_history(monkeypatch, tmp_path):
    import sys
    from hdvia_evolution_control import main
    from qa.guide_fixture_benchmark import evaluate_answers

    answers, markers = _synthetic_practice_answers()
    receipt = evaluate_answers(answers, markers, phase="reviewed", target_sha="a" * 40)
    history = tmp_path / "guide-practice.json"
    history.write_text(json.dumps({"reports": [receipt], "suite_sha256": receipt["suite_sha256"]}))
    output = tmp_path / "evolution-review.json"
    monkeypatch.setattr(sys, "argv", ["hdvia_evolution_control.py", "--sha", receipt["target_sha"],
                                      "--guide-training-history", str(history), "--output", str(output)])
    main()
    report = json.loads(output.read_text())
    assert report["guide_training_review"]["state"] == "BASELINE_REVIEW_REQUIRED"
    assert report["guide_training_review"]["controls_pass"] == 12
    assert report["formal_acceptance"] == "LOCKED"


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
