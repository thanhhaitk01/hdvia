"""Synthetic claims only. A label supplied by an answer is never its own proof."""
from copy import deepcopy
import importlib.util

import pytest

from qa import frozen_answer_scope
from qa.score_policy import RUBRIC_VERSION
from self_qa_loop import evaluate_case


NAME = "Cầu Minh Họa"
QUESTION = f"{NAME} được xây dựng vào năm nào?"
FACT = f"Theo tư liệu lịch sử, {NAME} được xây dựng vào năm 1820."


def grade(answer):
    return evaluate_case(QUESTION, "HISTORY", answer)


@pytest.fixture
def bridge(reviewed_answer):
    return reviewed_answer(NAME, "topic:09", "HISTORY", FACT)


@pytest.mark.parametrize("year", ["1820", "1920"])
def test_year_without_evidence_cannot_pass(year):
    row = grade(dict(intent="HISTORY", answer=FACT.replace("1820", year), data_status="VERIFIED"))
    assert not row["ok"] and "evidence_missing" in row["failures"]


def test_correct_record_exact_text_and_warehouse_label(bridge):
    assert grade(bridge)["ok"]
    bridge["sources"] = [bridge["knowledge_evidence"][0]["source"]]
    bridge["answer"] = f"{NAME}:\n• Lịch sử: {FACT}"
    assert grade(bridge)["ok"]
    bridge["knowledge_evidence"][0]["source_urls"] = []
    assert not grade(bridge)["ok"]


@pytest.mark.parametrize("text", [
    FACT.replace("1820", "1920"), FACT.replace("được", "không được"),
    f"Không đúng. {FACT}", f"{FACT} Thực ra là năm 1920.", f"{FACT} {FACT}",
    f"Kiến trúc: {FACT}", f"{FACT} Lịch sử:",
])
def test_no_credit_for_altered_visible_answer(bridge, text):
    assert not grade(dict(bridge, answer=text))["ok"]


@pytest.mark.parametrize("mutation", [
    {"subject": "Cầu khác"}, {"entity_id": "sample:khác"}, {"claim_key": "topic:26"},
    {"claim_key": []}, {"status": "REVOKED"}, {"publication_status": "REVIEW_REQUIRED"},
    {"background_only": True}, {"regional_context_only": True}, {"review_only": True},
    {"valid_to": "2000-01-01"}, {"valid_from": "2999-01-01"}, {"valid_from": "bad"},
    {"conflict_count": 1}, {"claim_ids": []}, {"claim_ids": [["bad"]]}, {"claim_revisions": []},
    {"claim_revisions": [{"knowledge_id": "sample:0", "revision": True}]},
    {"claim_revisions": [{"knowledge_id": "sample:0", "revision": 2}]},
    {"source_urls": ["http://example.org/reference"]}, {"source_urls": ["https://example.org/unrelated"]},
])
def test_missing_wrong_or_withdrawn_evidence_blocks(bridge, mutation):
    bridge["knowledge_evidence"][0].update(mutation)
    assert not grade(bridge)["ok"]


@pytest.mark.parametrize("mutation", [
    {"scope_incomplete": True}, {"data_status": "PARTIAL"}, {"conflicts": [1]},
    {"sources": []}, {"subjects": []}, {"sources": ["https://example.org/unrelated"]},
    {"cognition": {"complete": True, "coverage": [], "total": 0}},
])
def test_self_reported_quality_cannot_override_missing_trace(bridge, mutation):
    assert not grade(dict(bridge, **mutation))["ok"]


def test_edited_claim_and_answer_require_independent_authority(bridge):
    forged = deepcopy(bridge)
    forged["answer"] = forged["knowledge_evidence"][0]["fact"] = FACT.replace("1820", "1920")
    assert not grade(forged)["ok"]
    forged = deepcopy(bridge)
    forged["sources"] = forged["knowledge_evidence"][0]["source_urls"] = ["https://example.org/forged"]
    assert not grade(forged)["ok"]
    assert grade(bridge)["ok"]


