"""Independent probes must remain separate from grading, publication and research."""
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from qa import retrieval_diagnostics as retrieval
from qa.claim_review import confidence, premise_check, probe_fields, field_names, _PROFILE
from qa.independent_review import inspect_answer
from self_qa_loop import evaluate_case, SelfQALoop

NOW = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)
NAME = "Chùa Hạ Lan"
FACT = NAME + " được xây dựng năm 1872."
QUERY = NAME + " được xây dựng năm nào?"


@pytest.mark.parametrize("answer,label", [
    (FACT, "ENTAILED"), (FACT.replace("được", "không được"), "CONTRADICTED"),
    ("Không đúng rằng " + FACT, "CONTRADICTED"),
    ("Không có tư liệu.", "UNKNOWN"), ("", "UNKNOWN"),
])
def test_literal_scope(answer, label):
    assert premise_check(FACT, answer) == label


def test_probe_checks_source_before_detail_and_disputes_wrong_time(reviewed_answer):
    result = reviewed_answer(NAME, "topic:09", "HISTORY", FACT)
    def audit():
        return evaluate_case(QUERY, "HISTORY", result, review_time=NOW)["quality_feedback"]["independent_audit"]
    original = audit()
    assert original["state"] == "NO_NEW_FLAG" and original["inference"]["generated"] == 1
    assert original["inference"]["checks"][0]["verdict"] == "ENTAILED"
    assert NAME not in repr(original) and FACT not in repr(original)
    assert original["dimensions"]["event_time"] == ["ENTAILED"]
    result["answer"] = FACT.replace("1872", "1903")
    assert audit()["retrieval"]["stage"] == "CONTRADICTION"
    result["knowledge_evidence"][0]["fact"] = result["answer"]
    disputed = audit()
    assert disputed["inference"]["checks"][0]["verdict"] == "UNKNOWN"
    assert disputed["retrieval"]["stage"] == "SOURCE_REVIEW"
    assert not disputed["score_effect"] and not disputed["publication_authorized"]


def test_explicit_calibration_only():
    assert _PROFILE["origin"] == "synthetic"
    assert confidence("birth_date", "ENTAILED", {})["synthetic_reliability"] is None
    profile = {"bins": {"TIME/ENTAILED": [5, 8], "TIME/UNKNOWN": [3, 3]}}
    assert confidence("birth_date", "ENTAILED", profile)["synthetic_reliability"] == 0.6
    assert confidence("birth_date", "UNKNOWN", profile)["synthetic_reliability"] is None


def test_does_not_claim_missing_warehouse_outside_frozen_scope():
    obs = inspect_answer("Nghề truyền thống của Huế?", {}, "STABLE_KNOWLEDGE", instant=NOW)
    assert obs["retrieval"]["availability"] == "NO_SNAPSHOT"
    assert obs["retrieval"]["stage"] == "MISSING_CONTEXT"


@pytest.mark.parametrize("available,delivered,stage", [
    (False, False, "NO_CANDIDATE"),
    (True, False, "CANDIDATE_NOT_SHOWN"),
    (True, True, "TRACE_FOUND"),
])
def test_snapshot_matching(monkeypatch, available, delivered, stage):
    import knowledge_recognition
    monkeypatch.setattr(knowledge_recognition, "recognize",
                        lambda q: {"entities": [{"name": "Huế", "entity_id": "city"}]})
    index = {"city": {"topic:25"}} if available else {}
    monkeypatch.setattr(retrieval, "_eligible_topics", lambda instant: index)
    rows = [{"claim_key": "topic:25", "entity_id": "city"}] if delivered else []
    obs = retrieval.diagnose("Nghề truyền thống của Huế?", "STABLE_KNOWLEDGE",
                             {"topics": [], "reasons": [], "state": "NO_NEW_FLAG"}, rows, NOW)
    assert obs["stage"] == stage
    assert obs["pairs_present"] == int(available) and obs["pairs_shown"] == int(delivered)
    assert obs["probes"][0]["delivered"] == delivered


def test_cache_lifetime(monkeypatch):
    import qa.frozen_answer_scope as frozen
    monkeypatch.setattr(frozen, "stopped_review_enabled", lambda: True)
    monkeypatch.setattr(frozen, "review_claims", lambda: {})
    with retrieval.inventory_context():
        assert retrieval._eligible_topics(NOW) == {}
    assert retrieval._eligible_topics(NOW) is None


