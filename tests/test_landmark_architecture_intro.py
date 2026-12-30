"""Synthetic, isolated tests for an exact introduction with an explicit locality."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from learning_recheck import select_landmark_architecture, traceable


QUESTION = "Giới thiệu về kiến trúc cổng Thành Mẫu ở Tỉnh Mẫu?"
URL = "https://example.invalid/architecture"


@pytest.fixture
def pair():
    site = dict(entity_id="test:site", name="Thành Mẫu", entity_type="LANDMARK",
                is_geographic=True, province="Tỉnh Mẫu", recognition_status="NAME_REFERENCE")
    place = dict(entity_id="test:place", name="Tỉnh Mẫu", entity_type="DESTINATION",
                 is_geographic=True, recognition_status="NAME_REFERENCE")
    recognition = dict(purpose="LOOKUP", entities=[site, place], ambiguities=[],
                       unresolved_specific=[], mention_spans=[
                           dict(entity_id=site["entity_id"], start=6, end=8),
                           dict(entity_id=place["entity_id"], start=9, end=11)])
    source = dict(url=URL, source="Fixture", locator="Section 2", status="VERIFIED",
                  entity_id=place["entity_id"], topic_id="topic:27", revision=1)
    row = dict(knowledge_id="qa:gate", revision=1, domain="ARCHITECTURE", topic_id="topic:27",
               entity_id=place["entity_id"], entity=place["name"], question=QUESTION,
               status="VERIFIED", publication_authorized=True, origin_candidate_ids=[12],
               publication_status="APPROVED_FOR_PUBLICATION", sources=[URL], provenance=[source],
               value="Cổng của Thành Mẫu có hai nhịp vòm.")
    return recognition, row


@pytest.mark.parametrize("q", [QUESTION.lower(), QUESTION.replace(" ở ", " tại ")])
def test_intro_is_exact_and_keeps_original_claim_identity(pair, q):
    rec, row = pair
    original = deepcopy(pair)
    result = select_landmark_architecture(q, rec, lambda: (row,))
    assert traceable(result, row)
    assert result["sources"] == [URL]
    assert result["answer"] == row["value"]
    assert result["knowledge_evidence"][0]["entity_id"] == row["entity_id"]
    assert pair == original


@pytest.mark.parametrize("text", [
    "Thành Mẫu có ở Tỉnh Mẫu không?", "Giới thiệu về kiến trúc cổng Thành Khác ở Tỉnh Mẫu?",
    "Giới thiệu về kiến trúc cổng Thành Mẫu ở Tỉnh Khác?", "Giới thiệu về Thành Mẫu ở Tỉnh Mẫu?",
    "Giá vé cổng Thành Mẫu ở Tỉnh Mẫu hôm nay?", QUESTION + " Cổng mở lúc nào?",
])
def test_wrong_question_does_not_read_claims(pair, text):
    rec, _ = pair
    assert select_landmark_architecture(text, rec, Mock(side_effect=AssertionError)) is None


def test_unknown_or_conflicting_locality_does_not_read_claims(pair):
    rec, _ = pair
    site, place = rec["entities"]
    for entities in ([site], [site, place, place], [dict(site, province=""), place],
                     [dict(site, province="Tỉnh Khác"), place],
                     [site, dict(place, recognition_status="PENDING_OFFICIAL_RECONCILIATION")],
                     [site, dict(place, entity_id=site["entity_id"])]):
        wrong = dict(rec, entities=entities)
        assert select_landmark_architecture(QUESTION, wrong, Mock(side_effect=AssertionError)) is None
    for change in (dict(ambiguities=[1]), dict(purpose="COMPARE"), dict(unresolved_specific=["x"]),
                   dict(unresolved_geographic_mentions=["x"])):
        assert select_landmark_architecture(QUESTION, dict(rec, **change), Mock(side_effect=AssertionError)) is None


@pytest.mark.parametrize("change", [
    dict(entity_id="test:other"), dict(entity="Tỉnh Khác"), dict(related_entity_id="test:other"),
    dict(question=QUESTION.replace("cổng", "tường")), dict(topic_id="topic:04"),
    dict(domain="GEOGRAPHY"), dict(value="Cổng Thành Khác có vòm."),
    dict(value="Thành Mẫu có hào. Cổng khác có vòm."),
    dict(value="Gần Thành Mẫu có cổng của Thành Khác."),
    dict(publication_authorized=False), dict(status="REVOKED"), dict(review_only=True),
    dict(publication_status="AWAITING_SCOPE_REVIEW"), dict(origin_candidate_ids=[]),
    dict(origin_candidate_ids=[False]), dict(revision=0), dict(provenance=[]),
])
def test_held_or_unrelated_claim_is_never_used(pair, change):
    rec, row = pair
    assert select_landmark_architecture(QUESTION, rec, lambda: [dict(row, **change)]) is None


def test_duplicate_and_unscoped_source_are_held(pair):
    rec, row = pair
    other = dict(row, question=QUESTION.replace(" ở ", " tại "))
    for rows in ([], [row, row], [row, other], [dict(row, provenance=[dict(row["provenance"][0], entity_id=None)])]):
        assert select_landmark_architecture(QUESTION, rec, lambda: rows) is None


def test_engine_stop_preserves_unconfirmed_locality(monkeypatch, pair):
    import conversation_engine
    import learning_recheck

    rec, _ = pair
    engine = conversation_engine.ConversationIntelligenceEngine()
    monkeypatch.setattr(engine, "recognition", lambda q: rec)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setattr(conversation_engine, "shared_knowledge_authority", lambda: True)
    monkeypatch.setattr(conversation_engine, "_published_cognition_enabled", lambda: True)
    monkeypatch.setattr(learning_recheck, "select_landmark_architecture", Mock(side_effect=AssertionError))
    answer = engine._identity_scoped_answer(QUESTION, "ARCHITECTURE", ["ARCHITECTURE"], [])
    assert answer["scope_resolution"]["state"] == "UNRESOLVED_IDENTITY"
    assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]


@pytest.mark.parametrize("gate,expected", [([True, True], "VERIFIED"), ([True, False], "UNKNOWN")])
def test_engine_checks_access_again_before_return(monkeypatch, pair, gate, expected):
    import answer_recovery
    import conversation_engine
    import knowledge_cognition  # Load before stubbing the ledger for this one call.
    import knowledge_layer

    rec, row = pair
    engine = conversation_engine.ConversationIntelligenceEngine()
    monkeypatch.setattr(engine, "recognition", lambda q: rec)
    monkeypatch.setattr(conversation_engine, "shared_knowledge_authority", lambda: True)
    monkeypatch.setattr(conversation_engine, "_published_cognition_enabled", lambda: True)
    monkeypatch.setattr(answer_recovery, "_enabled", Mock(side_effect=gate))
    monkeypatch.setattr(knowledge_layer, "load_typed_claims", lambda: (row,))
    answer = engine._identity_scoped_answer(QUESTION, "ARCHITECTURE", ["ARCHITECTURE"], rec["entities"])
    assert answer["data_status"] == expected
    if expected == "VERIFIED":
        assert traceable(answer, row)
        assert [subject["entity_id"] for subject in answer["subjects"]] == ["test:site"]
        assert not answer["places"]
    else:
        assert not answer["knowledge_evidence"] and not answer["subjects"]
