"""Fictional domestic ranking decisions. No claim about a real site."""
from copy import deepcopy
import pytest

from heritage_scope import historical_assertion
from test_reviewed_answer_scopes import answer_frozen, claim
from selfqa_feedback_loop import offline

SITE = "Cầu Rồng"
ID = "poi:dragon-bridge-da-nang"
URL = "https://example.invalid/decision"
VALUE = ("Ngày 29/02/2024, Thủ tướng Chính phủ xếp hạng Cầu Rồng "
         "là di tích quốc gia đặc biệt theo Quyết định 123/QĐ-TTg.")


def example():
    row = claim("mock:domestic", ID, SITE, "topic:16", "HERITAGE", VALUE, URL)
    row.update(event_date="2024-02-29", event_year=2024)
    row["provenance"][0].update(status="VERIFIED", revision=2, topic_id="topic:16", entity_id=ID,
                                 source="Thủ tướng Chính phủ", date_issued="2024-02-29")
    return row


@pytest.mark.parametrize("q", [
    "Cầu Rồng được xếp hạng di tích quốc gia đặc biệt năm nào?",
    "Quyết định nào xếp hạng Cầu Rồng là di tích quốc gia đặc biệt?",
])
def test_exact_domestic_decision_keeps_unchanged_evidence(q, answer_frozen):
    row = example()
    original = deepcopy(row)
    with offline():
        result = answer_frozen(q, [row])
    if "năm nào" in q:
        # The separate answer detail check still requires explicit year wording.
        assert result["data_status"] == "PARTIAL"
        assert "năm xếp hạng di tích quốc gia" in result["answer_scope_gaps"]
    else:
        assert result["data_status"] == "VERIFIED"
    evidence, = result["knowledge_evidence"]
    assert evidence["entity_id"] == ID and evidence["claim_key"] == "topic:16"
    assert evidence["fact"] == VALUE and VALUE in result["answer"]
    assert evidence["claim_revisions"] == [{"knowledge_id": "mock:domestic", "revision": 2}]
    assert evidence["source_urls"] == [URL] and row == original


@pytest.fixture(params=["decision", "rank"])
def job(request):
    return dict(active_rank_query=True, history_field=request.param, history_subject=SITE.lower(), facet="topic:16",
                entity={"name": SITE, "entity_id": ID, "is_geographic": True})


@pytest.mark.parametrize("change", [
    {"event_date": None}, {"event_date": "2024-02-28"}, {"event_year": "2024"}, {"event_year": 2023},
    {"status": "REVOKED"}, {"publication_authorized": False}, {"entity_id": "another"},
    {"entity": "Địa danh khác"}, {"domain": "HISTORY"}, {"topic_id": "topic:27"},
    {"related_entity_id": "another"}, {"claim_subject": "Di tích khác"}, {"sources": []},
    {"event_date": "2023-02-29", "event_year": 2023, "value": VALUE.replace("2024", "2023")},
    {"event_date": "2996-02-29", "event_year": 2996, "value": VALUE.replace("2024", "2996")},
])
def test_reject_unbound_records(change, job):
    assert not historical_assertion(dict(example(), **change), job)


@pytest.mark.parametrize("change", [
    {"date_issued": None}, {"date_issued": "2024-02-28"}, {"entity_id": None},
    {"topic_id": "topic:15"}, {"url": "https://example.invalid/bad"}, {"revision": 1},
    {"status": "REVOKED"}, {"source": "Cơ quan khác"}, {"source": None}, {"revision": 2.0},
])
def test_reject_unbound_decision_provenance(change, job):
    row = example()
    row["provenance"][0].update(change)
    assert not historical_assertion(row, job)


@pytest.mark.parametrize("value", [
    VALUE.replace("xếp hạng", "chưa xếp hạng"), VALUE.replace("xếp hạng", "dự kiến xếp hạng"),
    VALUE.replace(SITE, "Cầu Rộng"), VALUE.replace(SITE, SITE+" và Cầu Mẫu"),
    VALUE.replace(SITE, "Cầu Mẫu, "+SITE), VALUE.replace(SITE, SITE+" (cũ)"),
    VALUE.replace("QĐ-TTg", "QĐ-UBND"), VALUE.replace("123/", "0/"),
    VALUE.replace("29/02", "02/29"), VALUE.replace("quốc gia đặc biệt", "quốc gia"),
    VALUE.replace("Thủ tướng Chính phủ", "UNESCO"), "Có lẽ " + VALUE, VALUE + " Đã thu hồi.",
    VALUE + " " + VALUE, VALUE + " Cơ quan khác đã bác bỏ.", VALUE[:-1] + "?",
])
def test_only_one_exact_affirmative_decision(value, job):
    assert not historical_assertion(dict(example(), value=value), job)


