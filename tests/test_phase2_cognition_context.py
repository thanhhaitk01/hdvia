"""Synthetic evidence, conversational scope and held research handoff."""
import pytest

from chat_context import contextualize, issue_context, read_context
from cognitive_evidence_bridge import typed_review
from intelligence_orchestrator import IntelligenceOrchestrator
from knowledge_cognition import _ClaimPairIndex, plan_query, synthesize
from knowledge_recognition import normalize
from research_brain import ResearchBrain, task_identity


SUBJECT = {"entity_id": "qa:locality", "entity_type": "DESTINATION",
           "is_geographic": True, "name": "Điểm Lam", "recognition_status": "CATALOG"}
URL = "https://example.invalid/phase2"
LOCATOR = {"source": "Synthetic QA", "url": URL, "locator": "P2"}
KEY = "phan tich nguyen nhan hinh thanh"


def claim(aspect, text, *, ident=None, year=None, status="VERIFIED"):
    return {
        "knowledge_id": ident or "qa:" + aspect, "revision": 1, "status": status,
        "entity_id": SUBJECT["entity_id"], "topic_id": "topic:09",
        "value": text, "sources": [URL], "provenance": [LOCATOR], "event_year": year,
        "explanation_annotations": [{"aspect": aspect, "target_key": "qa:formation",
                                     "request_keys": [KEY], "excerpt": text,
                                     "review_status": "ANNOTATED_EXISTING_REVIEWED_CLAIM"}],
    }


def recognition(query):
    before, _, _ = query.partition(SUBJECT["name"])
    start = len(normalize(before).split())
    size = len(normalize(SUBJECT["name"]).split())
    return {"entities": [SUBJECT], "purpose": "LOOKUP",
            "mention_spans": [{"start": start, "end": start + size}]}


def supply_claims(monkeypatch, rows):
    monkeypatch.setattr("knowledge_cognition._typed_index", lambda: (
        {SUBJECT["entity_id"]}, _ClaimPairIndex({(SUBJECT["entity_id"], "topic:09"): rows})))


@pytest.mark.parametrize("mode", ["valid", "only_process", "revoked", "unconfirmed", "conflict"])
def test_exact_causal_request_survives_synthesis_and_cognitive_review(tmp_path, monkeypatch, mode):
    process = claim("PROCESS", "Mô tả quá trình giả lập.")
    cause = claim("CAUSE", "Căn cứ nguyên nhân giả lập.")
    rows = [process]
    if mode != "only_process":
        rows.append(cause)
    if mode == "revoked":
        cause["status"] = "REVOKED"
    if mode == "unconfirmed":
        monkeypatch.setattr("knowledge_cognition._confirm_selected_rows",
                            lambda rows, ids, consumer: ids != ["qa:CAUSE"])
    if mode == "conflict":
        rows.append(claim("CAUSE", "Căn cứ không tương thích.", ident="qa:other-cause"))
    supply_claims(monkeypatch, rows)
    query = "Phân tích nguyên nhân hình thành Điểm Lam?"
    result = synthesize(plan_query(query, recognition(query), "HISTORY"))
    final = IntelligenceOrchestrator(tmp_path).finalize_user_answer(
        {}, query, "HISTORY", [], [SUBJECT], {**result, "subjects": [SUBJECT]})

    coverage = result["cognition"]
    assert coverage["requested_explanation_aspect"] == "CAUSE"
    assert coverage["requested_explanation_aspect_present"] is (mode == "valid")
    assert bool(result["knowledge_evidence"]) is (mode == "valid")
    assert ("Mô tả quá trình giả lập." in result["answer"]) is (mode == "valid")
    assert coverage["fulfilled"] == int(mode == "valid")
    if mode == "conflict":
        assert result["data_status"] == "CONFLICT"
        assert final["cognitive_control"]["metacognition"]["state"] == "CONFLICT"


