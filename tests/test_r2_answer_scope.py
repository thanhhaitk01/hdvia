"""Dialogue, event scope and independent local examples on stopped read paths."""
from datetime import date, datetime, timezone
from functools import partial

import pytest

from chat_context import contextualize, issue_context, operational_followup, read_context
from reviewed_event_notices import answer_upcoming, upcoming_reference_leads
from test_reviewed_answer_scopes import answer_frozen, claim


PAST = "Những hoạt động nào của lễ hội ở Huế vừa kết thúc đã thực sự diễn ra?"
RECENT_NOTICE = "Theo thông báo vừa qua, lễ hội sắp tới ở Huế dự kiến có hoạt động gì?"
NEXT_YEAR = "Lễ hội ở Huế đã có hoạt động nào được lên kế hoạch cho năm sau chưa?"
PERSON_OR_COMMUNITY = "Những nhân vật hoặc cộng đồng quan trọng nào gắn với Huế?"
ONE_COMMUNITY = "Cho một ví dụ về cộng đồng cụ thể tại Huế và nêu một nét sinh hoạt của họ."


def test_recent_notice_and_next_year_use_announced_scope(answer_frozen):
    for text in (RECENT_NOTICE, NEXT_YEAR):
        result = answer_frozen(text, [])
        assert result["intent"] == "CURRENT_EVENTS"
        assert result["data_status"] == "UNKNOWN"
        assert "cần lịch đúng kỳ tổ chức" in result["answer"]


def test_completed_festival_cannot_quote_a_reviewed_plan(answer_frozen):
    plan = claim("test:r2-festival-plan", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                 "Kế hoạch dự kiến có hoạt động minh họa M123.")
    result = answer_frozen(PAST, [plan])
    assert result["intent"] == "CURRENT_EVENTS"
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
    assert "báo cáo hoặc thông tin xác nhận sau sự kiện" in result["answer"]
    assert "M123" not in result["answer"]


def test_traditional_ritual_stays_distinct_from_the_trip_year(answer_frozen):
    question = "Lễ hội ở Huế thường có nghi lễ truyền thống nào để tôi chuẩn bị tour năm sau?"
    ritual = claim("qa:r2-ritual", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                   "Nghi lễ truyền thống của lễ hội mẫu gồm lễ rước vào ngày lệ.")
    plan = claim("qa:r2-plan", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                 "Kế hoạch dự kiến có chương trình minh họa.")
    result = answer_frozen(question, [plan, ritual])
    assert result["intent"] == "FESTIVAL"
    assert result["data_status"] == "VERIFIED" and result["answer"] == ritual["value"]
    assert answer_frozen(question, [plan])["data_status"] == "UNKNOWN"


def test_next_year_announcement_only_reads_the_matching_edition(answer_frozen, monkeypatch):
    now = datetime(2026, 12, 26, 10, tzinfo=timezone.utc)
    place = {"entity_id": "dst:hue", "name": "Huế"}
    row = {"event_edition_id": "qa:annual-event:2027", "revision": 1, "place_entity_id": place["entity_id"],
           "review_status": "REVIEWED_FULL_OFFICIAL_NOTICE", "source_access_reviewed": True,
           "source_url": "https://vietnamtourism.gov.vn/post/fixture", "issued_at": "2026-12-26T09:00:00+00:00",
           "checked_at": now.isoformat(), "status": "ANNOUNCED", "start": "2027-02-19", "end": "2027-02-20",
           "edition_year": 2027, "title": "Lễ hội Mẫu 2027", "venue": "Quảng trường mẫu",
           "organizer": "Ban tổ chức mẫu", "activity": "Chương trình văn hóa A27",
           "reviewed_document_sha256": "a" * 64}
    other = {**row, "event_edition_id": "qa:annual-event:2026", "edition_year": 2026,
             "start": "2026-12-30", "end": "2026-12-31", "activity": "Chương trình B26"}
    snapshot = {"schema_version": 1, "records": [other, row]}
    monkeypatch.setattr("reviewed_event_notices.answer_upcoming", partial(answer_upcoming, now=now, snapshot=snapshot))
    result = answer_frozen(NEXT_YEAR, [])
    assert result["intent"] == "CURRENT_EVENTS"
    assert result["data_status"] == "PARTIAL" and "dự kiến" in result["answer"]
    assert "A27" in result["answer"] and "B26" not in result["answer"]
    assert not any(row["status"] == "VERIFIED" for row in result["knowledge_evidence"])
    assert answer_upcoming(PAST, place, now=now, snapshot=snapshot) is None
    assert answer_upcoming("Lễ hội Cầu Ngư ở Huế đã có kế hoạch cho năm sau chưa?", place,
                           now=now, snapshot=snapshot) is None


