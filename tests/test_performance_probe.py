import json
from copy import deepcopy

import pytest
from flask import Response

from qa import performance_probe as probe


def test_required_itinerary_requires_all_days_and_order():
    def response(result, answer="3 ngày/chặng, 3 điểm.\n**Lộ trình:** Huế → Đà Nẵng → Hội An."):
        body = {"ok": True, "answer": answer, "result": result}
        return Response(json.dumps(body), status=200, content_type="application/json")

    days = [
        {"day": number, "places": [stop]}
        for number, stop in enumerate(probe.EXPECTED_ITINERARY, 1)
    ]
    assert probe.conversation_outcome(response({}), expected_stops=probe.EXPECTED_ITINERARY) == "EMPTY_RESULT"
    assert probe.conversation_outcome(response({"days": days[::-1]}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    assert probe.conversation_outcome(response({"days": days}), expected_stops=probe.EXPECTED_ITINERARY) == "OK"

    for extra in ("Hà Nội", "Đà Nẵng"):
        extra_days = [{**days[0], "places": [extra, "Huế"]}, *days[1:]]
        assert probe.conversation_outcome(response({"days": extra_days}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    assert probe.conversation_outcome(response({"days": {"1": days[0]}}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    places = [{"name": name} for name in ("Hà Nội", *probe.EXPECTED_ITINERARY)]
    assert probe.conversation_outcome(response({"days": days, "places": places}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    for answer in ("Chưa có đủ dữ liệu để lập hành trình.",
                   "3 ngày/chặng, 3 điểm.\n**Lộ trình:** Đà Nẵng → Huế → Hội An."):
        assert probe.conversation_outcome(response({"days": days}, answer), expected_stops=probe.EXPECTED_ITINERARY) == "INCONSISTENT_ANSWER"


def test_cli_fails_on_empty_required_result_and_preserves_report(tmp_path, monkeypatch):
    measurements = {
        name: {"n": 3, "outcomes": {"OK": 3}}
        for name, _, _ in probe.QUERIES
    }
    measurements["itinerary"] = {"n": 3, "outcomes": {"EMPTY_RESULT": 3}}
    result = {"conversation": measurements}
    result["required_conversation_failures"] = probe.required_conversation_failures(result)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(probe, "run", lambda: result)

    with pytest.raises(SystemExit, match="unusable results"):
        probe.main()

    report = json.loads((tmp_path / "performance-evidence" / "report.json").read_text())
    assert report["required_conversation_failures"] == {"itinerary": {"EMPTY_RESULT": 3}}


def _measurement(count, target=None, *, timing=False):
    def samples(n):
        return {"n": n, "p50_ms": 1.0, "p95_ms": 2.0, "max_ms": 3.0}
    row = {**samples(count), "target_ms": target, "outcomes": {"OK": count},
           "first_sample_ms": 2.0, "subsequent_samples": samples(count - 1)}
    if timing:
        row["server_timing"] = {name: samples(count) for name in ("app", "db_connect", "db_sql", "ai", "context", "analysis", "reference", "postprocess")}
    return row


@pytest.fixture
def complete_report():
    return {"mode": probe.LOCAL_MODE, "target_sha": "candidate", "cold_import_ms": 30,
            "sqlite_init_ms": 20, "home_server": _measurement(5, 2000),
            "health_server": _measurement(5, 2000), "parallel_home_5": _measurement(10),
            "dynamic_fallback": {"weather": _measurement(3, timing=True)},
            "intent_routing": {name: _measurement(5, 500) for name, _, _ in probe.QUERIES},
            "conversation": {name: _measurement(20, target * 1000, timing=True)
                             for name, _, target in probe.QUERIES}}


def test_gate_requires_complete_and_bounded_evidence(complete_report):
    assert probe.performance_gate_failures(complete_report, "candidate") == []
    assert probe.performance_gate_failures(complete_report, "different") == ["MODE_OR_SHA_MISMATCH"]
    for field, value, reason in (
        ("n", 19, "INCOMPLETE_SAMPLES"),
        ("p95_ms", float("nan"), "INCOMPLETE_SAMPLES"),
        ("outcomes", {"OK": 20, "ERROR": 1}, "INCOMPLETE_SAMPLES"),
        ("server_timing", {"db_sql": {"n": 19}}, "MISSING_SERVER_TIMING"),
        ("subsequent_samples", {}, "INCOMPLETE_LOCAL_FIRST_OR_WARM_SAMPLES"),
        ("target_ms", 99999, "LOCAL_BUDGET_EXCEEDED"),
    ):
        changed = deepcopy(complete_report)
        changed["conversation"]["history"][field] = value
        assert f"conversation.history:{reason}" in probe.performance_gate_failures(changed, "candidate")
    row = complete_report["conversation"]["history"]
    row.update(first_sample_ms=3000.1, max_ms=3000.1, target_met=True)
    assert probe.performance_gate_failures(complete_report, "candidate") == [
        "conversation.history:LOCAL_BUDGET_EXCEEDED"]


def test_probe_rejects_wrong_intent_with_valid_http():
    body = {"ok": True, "answer": "Có thông tin về Hội An.", "result": {"intent": "GENERAL_QA"}}
    response = Response(json.dumps(body), status=200, content_type="application/json")
    assert probe.conversation_outcome(response, expected_intents={"DESTINATION"}) == "WRONG_INTENT"

def test_gate_requires_new_phase_measurements(complete_report):
    for name in ("context","analysis","reference","postprocess"):
        changed=deepcopy(complete_report)
        del changed["conversation"]["history"]["server_timing"][name]
        assert "conversation.history:MISSING_SERVER_TIMING" in probe.performance_gate_failures(changed,"candidate")
