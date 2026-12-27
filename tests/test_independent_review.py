"""The default second reader cannot issue a grade or learn from its own outputs."""
from types import SimpleNamespace
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from self_qa_loop import SelfQALoop, evaluate_case
from qa.independent_requirements_vi import LABELS, read_question
from qa.independent_review import DETAILS, inspect_answer, note, summary
from qa.selfqa_technical import decision_payload, observation_digest


PLACE = "Đà Nẵng"
BASE = f"Cách thưởng thức món ăn {PLACE}"
WHEN = datetime(2026, 12, 26, tzinfo=timezone.utc)


@pytest.fixture
def serving(reviewed_answer):
    return reviewed_answer(PLACE, "topic:26/serving", "FOOD",
                           "Món ăn trong ví dụ này được dọn trên một chiếc đĩa nhỏ.")


def check(q, answer):
    return evaluate_case(q, "FOOD", answer, review_time=WHEN)["quality_feedback"]["independent_audit"]


def test_topics_separate_and_never_grant():
    assert set(DETAILS) == set(LABELS)
    assert read_question("Ai thiết kế cây cầu này?") == ["designer"]


def test_add_detail_even_if_producer_sees_no_need(serving, monkeypatch):
    import answer_requirements
    monkeypatch.setattr(answer_requirements, "requested_details", lambda *a, **k: {})
    normal = check(BASE + "?", serving)
    disputed = check(BASE + " và mỗi nguyên liệu cần bao nhiêu gam cho một suất?", serving)
    assert normal["state"] == "NO_NEW_FLAG"
    assert disputed["details"] == ["recipe_amount"]
    assert disputed["state"] == "REVIEW" and not disputed["score_effect"]
    assert not disputed["publication_authorized"]
    assert disputed["checked_records"] == 1


def test_pair_of_topics_and_one_missing(serving):
    audit = check("Nguồn gốc và cách thưởng thức các món đặc trưng tại Đà Nẵng?", serving)
    assert audit["topics"] == ["topic:26/origin", "topic:26/serving"]
    assert audit["matched"] == ["topic:26/serving"]
    assert "MISSING_TOPIC" in audit["reasons"]


def test_same_city_different_facet(serving):
    audit = check("Nguồn gốc món ăn Đà Nẵng?", serving)
    assert "WRONG_TOPIC" in audit["reasons"]
    assert audit["state"] == "REVIEW"


@pytest.mark.parametrize("field", ["url", "identity", "revision", "untrusted", "forged", "extra", "invalid"])
def test_answer_is_never_its_own_authority(serving, field):
    before = deepcopy(serving)
    row = serving["knowledge_evidence"][0]
    if field == "url":
        row["source_urls"] = ["https://example.org/other"]
    if field == "identity":
        row["entity_id"] = "unrelated"
    if field == "revision":
        row["claim_revisions"][0]["revision"] += 1
    if field == "untrusted":
        row["status"] = "REVOKED"
    if field == "forged":
        serving["answer"] = row["fact"] = "Món giả định này hoàn toàn không ăn được."
    if field == "extra":
        serving["answer"] += " Lời khẳng định chưa có nguồn."
    if field == "invalid":
        row["claim_revisions"] = [False]
    assert check(BASE + "?", serving)["state"] == "REVIEW"
    assert check(BASE + "?", before)["state"] == "NO_NEW_FLAG"


def test_reported_missing_field_is_checked():
    q = "Sự kiện lịch sử này có bao nhiêu người chứng kiến?"
    answer = {"intent": "HISTORY", "data_status": "PARTIAL", "answer": "Chưa rõ tổng dân số."}
    obs = evaluate_case(q, "HISTORY", answer)["quality_feedback"]["independent_audit"]
    assert "WRONG_GAP" in obs["reasons"]
    answer["answer"] = "Chưa rõ số người chứng kiến."
    assert evaluate_case(q, "HISTORY", answer)["quality_feedback"]["independent_audit"]["state"] == "INCOMPLETE"


@pytest.mark.parametrize("query", ["", None, "a" * 4097, " "])
def test_reader_limits_are_diagnostic(query):
    assert inspect_answer(query, {}, "STABLE_KNOWLEDGE", instant=WHEN)["state"] == "REVIEW"


