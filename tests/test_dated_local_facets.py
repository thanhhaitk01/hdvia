"""Exercise dated claims in an in-memory, stopped QA fixture only."""
from types import SimpleNamespace
import json
import unicodedata
import pytest

import knowledge_layer
from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import recognize
from qa.frozen_answer_scope import stopped_review_scope
from self_qa_loop import evaluate_case
from selfqa_catalog import catalog
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import claim

CASES = [(q, "RELATIONSHIPS") for q in catalog() if "liên hệ với những địa điểm" in q]
CASES += [(q, "RELIGION") for q in catalog() if "cơ sở thờ tự và nghi lễ" in q]
RITE = "topic:20/ritual_practice"
FIELDS = {
    "RELATIONSHIPS": {
        "topic:36": "Bảo tàng Mẫu nằm ở {place} trong mô phỏng.",
        "topic:15": "Nhân vật hư cấu Mẫu sống tại {place} trong mô phỏng.",
        "topic:12": "Triển lãm Mẫu diễn ra tại {place} trong mô phỏng.",
        "topic:16": "Di tích Mẫu thuộc {place} trong mô phỏng.",
    },
    "RELIGION": {
        "topic:20": "Hồ sơ giả lập ở {place} ghi nhận tôn giáo và tín ngưỡng của cộng đồng Mẫu.",
        "topic:21": "Miếu Mẫu ở {place} là cơ sở thờ tự của cộng đồng giả lập.",
        RITE: "Cộng đồng giả lập tại {place} tổ chức nghi lễ dâng hương ở Miếu Mẫu.",
    },
}


def records(question, domain):
    entity, = recognize(question)["entities"]
    return [claim(f"mock:{i}", entity["entity_id"], entity["name"], topic, domain,
                  text.format(place=entity["name"]), f"https://fixture-{i}.invalid/fact")
            for i,(topic,text) in enumerate(FIELDS[domain].items())]


@pytest.fixture
def measure(monkeypatch):
    def run(question, domain, rows, alter=None):
        ledger = SimpleNamespace(snapshot=lambda:tuple(json.dumps(r).encode() for r in rows))
        dispatch = SimpleNamespace(current_many=lambda keys:{})
        monkeypatch.setenv("VERCEL_ENV", "qa")
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
        monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
        monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
        monkeypatch.setattr(knowledge_layer,"configured_postgres",lambda:ledger)
        monkeypatch.setattr(knowledge_layer,"postgres_enabled",lambda:True)
        with offline(), stopped_review_scope(ledger, dispatch):
            result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
            if alter:
                alter(result)
            verdict = evaluate_case(question,domain,result)
            return result, verdict
    return run


@pytest.mark.parametrize("q,domain", CASES)
@pytest.mark.parametrize("scenario", ["plain", "start", "year", "both", "year_in_text"])
def test_dated_facets(measure,q,domain,scenario):
    assert len(CASES) == 16
    rows = records(q,domain)
    target = rows[2]
    if scenario in {"start","both"}:
        target["valid_from"] = "2020-03-01"
    if scenario in {"year","both","year_in_text"}:
        target["event_year"] = 2024
    if scenario == "year_in_text":
        target["value"] = "Năm 2024, " + target["value"]
    result, verdict = measure(q,domain,rows)
    assert result["data_status"] == "VERIFIED", result["answer"]
    assert verdict["ok"], (verdict["failures"],result["answer"])
    delivered, = [r for r in result["knowledge_evidence"] if r["claim_key"]==target["topic_id"]]
    assert delivered.get("valid_from") == target.get("valid_from")
    assert delivered.get("event_year") == target.get("event_year")
    assert delivered["fact"] in result["answer"]
    assert result["answer"].count("2024") == int("event_year" in target)
    assert result["answer"].count("2020-03-01") == int("valid_from" in target)


@pytest.mark.parametrize("q,domain", [CASES[0],CASES[8]])
@pytest.mark.parametrize("fault", ["future", "invalid", "withdrawn", "conflict", "other_site", "removed"])
def test_date_does_not_replace_authority(measure,q,domain,fault):
    rows = records(q,domain)
    target = rows[2]
    target.update(event_year=2024, valid_from="2020-03-01")
    if fault == "future":
        target.update(valid_from="2999-01-01")
    elif fault == "invalid":
        target.update(valid_from="2020-02-31")
    elif fault == "withdrawn":
        target.update(status="REVOKED", publication_authorized=False)
    elif fault == "conflict":
        rows.append(dict(target,knowledge_id="mock:other",value="2024: " + target["value"]))
    elif fault == "other_site":
        target.update(entity_id="dst:qa-other",entity="Thành phố mô phỏng")
    else:
        rows.remove(target)
    result, verdict = measure(q,domain,rows)
    assert not verdict["ok"] and result["data_status"] != "VERIFIED"
    assert target["value"] not in result["answer"]


