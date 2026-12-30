import json
import os
from copy import deepcopy
from datetime import date, datetime, timezone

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


GATE_REVIEW_TIME = datetime(2025, 12, 26, 16, 8, 9, tzinfo=timezone.utc)


@pytest.fixture
def supported_release_report(monkeypatch):
    """Exercise reference scoring and assembly over controlled engine observations."""
    from qa.release_reference_cases import CASES, reference_followup
    from self_qa_loop import REVIEW_VERSION, UNESCO_INSCRIPTION_CASES, SelfQALoop
    from selfqa_feedback_loop import offline

    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    text = {
        "duplicate-son-tra": "Có nhiều cách hiểu. Bạn hỏi bán đảo Sơn Trà phải không?",
        "cat-ba-location": "Quần đảo Cát Bà thuộc Hải Phòng.",
        "destination-introduction": "Mẫu giới thiệu về Hội An.",
        "hue-festival-culture": "Huế có lễ hội Huệ Nam và lễ hội Thai Dương.",
        "bridge-overview": "Cầu ngói Thanh Toàn là cầu gỗ lợp ngói kiểu thượng gia.",
        "bridge-locality-architecture": "Cầu ngói Thanh Toàn là cầu gỗ lợp ngói.",
        "coastal-community-evidence": "Mẫu nói về làng chài và cư dân ven biển Đà Nẵng.",
        "explicit-topic-switch": "Mẫu ẩm thực Đà Nẵng.",
        "implicit-followup": "Mẫu ẩm thực Ninh Bình có món cơm cháy.",
        "missing-opening-hours": "Chưa đủ dữ liệu về giờ mở cửa hôm nay.",
    }
    answers = {}

    def observed(case_id, answer, intent, names, source="", *, state="VERIFIED"):
        evidence = []
        if source:
            subject, = names
            evidence = [dict(subject=subject, fact=answer, status="VERIFIED", source_urls=[source],
                             entity_id="dst:hue" if case_id == "hue-festival-culture" else "qa:entity:"+case_id,
                             claim_ids=["qa:"+case_id], revision=2,
                             valid_from="2025-01-01", publication_authorized=True,
                             publication_status="APPROVED_FOR_PUBLICATION")]
        return dict(ok=True, answer=answer, intent=intent, data_status=state,
                    subjects=[{"name":name} for name in names], knowledge_evidence=evidence)

    prior = dict(ok=True, answer="Mẫu địa lý Ninh Bình.", intent="GEOGRAPHY", data_status="REFERENCE",
                 subjects=[{"name":"Ninh Bình"}], knowledge_evidence=[])
    for case_id, case in CASES.items():
        effective = case.question
        if case.context_question:
            answers[case.context_question] = prior
            effective = reference_followup(case.question, {"names":["Ninh Bình"], "intent":"GEOGRAPHY"})
        source = case.source or ("https://fixture.invalid/"+case_id if case.names else "")
        answers[effective] = observed(case_id, text[case_id], case.intent, case.names or (), source,
                                      state="UNKNOWN" if case.unknown_data else "VERIFIED")
    for case_id,(subject, year, source, question) in UNESCO_INSCRIPTION_CASES.items():
        fact = f"{subject} được UNESCO ghi danh Di sản thế giới năm {year}."
        answers[question] = observed(case_id, fact, "CULTURE", (subject,), source)

    class RecordedAnswers:
        def answer(self, question, *, allow_inline_research):
            assert allow_inline_research is False
            assert os.environ["HDVIA_AUTOMATION_STOP"] == "1"
            return deepcopy(answers[question])

    with offline():
        refs = SelfQALoop(engine=RecordedAnswers()).run_reference_checks(review_time=GATE_REVIEW_TIME)
    return dict(target_sha="candidate", questions_evaluated=300, passed=210,
                review_version=REVIEW_VERSION, reference_checks=refs)


def test_release_gate_requires_every_reference_and_target_sha(supported_release_report):
    from self_qa_loop import release_gate_failures

    report = supported_release_report
    refs = report["reference_checks"]
    assert refs["outcomes"] == {"PASS":3}
    assert refs["independent"]["outcomes"] == {"PASS":12}
    assert len(refs["cases"] + refs["independent"]["cases"]) == 15
    for row in refs["cases"]:
        proof, = row["observed_evidence"]
        assert proof["revision"] == 2 and proof["entity_id"] and proof["source_urls"]
    assert release_gate_failures(report, "candidate") == []
    assert release_gate_failures(report, "different") == ["SHA_MISMATCH"]
    assert release_gate_failures({**report, "passed":209}, "candidate") == ["QUESTION_GATE"]