def test_frozen_claim_outranks_file_and_rejects_revocation(bridge, monkeypatch):
    import knowledge_layer

    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    claim, = deepcopy(knowledge_layer.load_typed_claims())
    frozen = {claim["knowledge_id"]: claim}
    token = frozen_answer_scope._stopped_scope.set((frozen, {}))
    try:
        assert grade(bridge)["ok"]
        claim["status"] = "REVOKED"
        assert not grade(bridge)["ok"]
        frozen.clear()
        assert not grade(bridge)["ok"]
    finally:
        frozen_answer_scope._stopped_scope.reset(token)


def test_no_live_fetch_or_file_fallback_when_shared(bridge, monkeypatch):
    import knowledge_layer

    monkeypatch.setattr(knowledge_layer, "shared_knowledge_authority", lambda: True)
    monkeypatch.setattr(knowledge_layer, "load_typed_claims", lambda: pytest.fail("unfrozen read"))
    assert not grade(bridge)["ok"]


def test_year_requires_single_year_and_requested_topic(reviewed_answer):
    for fact in (FACT.replace("1820", "không rõ"), FACT + " Tư liệu khác ghi năm 1920."):
        assert not grade(reviewed_answer(NAME, "topic:09", "HISTORY", fact))["ok"]
    assert not grade(reviewed_answer(NAME, "topic:26", "HISTORY", FACT))["ok"]
    assert not grade(reviewed_answer("Cầu khác", "topic:09", "HISTORY", FACT))["ok"]


def test_only_one_active_grader(bridge):
    assert RUBRIC_VERSION == "hdvia-evidence-4"
    assert importlib.util.find_spec("qa.review_scoring_v2") is None
    with pytest.raises(ValueError):
        evaluate_case(QUESTION, "HISTORY", bridge, review_version="obsolete")
    with pytest.raises(TypeError):
        evaluate_case(QUESTION, "HISTORY", bridge, historical=True)


def test_grounded_restoration_date_does_not_answer_construction(reviewed_answer):
    for fact in (FACT.replace("xây dựng", "trùng tu"), FACT.replace("được", "không được"),
                 FACT.replace(NAME, "Một cầu khác")):
        assert not grade(reviewed_answer(NAME, "topic:09", "HISTORY", fact))["ok"]


def test_missing_second_subject_or_swapped_headings_cannot_pass(reviewed_answer):
    query = "Lịch sử Huế và Hội An như thế nào?"
    a = reviewed_answer("Huế", "topic:09", "HISTORY", "Đây là thông tin giả lập thứ nhất.")
    b = reviewed_answer("Hội An", "topic:09", "HISTORY", "Đây là thông tin giả lập thứ hai.")
    assert not evaluate_case(query, "HISTORY", a)["ok"]
    approved = {**a, "subjects": a["subjects"] + b["subjects"],
                "knowledge_evidence": a["knowledge_evidence"] + b["knowledge_evidence"]}
    approved["answer"] = f"Huế: {a['answer']} Hội An: {b['answer']}"
    assert evaluate_case(query, "HISTORY", approved)["ok"]
    approved["answer"] = f"Hội An: {a['answer']} Huế: {b['answer']}"
    assert not evaluate_case(query, "HISTORY", approved)["ok"]


def test_cannot_invent_earlier_effective_date(bridge):
    bridge["knowledge_evidence"][0]["valid_from"] = "2000-01-01"
    assert not grade(bridge)["ok"]


@pytest.mark.parametrize("report", [b'{}', b'{"review_version":"retired"}'])
def test_old_assessments_cannot_feed_research(report):
    from selfqa_research_queue import build_handoff

    with pytest.raises(ValueError, match="scoring version"):
        build_handoff(report, event_sha="a"*40, checkout_sha="a"*40, target_sha="a"*40)