@pytest.mark.parametrize("q,domain", [CASES[0],CASES[8]])
@pytest.mark.parametrize("fault", ["substitute_start", "remove_start", "change_display_year", "change_revision"])
def test_mismatched_answer_is_still_blocked(measure,q,domain,fault):
    rows = records(q,domain)
    rows[2].update(event_year=2024, valid_from="2020-03-01")
    def alter(result):
        delivered, = [r for r in result["knowledge_evidence"] if r["claim_key"] == rows[2]["topic_id"]]
        if fault == "substitute_start":
            delivered["valid_from"] = "2019-03-01"
        elif fault == "remove_start":
            delivered.pop("valid_from",None)
        elif fault == "change_display_year":
            result["answer"] = result["answer"].replace("2024:", "2023:")
        else:
            delivered["claim_revisions"][0]["revision"] += 1
    _, verdict = measure(q,domain,rows,alter)
    assert not verdict["ok"]



@pytest.mark.parametrize("q,domain", [CASES[0], CASES[8]])
@pytest.mark.parametrize("prefix", [
    "Năm 2023, ", "2023: ", "NĂM 2023 — ", "Vào năm 2023, ", "2023 - ",
    unicodedata.normalize("NFD", "Năm 2023, "),
])
@pytest.mark.parametrize("with_peer", [False, True])
def test_disputed_year_withholds_entire_slot(measure, q, domain, prefix, with_peer):
    rows = records(q, domain)
    target = rows[2]
    target.update(event_year=2024)
    if with_peer:
        rows.append(dict(target, knowledge_id="mock:peer"))
    original = target["value"]
    target["value"] = prefix + original
    result, verdict = measure(q, domain, rows)
    assert not verdict["ok"] and result["data_status"] != "VERIFIED"
    assert original not in result["answer"]
    assert not any(r["claim_key"] == target["topic_id"] for r in result["knowledge_evidence"])
    assert result["cognition"]["synthesis"]["conflicts"] >= 1


@pytest.mark.parametrize("q,domain", [CASES[0], CASES[8]])
@pytest.mark.parametrize("same_start", [False, True])
def test_dated_sources_must_agree(measure, q, domain, same_start):
    rows = records(q, domain)
    target = rows[2]
    target.update(event_year=2024, valid_from="2020-03-01")
    target["value"] += " Bối cảnh trước đó được ghi vào năm 2023."
    url = "https://another.invalid/fact"
    rows.append(dict(target, knowledge_id="mock:peer", sources=[url],
                     provenance=[dict(target["provenance"][0], url=url)],
                     valid_from=target["valid_from"] if same_start else "2019-03-01"))
    result, verdict = measure(q, domain, rows)
    assert verdict["ok"] is same_start
    assert (target["value"] in result["answer"]) is same_start
    if same_start:
        fact, = [r for r in result["knowledge_evidence"] if r["claim_key"] == target["topic_id"]]
        assert fact["valid_from"] == target["valid_from"]
        assert len(fact["claim_revisions"]) == 2
    else:
        assert result["cognition"]["synthesis"]["conflicts"] >= 1


@pytest.mark.parametrize("q,domain", [CASES[0], CASES[8]])
@pytest.mark.parametrize("prefix", ["Vào năm 2024, ", unicodedata.normalize("NFD", "Năm 2024, "), "2024 - "])
def test_matching_year_needs_no_extra_prefix(measure, q, domain, prefix):
    rows = records(q, domain)
    target = rows[2]
    target.update(event_year=2024, value=prefix + target["value"])
    result, verdict = measure(q, domain, rows)
    assert verdict["ok"]
    assert result["answer"].count("2024") == 1


@pytest.mark.parametrize("q", [
    "Viết bài thuyết minh về sự kiện lịch sử ở Đà Nẵng.",
    "Hãy thuyết minh về sự kiện lịch sử tại Đà Nẵng trên xe.",
])
def test_guide_reconstructs_the_document_before_adding_year(measure, q):
    target = claim("mock:guide", "dst:da-nang", "Đà Nẵng", "topic:12", "RELATIONSHIPS",
                   "Hồ sơ ghi rằng dân làng dựng cổng vào mùa xuân.")
    target["event_year"] = 2024
    result, verdict = measure(q, "GUIDE_SCRIPT", [target])
    assert result["cognition"]["guide_quality"]["synthesis_state"] == "CONTROLLED_NARRATIVE"
    assert result["answer"].count("2024") == 1
    assert "Theo hồ sơ, vào mùa xuân, dân làng dựng cổng." in result["answer"]
    assert "guide_draft_review_required" in verdict["failures"]