def test_subject_and_request_binding(job):
    row = example()
    assert historical_assertion(row, job)
    assert not historical_assertion(row, dict(job, history_subject="rồng"))
    assert not historical_assertion(row, dict(job, hold=True))
    assert not historical_assertion(row, dict(job, entity=dict(job["entity"], entity_id="other")))
    second = dict(row["provenance"][0], date_issued="2021-01-01", url="https://example.invalid/other")
    row["sources"].append(second["url"])
    row["provenance"].append(second)
    assert not historical_assertion(row, job)


def test_canonical_compound_name_and_diacritics(job):
    name = "Cầu Mẫu – Cổng Đông"
    job = dict(job, history_subject="cầu mẫu cổng đông", entity=dict(job["entity"], name=name))
    row = dict(example(), entity=name, value=VALUE.replace(SITE, "Cầu mẫu - Cổng Đông"))
    assert historical_assertion(row, job)
    for alias in ("Cầu Mẫu", "Cầu Mẫu và Cổng Đông", "Cầu Mẫu Cổng Đông", "Cau Mau - Cong Dong"):
        assert not historical_assertion(dict(row, value=VALUE.replace(SITE, alias)), job)


def test_competing_decision_numbers_cannot_be_arbitrated(answer_frozen):
    q = "Quyết định nào xếp hạng Cầu Rồng là di tích quốc gia đặc biệt?"
    row = example()
    other = dict(row, knowledge_id="mock:variant", value=VALUE.replace("123/", "456/"))
    with offline():
        for records in ([row, other], [other, row]):
            result = answer_frozen(q, records)
            assert result["data_status"] != "VERIFIED"
            assert not result["knowledge_evidence"]


@pytest.mark.parametrize("query", [
    *[f"Quyết định nào xếp hạng Cầu Rồng {tail} là di tích quốc gia đặc biệt?"
      for tail in ("cũ", "số 2", "và Cổng Mẫu", "ở huyện Mẫu", "hoặc Cổng Đông")],
    "Cầu Rồng được xếp hạng di tích quốc gia đặc biệt theo Quyết định 456/QĐ-TTg?",
    "Quyết định nào xếp hạng Cầu Rồng là di tích quốc gia đặc biệt đã bị thu hồi?",
    "Cầu Rồng và Cổng Mẫu được xếp hạng di tích quốc gia đặc biệt vào năm nào?",
    "Cầu Rồng được xếp hạng di tích quốc gia đặc biệt khi nào và do ai quản lý?",
])
def test_do_not_truncate_subject_or_requested_action(query, answer_frozen):
    with offline():
        result = answer_frozen(query, [example()])
    assert result["data_status"] != "VERIFIED"
    assert not result["knowledge_evidence"]


@pytest.mark.parametrize("change", [
    {"valid_from": "2999-01-01"}, {"valid_from": "bad date"}, {"conflicts": ["other"]},
    {"conflict_count": 1}, {"decision_number": "456/QĐ-TTg"}, {"decision_date": "2022-01-01"},
])
def test_require_current_consistent_sources_and_record(change, job):
    row = example()
    assert not historical_assertion(dict(row, **change), job)
    row["provenance"][0].update(change)
    assert not historical_assertion(row, job)


@pytest.mark.parametrize("change", [
    {"date_issued": "2023-02-28"}, {"source": "Cơ quan khác"}, {"conflict_count": 1},
    {"valid_from": "2999-01-01"}, {"date_issued": None}, {"topic_id": "topic:27"},
])
def test_duplicate_current_citation_must_agree_in_any_order(change, job):
    row = example()
    item, = row["provenance"]
    alt = dict(item, **change)
    for order in ([item, alt], [alt, item]):
        assert not historical_assertion(dict(row, provenance=order), job)
    assert historical_assertion(dict(row, provenance=[item, dict(item)]), job)


def test_untied_secondary_source_cannot_corroborate(job):
    row = example()
    url = "https://example.invalid/secondary"
    row["sources"].append(url)
    assert not historical_assertion(row, job)
    secondary = dict(row["provenance"][0], url=url, source="Danh mục", date_issued=None, revision=1)
    row["provenance"].append(secondary)
    assert not historical_assertion(row, job)
    secondary["revision"] = 2
    assert historical_assertion(row, job)
    secondary["publication_authorized"] = False
    assert not historical_assertion(row, job)