def test_not_checked_is_distinct_from_no_flags():
    for layer in ["MEDIA_REVIEW", "DYNAMIC_OR_OPERATIONAL"]:
        audit = inspect_answer(BASE, {}, layer, instant=WHEN)
        assert audit["state"] == "OUT_OF_SCOPE" and not note(audit)
    assert summary([{"ok": True}])["missing"] == 1


def test_diagnostic_is_decision_bound_and_queue_is_recomputed(serving):
    engine = SimpleNamespace(answer=lambda q: deepcopy(serving))
    brain = SimpleNamespace(generate=lambda entity, **opts: [
        dict(question=BASE + "?", domain="FOOD"),
        dict(question="Nguồn gốc món ăn Đà Nẵng?", domain="FOOD")])
    loop = SelfQALoop(engine=engine, brain=brain)
    single = loop.run({"name": PLACE}, save_report=False, review_time=WHEN)
    assert single["independent_review"]["review_rows"] == [2]
    report = loop.run_many([{"name": PLACE}, {"name": PLACE}], limit=4,
                           save_report=False, review_time=WHEN)
    rows = report["quality_checks"]
    assert report["independent_review"] == summary(rows)
    assert report["independent_review"]["review_rows"] == [2, 4]
    assert report["independent_review"]["passed_to_review"] == [n for n in (2, 4) if rows[n-1]["ok"]]
    assert report["passed"] == sum(row["ok"] for row in rows)
    assert all(r["decision_sha256"] == observation_digest(decision_payload(r)) for r in rows)
    rows[1]["independent_audit"]["state"] = "NO_NEW_FLAG"
    assert rows[1]["decision_sha256"] != observation_digest(decision_payload(rows[1]))


@pytest.mark.parametrize("ending,expected", [
    ("Năm 1870 là mốc mở bến.", "REVIEW"),
    ("Năm 1870 là mốc mở bến. Bến đi vào hoạt động năm 1870.", "REVIEW"),
    ("Năm 1870 là mốc mở bến. Vùng này được lập thành thị trấn năm 1920.", "NO_NEW_FLAG"),
    ("Vùng đất hình thành từ thế kỷ XV. Thương cảng phát triển vào thế kỷ XVII.", "NO_NEW_FLAG"),
])
def test_anchored_history_requires_distinct_events(reviewed_answer, ending, expected):
    answer = reviewed_answer(PLACE, "topic:09", "HISTORY", ending)
    query = "Lịch sử hình thành và các mốc thời gian của Đà Nẵng?"
    audit = inspect_answer(query, answer, "STABLE_KNOWLEDGE", instant=WHEN)
    assert audit["state"] == expected
    extra = query[:-1] + " và công trình nào còn lại?"
    assert "POSSIBLE_CLAUSE" in inspect_answer(extra, answer, "STABLE_KNOWLEDGE",
                                              instant=WHEN)["reasons"]


def test_generic_source_only_cannot_imply_full_question_coverage(serving):
    audit = check("Món nào gắn với Đà Nẵng?", serving)
    assert audit["scope"] == "TRACE_ONLY" and audit["checked_records"] == 1
    assert "chưa xét độ đủ ý" in note(audit)
    serving["knowledge_evidence"][0]["claim_revisions"][0]["revision"] += 1
    assert check("Món nào gắn với Đà Nẵng?", serving)["state"] == "REVIEW"


def test_reference_is_not_malformed_or_revoked(serving):
    serving["data_status"] = "REFERENCE"
    row = serving["knowledge_evidence"][0]
    row["status"] = "REFERENCE"
    audit = check(BASE + "?", serving)
    assert audit["state"] == "REVIEW"
    assert "REFERENCE_EVIDENCE" in audit["reasons"]
    assert "INVALID_RECORD" not in audit["reasons"]
    assert "tham khảo" in note(audit) and audit["checked_records"] == 0
    row["status"] = "REVOKED"
    assert "UNCONFIRMED_RECORD" in check(BASE + "?", serving)["reasons"]