@pytest.mark.parametrize("q,domain", CASES)
@pytest.mark.parametrize("opening", ["Trong năm 2023, ", "Năm: 2023. ", "Tháng 5 năm 2023, ",
    "Đầu năm 2023, ", "Giữa năm 2023, ", "Cuối năm 2023, ",
])
def test_extended_date_disputes_do_not_hide_other_topics(measure, q, domain, opening):
    from knowledge_cognition import _typed_value

    rows = records(q, domain)
    target = rows[2]
    target.update(event_year=2024, valid_from="2020-03-01", value=opening + target["value"])
    result, verdict = measure(q, domain, rows)
    assert not verdict["ok"] and result["data_status"] == "PARTIAL"
    assert target["value"] not in result["answer"]
    assert "2024" not in result["answer"]
    assert {r["claim_key"] for r in result["knowledge_evidence"]} == set(FIELDS[domain]) - {target["topic_id"]}
    assert rows[0]["value"] in result["answer"]
    job = {"entity": {"entity_id": target["entity_id"]}, "facet": target["topic_id"]}
    assert not _typed_value(target, job, None)


@pytest.mark.parametrize("q,domain", [CASES[0], CASES[8]])
@pytest.mark.parametrize("opening", [
    "Trong năm 2024, ", "Năm: 2024. ", "Tháng 5 năm 2024, ", "Ngày 12 tháng 5 năm 2024, ",
    "Vào tháng 5/2024, ", "12/05/2024, ", "2024-05-12, ", "Quý II năm 2024, ",
    "Đầu năm 2024, ", "Vào giữa năm 2024, ", "Cuối năm 2024, ",
    "Những ngày đầu năm 2024, ", "Các tháng cuối năm 2024, ",
    "Khoảng cuối năm 2024, ", "Mùa xuân năm 2024, ", "Vào mùa hè năm 2024, ",
    "Trong nửa đầu năm 2024, ", "Vào cuối tháng 5 năm 2024, ", "Giữa quý II năm 2024, ",
    "Nửa sau năm 2024, ", "Trong 6 tháng đầu năm 2024, ", "Trong 6 tháng cuối năm 2024, ",
    "Sáu tháng đầu năm 2024, ", unicodedata.normalize("NFD", "TRONG SÁU THÁNG CUỐI NĂM 2024, "),
    "Trong sáu tháng đầu của năm 2024, ", "Trong 6 tháng đầu của năm 2024, ",
    "Trong nửa đầu của năm 2024, ", "Trong nửa sau của năm 2024, ", "Trong nửa cuối của năm 2024, ",
    "Trong 6 tháng cuối của năm 2024, ", "Trong sáu tháng cuối của năm 2024, ",
    unicodedata.normalize("NFD", "TRONG NỬA SAU CỦA NĂM 2024, "),
    unicodedata.normalize("NFD", "VÀO CUỐI NĂM 2024, "),
    unicodedata.normalize("NFD", "TRONG NĂM 2024, "),
])
@pytest.mark.parametrize("matches", [True, False])
def test_calendar_headings(measure, q, domain, opening, matches):
    rows = records(q, domain)
    target = rows[2]
    if not matches:
        opening = opening.replace("2024", "2023")
    target.update(event_year=2024, valid_from="2020-03-01", value=opening + target["value"])
    result, verdict = measure(q, domain, rows)
    assert verdict["ok"] is matches
    assert result["answer"].count("2024") == int(matches)
    assert (target["value"] in result["answer"]) is matches

    if matches:
        fact, = [r for r in result["knowledge_evidence"] if r["claim_key"] == target["topic_id"]]
        assert fact["event_year"] == 2024 and fact["valid_from"] == target["valid_from"]
        assert fact["fact"] in result["answer"] and result["answer"].count("2020-03-01") == 1
    else:
        assert result["data_status"] == "PARTIAL"
        assert all(target["sources"][0] not in r["source_urls"] for r in result["knowledge_evidence"])


@pytest.mark.parametrize("q,domain", [CASES[0], CASES[8]])
@pytest.mark.parametrize("context", [
    "Tài liệu công bố đầu năm 2025 ghi nhận rằng ", "Theo báo cáo mùa xuân năm 2023, ",
    "Theo tài liệu xuất bản cuối năm 2023, ", "Năm xuất bản: 2023. ",
    "Giữa hai đợt khảo sát năm 2023, ", "Đầu sách xuất bản năm 2023. ",
    "Theo tài liệu xuất bản nửa sau năm 2023, ", "Theo tài liệu xuất bản trong 6 tháng đầu năm 2023, ",
    "Theo tài liệu xuất bản trong 6 tháng cuối năm 2023, ", "Sáu tháng sau năm 2023, ",
    "Trong nửa sau năm học 2023, ",
    "Theo báo cáo xuất bản trong sáu tháng đầu của năm 2023, ",
    "Theo báo cáo xuất bản trong nửa sau của năm 2023, ",
    "Trong nửa đầu của năm học 2023, ", "Trong nửa cuối của báo cáo năm 2023, ",
    "Sau năm 2023, ", "Của năm 2023, ",
])
def test_incidental_period_is_not_an_event_heading(measure, q, domain, context):
    rows = records(q, domain)
    target = rows[2]
    target.update(event_year=2024, valid_from="2020-03-01", value=context + target["value"])
    result, verdict = measure(q, domain, rows)
    assert verdict["ok"]
    assert "2024: " + target["value"] in result["answer"]
    assert result["answer"].count("2020-03-01") == 1
