import json
from datetime import date

import pytest

from test_conversation_issue59 import chat


@pytest.mark.parametrize("literal", ["12/12/2027", "12-12-2027", "12.12.2027", "12 / 12 / 2027", "12 tháng 12"])
def test_calendar_dates_are_not_day_ordinals(literal):
    from chat_context import DAY, contextualize
    from journey_operations import DAY_MARKER
    question = f"Ngày {literal} thời tiết Huế thế nào?"
    assert not DAY.search(question)
    assert not DAY_MARKER.search(question)
    assert contextualize(question, {"journey_id": 1}, explicit_subject=True) == (question, False, "")


def test_signed_tour_keeps_day_pairs_and_only_programs_are_saved(chat):
    hd, user = chat
    uid, post = user("release-day-scope")
    tour = post("Hội An - Huế 2 ngày")
    jid = tour["workspace"]["journey_id"]
    token = tour["context_token"]
    assert jid
    for query in ("Thời tiết Đà Nẵng - Huế 3 ngày tới", "Hội An, Huế 3 ngày tới có mưa không?",
                  "Ngày 12.12.2027 ở Huế thời tiết thế nào?", "Lịch sử Cố đô Huế",
                  "Thoi tiet Da Nang - Hue 3 ngay toi", "So sánh Hội An - Huế trong 2 ngày tới"):
        answer = post(query, token)
        assert answer["workspace"]["journey_id"] is None
        assert answer["result"]["intent"] != "ITINERARY"
        if "12.12.2027" in query:
            assert answer["result"]["data_status"] == "UNKNOWN"
            assert "12/12/2027" in answer["answer"]
    swapped = post("Ngày 1 ở Huế và ngày 2 ở Hội An có mưa?", token)
    assert "chưa khớp" in swapped["answer"]
    assert swapped["workspace"]["journey_id"] == jid
    follow = post("Ngày 02 tại Huế nếu mưa thì sao?", token)
    assert follow["workspace"]["journey_id"] == jid
    assert follow["result"]["intent"] == "PLAN_B"
    db = hd.db()
    try:
        assert db.execute("SELECT count(*) FROM journeys WHERE user_id=?", (uid,)).fetchone()[0] == 1
    finally:
        db.close()


def test_date_headings_cross_year_without_editing_source():
    from journey_operations import normalize_tour_layout, resolve_departure
    original = "31.12.2027: Huế\n08:00: Đi bộ.\n01-01-2028: Hội An\n09:00: Tham quan."
    assert resolve_departure(original, today=date(2026, 12, 9)) == "2027-12-31"
    assert normalize_tour_layout(original).endswith("Ngày 2: 01-01-2028: Hội An\n09:00: Tham quan.")