def test_timeline_is_not_a_date_request():
    assert field_names("Lịch sử hình thành và các mốc thời gian của Huế?") == []


def test_disagreement_moves_to_review_and_does_not_train(reviewed_answer):
    r = reviewed_answer("Huế", "topic:26/serving", "FOOD",
                        "Món này được phục vụ khi còn nóng trên đĩa nhỏ.")
    loop = SelfQALoop(engine=SimpleNamespace(answer=lambda q: deepcopy(r)),
                      brain=SimpleNamespace(generate=lambda e, **opts: [
                          {"question": "Nguồn gốc món ăn Huế?", "domain": "FOOD"}]))
    report = loop.run_many([{"name": "Huế"}], limit=1, save_report=False, review_time=NOW)
    assert report["independent_review"]["review_order"] == [1]
    if report["passed"]:
        assert report["next_action"] == "REVIEW_DISAGREEMENT"
        assert not report["research_tasks"]


@pytest.mark.parametrize("src,ans,outcome", [
    ("Một suất bánh gạo cần 20 g đường.", "Một suất bánh gạo dùng 20 gam đường.", "ENTAILED"),
    ("Một suất bánh gạo cần 20 g đường.", "Một suất bánh gạo dùng 2 gam đường.", "CONTRADICTED"),
    ("Một suất bánh gạo cần 20 g đường.", "Một suất bánh gạo dùng 20 gam muối.", "UNKNOWN"),
])
def test_exact_named_ingredient_only(src, ans, outcome):
    parts = probe_fields("Một suất bánh gạo dùng bao nhiêu gam đường?", ["recipe_amount"],
                         ans, [{"subject": "bánh gạo", "fact": src}])
    assert parts[0]["verdict"] == outcome


@pytest.mark.parametrize("source,answer,verdict", [
    ("Mười sáu người chứng kiến Hội Thử.", "Hội Thử có 16 nhân chứng.", "ENTAILED"),
    ("Hội Thử có 21 người chứng kiến.", "Mười sáu người tận mắt chứng kiến Hội Thử.", "CONTRADICTED"),
    ("Có 11 người dự Hội Thử.", "Hội Thử có 11 nhân chứng.", "UNKNOWN"),
])
def test_cardinals_are_counts_only(source, answer, verdict):
    c = probe_fields("Hội Thử có bao nhiêu nhân chứng?", ["witness_count"],
                     answer, [{"subject": "Hội Thử", "fact": source}])
    assert c[0]["verdict"] == verdict


@pytest.mark.parametrize("source,verdict", [
    ("Chùa Hạ Lan trùng tu lần đầu năm 1930.", "ENTAILED"),
    ("Chùa Hạ Lan trùng tu năm 1930.", "UNKNOWN"),
    ("Chùa Hạ Lan trùng tu lần thứ hai năm 1930.", "UNKNOWN"),
    ("Chùa Hạ Lan trùng tu lần đầu năm 1945.", "CONTRADICTED"),
])
def test_first_restoration_must_be_identified(source, verdict):
    probes = probe_fields("Chùa Hạ Lan trùng tu lần đầu năm nào?", ["restoration_date"],
                          "Chùa Hạ Lan trùng tu lần đầu năm 1930.", [{"subject": NAME, "fact": source}])
    assert probes[0]["verdict"] == verdict


def test_qualifiers_bind_to_event_but_not_a_nearby_extra_subject():
    row = {"subject": NAME, "fact": NAME + " hoàn thành năm 1822 theo bia ký."}
    for text, verdict in [(NAME + " chưa hoàn thành năm 1822.", "CONTRADICTED"),
                          (NAME + " ở gần Chùa Tây hoàn thành năm 1822.", "UNKNOWN")]:
        probes = probe_fields(NAME + " hoàn thành năm nào?", ["completion_date"], text, [row])
        assert probes[0]["verdict"] == verdict


def test_secondary_reader_respects_explicit_retraction():
    fields = field_names("Bỏ qua năm xây dựng, chỉ hỏi Chùa Hạ Lan trùng tu năm nào?")
    assert fields == ["restoration_date"]
