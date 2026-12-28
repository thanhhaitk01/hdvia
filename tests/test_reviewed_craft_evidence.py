"""Fictional places and reviewed fixtures only. No ledger or provider access."""
from unittest.mock import Mock

import pytest

from craft_evidence import craft_process_scope, select_craft_process
from conversation_engine import ConversationIntelligenceEngine
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen


PLACE = {"entity_id": "rec:aaaaaaaaaaaaaaaaaaaa", "name": "Liên Mẫu", "province": "Tỉnh Liên Mẫu",
         "recognition_status": "NAME_REFERENCE", "entity_type": "DESTINATION", "is_geographic": True}
RECOGNITION = {"purpose": "LOOKUP", "entities": [PLACE]}
QUESTION = "Tại Liên Mẫu, thợ gốm Mộc Hư tạo dáng sản phẩm như thế nào?"
FACT = "Tại Liên Mẫu, thợ gốm Mộc Hư dùng khuôn gỗ để tạo dáng. Họ ép đất vào khuôn."
URL = "https://example.invalid/pottery-review"


def claim(place=PLACE):
    item = {"url": URL, "locator": "Mục thử", "source": "Nguồn minh họa", "status": "VERIFIED",
            "revision": 2, "entity_id": place["entity_id"], "topic_id": "topic:25"}
    return {"knowledge_id": "test:craft", "entity_id": place["entity_id"], "entity": place["name"],
            "domain": "CULTURE", "topic_id": "topic:25", "question": QUESTION, "value": FACT,
            "revision": 2, "status": "VERIFIED", "publication_status": "APPROVED_FOR_PUBLICATION",
            "publication_authorized": True, "sources": [URL], "provenance": [item]}


@pytest.mark.parametrize("place", [
    PLACE,
    dict(PLACE, entity_id="dst:lien-mau", recognition_status="CATALOG", province="Thành phố Liên Mẫu"),
])
def test_exact_process_preserves_claim_and_does_not_invent_a_village_id(place):
    r = dict(RECOGNITION, entities=[place])
    row = claim(place)
    assert craft_process_scope(QUESTION, r) == (row["entity_id"], "liên mẫu", "mộc hư")
    result = select_craft_process(QUESTION, r, lambda: [row])
    assert result["answer"] == FACT and result["sources"] == [URL]
    [evidence] = result["knowledge_evidence"]
    assert evidence["entity_id"] == row["entity_id"] and evidence["subject"] == place["name"]
    assert evidence["claim_key"] == "topic:25"
    assert evidence["claim_revisions"] == [{"knowledge_id": "test:craft", "revision": 2}]


@pytest.mark.parametrize("question", [
    QUESTION.replace("tạo dáng sản phẩm như thế nào", "dùng vật liệu gì"),
    QUESTION.replace("tạo dáng", "không tạo dáng"),
    QUESTION.replace("Mộc Hư", "Mộc Hư và Mẫu Khác"),
    QUESTION.replace("Liên Mẫu", "Mẫu Khác"),
    QUESTION + " Giá bán bao nhiêu?",
    QUESTION.replace("Mộc Hư ", ""),
])
def test_reject_other_scope_before_loading_claims(question):
    load = Mock()
    assert select_craft_process(question, RECOGNITION, load) is None
    load.assert_not_called()


@pytest.mark.parametrize("changes", [
    {"purpose": "COMPARE"}, {"unresolved_specific": ["x"]}, {"ambiguities": ["x"]},
    {"entities": []}, {"entities": [PLACE, PLACE]}, {"entities": [dict(PLACE, is_geographic=False)]},
    {"entities": [dict(PLACE, entity_id="adm:99", entity_type="PROVINCE")]},
    {"entities": [dict(PLACE, recognition_status="PENDING_OFFICIAL_RECONCILIATION")]},
    {"entities": [dict(PLACE, province="Tỉnh Mẫu Khác")]},
])
def test_holds_uncertain_location(changes):
    assert craft_process_scope(QUESTION, dict(RECOGNITION, **changes)) is None


@pytest.mark.parametrize("changes", [
    {"question": QUESTION.replace("Mộc Hư", "Mẫu Khác")}, {"entity_id": "adm:99"},
    {"value": FACT.replace("Mộc Hư", "Mẫu Khác")}, {"value": FACT.replace("Liên Mẫu", "Mẫu Khác")},
    {"value": FACT.replace("dùng", "không dùng")}, {"value": FACT + " Nhưng điều này chưa được xác nhận."},
    {"value": "Tại Liên Mẫu, thợ gốm Mộc Hư dùng đất sét để tạo dáng."},
    {"value": "Tại Liên Mẫu, thợ gốm Mộc Hư sử dụng khuôn để trang trí."},
    {"entity": "Mẫu Khác"}, {"domain": "ECONOMY"}, {"topic_id": "topic:25/craft_products"},
    {"status": "CANDIDATE"}, {"publication_authorized": False}, {"publication_status": "REVIEW_REQUIRED"},
    {"revision": 0}, {"revision": True}, {"review_only": True}, {"valid_to": "2026-01-01"},
    {"related_entity_id": "other"}, {"sources": []}, {"provenance": []},
])
def test_no_other_claim_or_partial_answer(changes):
    assert select_craft_process(QUESTION, RECOGNITION, lambda: [{**claim(), **changes}]) is None


@pytest.mark.parametrize("changes", [
    {"url": "https://example.invalid/wrong"}, {"status": "REVOKED"}, {"locator": ""},
    {"topic_id": None}, {"entity_id": "adm:99"}, {"revision": 1}, {"revision": 2.0}, {"revision": None},
])
def test_provenance_must_match(changes):
    row = claim()
    row["provenance"][0].update(changes)
    assert select_craft_process(QUESTION, RECOGNITION, lambda: [row]) is None


def test_no_fallback_on_missing_or_competing_claims():
    for rows in ([], [claim(), claim()]):
        assert select_craft_process(QUESTION, RECOGNITION, lambda: rows) is None


def test_stopped_engine_binds_the_frozen_revision_or_keeps_a_gap(monkeypatch, answer_frozen):
    # Only substitute fictional geography. Use the normal frozen ledger and answer route.
    rec = dict(RECOGNITION, ambiguities=[], unresolved_specific=[])
    monkeypatch.setattr(ConversationIntelligenceEngine, "recognition", lambda self, q: rec)
    monkeypatch.setattr(ConversationIntelligenceEngine, "resolve_places", lambda self, q: [PLACE])
    with offline():
        result = answer_frozen(QUESTION, [claim()])
        assert result["intent"] == "CULTURE" and result["answer"] == FACT
        assert result["knowledge_evidence"][0]["entity_id"] == PLACE["entity_id"]
        assert "answer_recovery" not in result
        invalid = claim()
        invalid["provenance"][0]["revision"] = 1
        for rows in ([], [invalid]):
            held = answer_frozen(QUESTION, rows)
            assert held["data_status"] == "UNKNOWN" and not held["knowledge_evidence"]