@pytest.mark.parametrize("query,year", [
    ("Lịch sử Điểm Lam năm 1951", 1951),
    ("Lịch sử Điểm Lam năm 938", 938),
    ("Lịch sử Điểm Lam từ năm 1950 đến năm 1951", None),
])
def test_missing_historical_scope_reaches_held_research_plan(tmp_path, monkeypatch, query, year):
    supply_claims(monkeypatch, [claim("PROCESS", "Dữ kiện ngoài phạm vi.", year=1949)])
    monkeypatch.setattr("knowledge_recognition.build_index", lambda: (
        {False: {normalize(SUBJECT["name"]): {SUBJECT["entity_id"]: SUBJECT}}}, None))
    result = synthesize(plan_query(query, recognition(query), "HISTORY"))
    assert not result["knowledge_evidence"]
    typed = typed_review(result)
    orch = IntelligenceOrchestrator(tmp_path)
    final = orch.finalize_user_answer({}, query, "HISTORY", [], [SUBJECT],
                                     {**result, "subjects": [SUBJECT]})
    feedback = final["cognitive_control"]["research_feedback"]
    questions = ResearchBrain().answer_gap_questions(typed, {}, [SUBJECT])
    if year is None:
        assert not questions and feedback["state"] == "NO_EXACT_RESEARCH_SCOPE"
        return
    assert feedback["state"] == "REVIEW_PLAN_ONLY"
    assert feedback["candidate_count"] == 1 and feedback["retained_count"] == 0
    question, = questions
    task, = ResearchBrain().plan([question])
    assert task["event_year"] == year
    assert task["required_claim_scopes"] == [{"entity_id": SUBJECT["entity_id"], "topic_id": "topic:09"}]
    assert task["task_id"] != task_identity({**question, "event_year": year + 1})
    assert not orch.memory.data["tasks"]
    assert all(task[key] is False for key in (
        "execution_authorized", "source_read_authorized", "publication_authorized",
        "curator_approved_for_publication"))


def test_dated_demographic_measure_does_not_become_generic_research(monkeypatch):
    monkeypatch.setattr("knowledge_recognition.build_index", lambda: (
        {False: {normalize(SUBJECT["name"]): {SUBJECT["entity_id"]: SUBJECT}}}, None))
    typed = {"action": "LOOKUP", "requested_year": "1951", "matrix": [
        {"entity_id": SUBJECT["entity_id"], "topic_id": "topic:31/population_total", "state": "MISSING"}]}
    assert ResearchBrain().answer_gap_questions(typed, {}, [SUBJECT]) == []


def test_signed_context_accepts_short_colloquial_facet_without_borrowing_new_subject():
    result = {"subjects": [SUBJECT], "intent": "HISTORY"}
    token = issue_context("qa-secret", "user-1", 1, result)
    context = read_context("qa-secret", token, "user-1", 1)
    for query in ("Còn ẩm thực thì sao?", "Con am thuc thi sao?"):
        assert contextualize(query, context) == (query + " về Điểm Lam", False, "")
        assert contextualize(query, read_context("qa-secret", token, "user-2", 1)) == (query, False, "")
    query = "Con am thuc o Diem Do thi sao?"
    assert contextualize(query, context) == (query, False, "")
    assert contextualize("Con am thuc thi sao?", {**context, "subjects": ["Điểm Lam", "Điểm Đỏ"]})[2]


def test_seconds_and_route_mode_survive_signed_guide_revision(monkeypatch):
    rec = {"entities": [SUBJECT], "ambiguities": [], "unresolved_specific": []}
    monkeypatch.setattr("knowledge_recognition.recognize", lambda name: rec)
    result = {"subjects": [SUBJECT], "intent": "GUIDE_SCRIPT", "cognition": {
        "action": "GUIDE_SCRIPT", "topics": ["topic:09"], "duration_minutes": None,
        "coverage": [{"entity_id": SUBJECT["entity_id"], "topic_id": "topic:09"}],
        "guide_quality": {"mode": "ON_ROUTE", "audience": "GENERAL", "style": "STORY",
                          "format": "SPOKEN", "delivery_request": {"duration_seconds": 45}},
    }}
    token = issue_context("qa-secret", "user-1", 1, result)
    context = read_context("qa-secret", token, "user-1", 1)
    assert contextualize("Điều chỉnh cho học sinh", context) == (
        "Thuyết minh theo tuyến về lịch sử Điểm Lam 45 giây cho học sinh", False, "")
    assert contextualize("Rút gọn còn 20 giây", context) == (
        "Thuyết minh theo tuyến về lịch sử Điểm Lam 20 giây", False, "")
    revised, _, _ = contextualize("Điều chỉnh thành 2 phút", context)
    assert revised.endswith("2 phút")
    assert "giây" not in revised