def test_release_gate_requires_every_reference_and_target_sha(monkeypatch):
    from copy import deepcopy
    from qa.release_reference_cases import CASES, _observe_answer, evaluate
    from self_qa_loop import SelfQALoop, release_gate_failures
    from test_knowledge_publication_regressions import reviewed_claim
    monkeypatch.setenv("VERCEL_ENV", "production")
    loop = SelfQALoop()
    historical = loop.run_reference_checks()
    ref = deepcopy(historical)
    assert ref["outcomes"] == {"PASS": 3}
    qa = {"target_sha": "candidate", "questions_evaluated": 300, "passed": 210, "reference_checks": ref}
    coastal_id = "coastal-community-evidence"
    location_id = "cat-ba-location"
    independent = ref["independent"]
    location = next(row for row in independent["cases"] if row["case_id"] == location_id)
    assert location["observed"]["names"] == ["Đảo Cát Bà"]
    assert location["status"] == "FACT_MISMATCH"
    historical_failures = [location_id + ":FACT_MISMATCH", coastal_id + ":INSUFFICIENT_DATA"]
    assert release_gate_failures(qa, "candidate") == historical_failures

    # Synthetic evidence on the private copy only. A correct locality cannot
    # compensate for an island label or an unsupported archipelago claim.
    subject = "Quần đảo Cát Bà"
    fact = "Quần đảo Cát Bà thuộc Hải Phòng."
    proof = dict(subject=subject, fact=fact, status="VERIFIED", source_urls=[CASES[location_id].source])
    synthetic = dict(answer=fact, ok=True, intent="GEOGRAPHY", data_status="REFERENCE",
                     names=[subject], evidence=[proof])
    assert evaluate(location_id, dict(synthetic, names=["Đảo Cát Bà"])) == "FACT_MISMATCH"
    assert evaluate(location_id, dict(synthetic, evidence=[])) == "EVIDENCE_GAP"
    wrong_source = dict(proof, source_urls=[CASES[coastal_id].source])
    assert evaluate(location_id, dict(synthetic, evidence=[wrong_source])) == "EVIDENCE_GAP"
    change_independent_reference(qa, location_id, lambda _: synthetic)
    assert location["status"] == "PASS"
    assert release_gate_failures(qa, "candidate") == [coastal_id + ":INSUFFICIENT_DATA"]

    # The replay data is only a vague regional excerpt. Exercise the all-pass
    # gate separately with a controlled claim covering the exact question.
    case = CASES[coastal_id]
    entity, = loop.engine.recognition(case.question)["entities"]
    claim = reviewed_claim(entity_id=entity["entity_id"], entity=entity["name"], question=case.question,
                           domain="PEOPLE", topic_id="topic:17",
                           value="QA làng chài và cư dân ven biển", sources=[case.source],
                           provenance=[dict(source="QA", url=case.source, locator="Section 1")],
                           publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION")
    with monkeypatch.context() as patch:
        patch.setenv("HDVIA_AUTOMATION_STOP", "0")
        patch.setattr("conversation_engine._published_cognition_enabled", lambda: True)
        patch.setattr("conversation_engine.shared_knowledge_authority", lambda: True)
        patch.setattr("knowledge_layer.load_typed_claims", lambda: (claim,))
        observed = _observe_answer(loop.engine.answer(case.question, allow_inline_research=False))
    coastal_row = next(row for row in ref["independent"]["cases"] if row["case_id"] == coastal_id)
    change_independent_reference(qa, coastal_id, lambda _: observed)
    assert coastal_row["status"] == "PASS"
    assert independent["outcomes"] == {"PASS": len(independent["cases"])}
    assert release_gate_failures(qa, "candidate") == []
    assert release_gate_failures({**qa, "reference_checks": historical}, "candidate") == historical_failures
    assert release_gate_failures(qa, "different") == ["SHA_MISMATCH"]
    for status in ("FACT_MISMATCH", "EVIDENCE_GAP", "INSUFFICIENT_DATA"):
        modified = {**ref, "cases": [{**ref["cases"][0], "status": status}, *ref["cases"][1:]]}
        assert release_gate_failures({**qa, "reference_checks": modified}, "candidate") == ["unesco-948:" + status]
    assert release_gate_failures({**qa, "reference_checks": {"cases": []}}, "candidate") == ["REFERENCE_SET_INVALID"]
    assert release_gate_failures({**qa, "passed": 209}, "candidate") == ["QUESTION_GATE"]
    unproved = deepcopy(qa)
    del unproved["reference_checks"]["cases"][0]["observed_evidence"]
    assert release_gate_failures(unproved, "candidate") == ["unesco-948:EVIDENCE_GAP"]
    missing = deepcopy(qa)
    missing["reference_checks"]["independent"]["cases"].pop()
    assert release_gate_failures(missing, "candidate") == ["INDEPENDENT_SET_INVALID"]
    fabricated = deepcopy(qa)
    row = next(row for row in fabricated["reference_checks"]["independent"]["cases"]
               if row["case_id"] == "source-itinerary-order")
    row["observed"]["days"].reverse()
    assert release_gate_failures(fabricated, "candidate") == [
        "source-itinerary-order:INVALID_INDEPENDENT_REPORT"]


def test_generic_destination_introduction_and_explicit_script_have_distinct_intents(chat):
    _, user = chat
    _, post = user("release-introduction")
    assert post("Giới thiệu Hội An")["result"]["intent"] == "DESTINATION"
    assert post("Giới thiệu Hội An để thuyết minh cho khách")["result"]["intent"] == "GUIDE_SCRIPT"


def test_failed_ledger_read_does_not_republish_seed(monkeypatch, tmp_path):
    import knowledge_layer as layer
    from test_knowledge_publication_regressions import reviewed_claim
    seed, ledger = tmp_path / "seed.json", tmp_path / "ledger.jsonl"
    seed.write_text(json.dumps({"records": [reviewed_claim()]}))
    ledger.write_text('{"knowledge_id":"qa:unpublished","status":"CANDIDATE"}\n')
    monkeypatch.setattr(layer, "TYPED_SEED_FILE", seed)
    monkeypatch.setattr(layer, "VERIFIED_KNOWLEDGE_FILE", ledger)
    assert layer.load_typed_claims()
    ledger.write_text(json.dumps({"knowledge_id": "qa:withdrawal", "revision": 2, "status": "REVOKED"}) + "\n")
    original_open = open

    def open_or_fail(path, *args, **kwargs):
        if str(path) == str(ledger):
            raise PermissionError("local QA fixture")
        return original_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(layer, "open", open_or_fail, raising=False)
        assert not layer.load_typed_claims()
        assert not layer.load_verified_knowledge()
    layer._read_ledger.cache_clear()
    layer._current_public_claims.cache_clear()
    layer.load_typed_claims.cache_clear()
    assert not layer.load_typed_claims()


def test_revoked_citation_cannot_be_replayed_by_an_older_provenance():
    from knowledge_claims import has_public_evidence
    from test_knowledge_publication_regressions import reviewed_claim
    row = reviewed_claim()
    good = {**row["provenance"][0], "revision": 1, "status": "VERIFIED"}
    assert has_public_evidence({**row, "provenance": [good]})
    for status in ("REVOKED", "REFERENCE", "PENDING_REVIEW"):
        assert not has_public_evidence({**row, "provenance": [{**good, "status": status, "revision": 2}, good]})


def test_no_accidentally_inherited_context_or_geocoded_typo(chat):
    _, user = chat
    _, post = user("independent-typo")
    known = post("Kien truc Cau ngoi Thanh Toan co gi noi bat?")
    assert [place["name"] for place in known["result"]["places"]] == ["Cầu ngói Thanh Toàn"]
    unknown = post("Điểm Huezzzx nằm ở đâu?", known["context_token"])
    assert not unknown["result"]["places"]
    assert unknown["predicted_questions"] == []
    dish = post("Bun bo Hue la mon gi?", unknown["context_token"])
    assert not dish["result"]["places"]
    assert any(row["entity_type"] == "FOOD" for row in dish["result"]["subjects"])


def test_database_timings_are_numeric_and_query_contents_are_not_reported(chat):
    hd, _ = chat
    with hd.app.test_request_context():
        from flask import request
        request.environ["hdvia.performance"] = {"start": hd.time.perf_counter(),
                                                "db_connect_ms": 0.0, "db_connect_count": 0}
        db = hd.db()
        try:
            db.execute("SELECT 1")
        finally:
            db.close()
        response = hd._response_hardening(hd.app.response_class())
        header = response.headers["Server-Timing"]
        assert "db_connect;dur=" in header and "db_sql;dur=" in header
        assert "SELECT" not in header

def test_absolute_forecast_selects_exact_calendar_day():
    from datetime import datetime, timedelta
    from conversation_engine import ConversationIntelligenceEngine
    from weather_tour_analysis import LOCAL

    now = datetime.now(LOCAL)
    today = now.date()
    tomorrow = today + timedelta(days=1)
    metrics = {"tmin": 20, "tmax": 27, "rain": 20, "wind": 10,
               "provider_state": "LIVE", "fetched_at": now.isoformat()}
    result = ConversationIntelligenceEngine().answer(
        f"Thời tiết ở Huế ngày {tomorrow:%d.%m.%Y} thế nào?",
        journey={"weather": {"Huế": [
            {"date": today.isoformat(), "code": 0, "condition": "Trời quang", **metrics},
            {"date": tomorrow.isoformat(), "code": 61, "condition": "Mưa nhẹ", **metrics},
        ]}}, allow_inline_research=False)
    assert result["data_status"] == "LIVE"
    assert "Mưa nhẹ" in result["answer"] and "Trời quang" not in result["answer"]


def test_selfqa_technical_gate_keeps_content_scores_separate(monkeypatch):
    from qa import selfqa_technical as gate
    rows = [dict(query=str(i), ok=i < 92) for i in range(300)]
    missed = [dict(r, answer="Chưa đủ dữ liệu", failures=["knowledge_gap_declared"])
              for r in rows if not r["ok"]]
    report = dict(target_sha="test", passed=92, failed=208, questions_evaluated=300,
                  quality_checks=rows, failures=missed)
    monkeypatch.setattr(gate, "_reference_integrity_failures", lambda _: [])
    assert gate.technical_failures(report, "test") == []
    assert gate.technical_failures(report, "stale") == ["SHA_MISMATCH"]
    assert gate.technical_failures(dict(report, passed=210), "test")
    assert gate.technical_failures(dict(report, quality_checks=rows[:-1]), "test")
    assert gate.technical_failures(dict(report, quality_checks=rows[:-1]+[rows[0]]), "test")
    assert gate.technical_failures(dict(report, failures=missed[:-1]), "test")
    missed[0]["failures"] = ["answer_execution_failed"]
    assert "ANSWER_EXECUTION_FAILED" in gate.technical_failures(report, "test")
    missed[0]["failures"] = ["knowledge_gap_declared"]
    monkeypatch.undo()
    assert "REFERENCE_SET_INVALID" in gate.technical_failures(report, "test")


@pytest.fixture
def technical_reference_report(monkeypatch):
    from self_qa_loop import SelfQALoop

    monkeypatch.setenv("VERCEL_ENV", "production")
    rows = [dict(query=str(i), ok=True) for i in range(300)]
    return dict(target_sha="candidate", passed=300, failed=0, questions_evaluated=300,
                quality_checks=rows, failures=[], reference_checks=SelfQALoop().run_reference_checks())


def change_independent_reference(report, case_id, update, *, grade=True):
    from collections import Counter
    from qa.release_reference_cases import evaluate

    independent = report["reference_checks"]["independent"]
    row = next(row for row in independent["cases"] if row["case_id"] == case_id)
    row["observed"] = update(row["observed"])
    if grade:
        row["status"] = evaluate(case_id, row["observed"])
        independent["outcomes"] = dict(Counter(row["status"] for row in independent["cases"]))


def test_reference_quality_mismatch_does_not_fail_execution(technical_reference_report):
    from qa.selfqa_technical import technical_failures
    from self_qa_loop import release_gate_failures

    report = technical_reference_report
    change_independent_reference(report, "destination-introduction",
                                 lambda obs: dict(obs, answer="Hội An", intent="FOOD", names=["Hội An"], evidence=[]))
    assert "destination-introduction:FACT_MISMATCH" in release_gate_failures(report, "candidate")
    assert technical_failures(report, "candidate") == []


@pytest.mark.parametrize(("case_id", "changes"), [
    ("destination-introduction", {"answer": ""}),
    ("destination-introduction", {"answer": " \n\t"}),
    ("destination-introduction", {"answer": ["Hội An"]}),
    ("destination-introduction", {"names": "Hội An"}),
    ("destination-introduction", {"intent": None}),
    ("destination-introduction", {"evidence": [{"source_urls": 3}]}),
    ("destination-introduction", {"ok": False}),
    ("source-itinerary-order", {"days": [[True, ["Huế"]]]}),
    ("source-itinerary-order", {"days": []}),
    ("source-itinerary-order", {"source": ""}),
    ("source-itinerary-order", {"kind": None}),
    ("itinerary-day-followup", {"answer": ""}),
    ("itinerary-day-followup", {"intent": 42}),
    ("implicit-followup", {"answer": " "}),
])
def test_reference_invalid_observation_fails_execution(technical_reference_report, case_id, changes):
    from qa.selfqa_technical import technical_failures

    change_independent_reference(technical_reference_report, case_id, lambda obs: dict(obs, **changes))
    assert f"{case_id}:INVALID_REFERENCE_OBSERVATION" in technical_failures(
        technical_reference_report, "candidate")


@pytest.mark.parametrize("damage", ["missing", "forged", "question", "counts", "boolean-count", "effective-context"])
def test_reference_report_integrity_is_required(technical_reference_report, damage):
    from qa.selfqa_technical import technical_failures

    report = technical_reference_report
    case = "destination-introduction"
    independent = report["reference_checks"]["independent"]
    row = next(row for row in independent["cases"] if row["case_id"] == case)
    if damage == "effective-context":
        followup = next(r for r in independent["cases"] if r["case_id"] == "implicit-followup")
        followup["effective_question"] += " ở tỉnh khác"
    elif damage == "missing":
        row["observed"].pop("evidence")
    elif damage == "forged":
        change_independent_reference(report, case, lambda obs: dict(obs, intent="FOOD"), grade=False)
    elif damage == "question":
        row["question"] += "?"
    else:
        independent["outcomes"]["PASS"] = 99 if damage == "counts" else True
    assert technical_failures(report, "candidate")