@pytest.mark.parametrize("change,expected", [
    ("missing-main", "REFERENCE_SET_INVALID"),
    ("duplicate-main", "REFERENCE_SET_INVALID"),
    ("missing-independent", "INDEPENDENT_SET_INVALID"),
    ("duplicate-independent", "INDEPENDENT_SET_INVALID"),
    ("wrong-reference-version", "REFERENCE_VERSION_OR_TIME_INVALID"),
    ("wrong-content-version", "SCORING_VERSION_INVALID"),
    ("no-content-version", "SCORING_VERSION_INVALID"),
    ("no-evidence", "unesco-948:EVIDENCE_GAP"),
    ("wrong-source", "unesco-948:EVIDENCE_GAP"),
    ("bad-revision", "unesco-948:EVIDENCE_GAP"),
    ("future-claim", "unesco-948:EVIDENCE_GAP"),
    ("wrong-fact", "unesco-948:FACT_MISMATCH"),
    ("unverified", "unesco-948:INSUFFICIENT_DATA"),
    ("reported-gap", "unesco-948:EVIDENCE_GAP"),
    ("forged-order", "source-itinerary-order:INVALID_INDEPENDENT_REPORT"),
    ("island-label", "cat-ba-location:FACT_MISMATCH"),
    ("missing-archipelago-proof", "cat-ba-location:EVIDENCE_GAP"),
    ("wrong-archipelago-source", "cat-ba-location:EVIDENCE_GAP"),
])
def test_release_gate_rejects_bad_reference_receipts(supported_release_report, change, expected):
    from qa.release_reference_cases import CASES
    from self_qa_loop import release_gate_failures

    report = supported_release_report
    refs = report["reference_checks"]
    row = next(row for row in refs["cases"] if row["case_id"] == "unesco-948")
    proof, = row["observed_evidence"]
    if change == "missing-main":
        refs["cases"].remove(row)
    elif change == "duplicate-main":
        refs["cases"].append(deepcopy(row))
    elif change == "missing-independent":
        refs["independent"]["cases"].pop()
    elif change == "duplicate-independent":
        independent = refs["independent"]["cases"]
        independent.append(deepcopy(independent[0]))
    elif change == "wrong-reference-version":
        refs["review_version"] = "old-version"
    elif change == "wrong-content-version":
        report["review_version"] = "old-version"
    elif change == "no-content-version":
        del report["review_version"]
    elif change == "no-evidence":
        del row["observed_evidence"]
    elif change == "wrong-source":
        proof["source_urls"] = ["https://other.invalid/reference"]
    elif change == "bad-revision":
        proof["revision"] = 0
    elif change == "future-claim":
        proof["valid_from"] = "2026-01-01"
    elif change in {"wrong-fact", "unverified", "reported-gap"}:
        row["status"] = expected.split(":", 1)[1]
    elif change == "forged-order":
        observed = next(row["observed"] for row in refs["independent"]["cases"]
                        if row["case_id"] == "source-itinerary-order")
        observed["days"].reverse()
    elif change == "island-label":
        change_independent_reference(report, "cat-ba-location", lambda obs: dict(obs,names=["Đảo Cát Bà"]))
    elif change == "missing-archipelago-proof":
        change_independent_reference(report,"cat-ba-location",lambda obs: dict(obs,evidence=[]))
    elif change == "wrong-archipelago-source":
        wrong = [CASES["coastal-community-evidence"].source]
        change_independent_reference(report,"cat-ba-location",lambda obs: dict(obs,evidence=[
            dict(row,source_urls=wrong) for row in obs["evidence"]]))
    assert release_gate_failures(report, "candidate") == [expected]


def test_stopped_empty_ledger_does_not_pass_release_gate(monkeypatch):
    import knowledge_layer
    from qa.frozen_answer_scope import stopped_review_scope
    from self_qa_loop import SelfQALoop, release_gate_failures
    from selfqa_feedback_loop import offline

    class EmptyLedger:
        def snapshot(self):
            return ()

        def current_many(self, keys):
            assert not keys
            return {}

    ledger = EmptyLedger()
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    monkeypatch.setattr(knowledge_layer, "postgres_enabled", lambda: True)
    with offline(), stopped_review_scope(ledger, ledger):
        refs = SelfQALoop().run_reference_checks(review_time=GATE_REVIEW_TIME)
    assert refs["outcomes"] == {"INSUFFICIENT_DATA":3}
    report = dict(target_sha="candidate", questions_evaluated=300, passed=210, reference_checks=refs)
    failures = release_gate_failures(report,"candidate")
    assert {f"{row['case_id']}:INSUFFICIENT_DATA" for row in refs["cases"]} <= set(failures)


@pytest.mark.skipif(os.getenv("HDVIA_AUTOMATION_STOP") != "0", reason="Requires the separately enabled live reader")
def test_live_reader_can_cite_exact_coastal_community_without_borrowing_scope(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine
    from qa.release_reference_cases import CASES, _observe_answer, evaluate
    from selfqa_feedback_loop import offline
    from test_knowledge_publication_regressions import reviewed_claim

    coastal_id = "coastal-community-evidence"
    case = CASES[coastal_id]
    engine = ConversationIntelligenceEngine()
    entity, = engine.recognition(case.question)["entities"]
    claim = reviewed_claim(entity_id=entity["entity_id"], entity=entity["name"], question=case.question,
                           domain="PEOPLE", topic_id="topic:17",
                           value="QA làng chài và cư dân ven biển", sources=[case.source],
                           provenance=[dict(source="QA", url=case.source, locator="Section 1")],
                           publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION")
    monkeypatch.setattr("conversation_engine._published_cognition_enabled", lambda: True)
    monkeypatch.setattr("conversation_engine.shared_knowledge_authority", lambda: True)
    monkeypatch.setattr("knowledge_layer.load_typed_claims", lambda: (claim,))
    with offline():
        observed = _observe_answer(engine.answer(case.question, allow_inline_research=False))
    assert evaluate(coastal_id, observed) == "PASS"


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
                  review_version=gate.VERSION,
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
    from qa.score_policy import RUBRIC_VERSION

    monkeypatch.setenv("VERCEL_ENV", "production")
    rows = [dict(query=str(i), ok=True) for i in range(300)]
    return dict(target_sha="candidate", passed=300, failed=0, questions_evaluated=300,
                review_version=RUBRIC_VERSION,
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