def test_held_calendar_overlap_does_not_establish_the_requested_event_edition(monkeypatch):
    place = {"entity_id": "dst:hue", "name": "Huế"}
    row = {"title": "Đầu mối năm sau", "entity_id": place["entity_id"], "start": "2027-01-02",
           "end": "2027-01-04", "observed_on": "2026-12-20", "review_due": "2027-01-02",
           "source_urls": ["https://example.invalid/held"]}
    other = {**row, "title": "Đầu mối giao năm", "start": "2026-12-30"}
    monkeypatch.setattr("event_reference_leads._load", lambda: [row, other])
    leads = upcoming_reference_leads(NEXT_YEAR, place, today=date(2026, 12, 26))
    assert [lead["title"] for lead in leads] == [row["title"]]
    assert leads[0]["verified"] is False and leads[0]["publication_authorized"] is False


def test_switch_with_unresolved_bridge_reference_asks_for_the_bridge(answer_frozen):
    first = "Viết đoạn mở đầu về cầu ngói Thanh Toàn."
    scope = read_context("test-only-key", issue_context("test-only-key", 1, 1, answer_frozen(first, []),
                                                       message=first), 1, 1)
    assert scope["subjects"] == ["Cầu ngói Thanh Toàn"]
    _, scoped, ask = contextualize("Chuyển sang Mỹ Sơn, cây cầu ấy ở đó có kiến trúc gì?", scope,
                                   explicit_subject=True, explicit_places=("Mỹ Sơn",))
    assert not scoped and "cây cầu nào" in ask
    effective, scoped, ask = contextualize("Kiến trúc của cây cầu ấy thế nào?", scope)
    assert "Cầu ngói Thanh Toàn" in effective and not scoped and not ask


def test_spoken_tour_preserves_both_supplied_options():
    reviewed = {"operations": {"kind": "SUPPLIED_TOUR", "days": [
        {"day": 1, "source_text": "Huế"}, {"day": 2, "source_text": "Hội An hoặc Đà Nẵng"},
        {"day": 3, "source_text": "Mỹ Sơn"},
    ]}}
    query, scoped, ask = contextualize("Nhắc lại điểm dừng ngày thứ hai nhé.", {"journey_id": 1})
    assert scoped and not ask
    assert "Hội An hoặc Đà Nẵng" in operational_followup(query, reviewed)["answer"]


def test_performance_venue_does_not_select_a_different_art(answer_frozen):
    query = "Hát Xoan Phú Thọ có thường được diễn xướng tại điện Hòn Chén ở Huế không?"
    unrelated = claim("qa:nhac", "dst:hue", "Huế", "topic:22", "CULTURE",
                       "Nhã nhạc có không gian diễn xướng tại điện Hòn Chén trong dữ kiện thử.")
    result = answer_frozen(query, [unrelated])
    assert result["intent"] == "CULTURE" and result["data_status"] == "UNKNOWN"
    assert "không gian diễn xướng" in result["answer"]
    assert not result["knowledge_evidence"] and "Nhã nhạc" not in result["answer"]


def _example(ident, title, kind, activity, *, revision=2, **metadata):
    topic = {"person": "topic:15", "community": "topic:17"}[kind]
    row = claim("qa:" + ident, "dst:hue", "Huế", topic, "PEOPLE", f"{title} {activity} tại Huế.",
                "https://example.invalid/fixture/" + ident)
    return {**row, "claim_slot": f"{kind}:{ident}", "claim_subject": title, "revision": revision, **metadata}


def test_multiple_independent_people_examples_and_duplicates(answer_frozen):
    person = _example("person", "Người Mẫu", "person", "hướng dẫn nghề dệt")
    first = _example("first", "Xóm Mẫu", "community", "duy trì nghề đan")
    second = _example("second", "Làng Mẫu", "community", "gìn giữ nghề gốm")
    duplicate = _example("duplicate", "Xóm Mẫu", "community", "duy trì nghề đan", revision=3)
    rows = [person, first, second, duplicate]
    result = answer_frozen(PERSON_OR_COMMUNITY, rows)
    reverse = answer_frozen(PERSON_OR_COMMUNITY, rows[::-1])
    assert result["data_status"] == "VERIFIED"
    assert result["answer"] == reverse["answer"] and result["knowledge_evidence"] == reverse["knowledge_evidence"]
    assert result["answer"].count(first["value"]) == 1
    assert person["value"] in result["answer"] and second["value"] in result["answer"]
    evidence = result["knowledge_evidence"]
    assert len(evidence) == 3 and {e["fact"] for e in evidence} == {r["value"] for r in rows}
    for item in evidence:
        support = [r for r in rows if r["value"] == item["fact"]]
        assert support and len(item["claim_revisions"]) == len(support)
        assert {ref["knowledge_id"]: ref["revision"] for ref in item["claim_revisions"]} == {
            r["knowledge_id"]: r["revision"] for r in support}
        assert set(item["claim_ids"]) == {r["knowledge_id"] for r in support}
        assert set(item["source_urls"]) == {r["sources"][0] for r in support}
    assert set(result["sources"]) == {r["sources"][0] for r in rows}
    selected = answer_frozen(ONE_COMMUNITY, rows)
    assert selected["data_status"] == "VERIFIED"
    assert sum(value in selected["answer"] for value in (first["value"], second["value"])) == 1
    assert person["value"] not in selected["answer"]


def test_people_conflict_with_same_subject_stays_held(answer_frozen):
    first = _example("first", "Xóm Mẫu", "community", "duy trì nghề đan")
    conflict = _example("conflict", "Xóm Mẫu", "community", "không duy trì nghề đan", revision=20)
    person = _example("person", "Người Mẫu", "person", "hướng dẫn nghề dệt")
    assert answer_frozen(ONE_COMMUNITY, [first, conflict])["data_status"] == "UNKNOWN"
    result = answer_frozen(PERSON_OR_COMMUNITY, [first, conflict, person])
    assert result["answer"] == person["value"]
    for unavailable in ({**conflict, "status": "REVOKED"}, {**conflict, "status": "CANDIDATE"},
                        {**conflict, "entity_id": "dst:hanoi"}, {**conflict, "domain": "ARCHITECTURE"}):
        assert answer_frozen(ONE_COMMUNITY, [first, unavailable])["answer"] == first["value"]


@pytest.mark.parametrize("change", [
    {"entity": "huế"}, {"valid_from": "2020-01-01"}, {"event_year": 2008},
    {"rights_verified": True}, {"claim_subject": "xóm mẫu"},
    {"value": "Xóm Mẫu duy trì nghề đan tại Huế!"}, {"publication_authorized": False},
])
def test_local_example_revisions_require_matching_text_and_scope(answer_frozen, change):
    first = _example("first", "Xóm Mẫu", "community", "duy trì nghề đan")
    other = _example("other", "Xóm Mẫu", "community", "duy trì nghề đan", revision=3)
    result = answer_frozen(ONE_COMMUNITY, [{**other, **change}, first])
    assert result["data_status"] == "VERIFIED" and result["answer"] == first["value"]
    item, = result["knowledge_evidence"]
    assert item["claim_revisions"] == [{"knowledge_id": first["knowledge_id"], "revision": first["revision"]}]
    assert item["source_urls"] == result["sources"] == first["sources"]
