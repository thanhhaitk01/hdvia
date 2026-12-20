import pytest
from chat_context import relevant_suggestions


def result(**kw):
    return {"answer":"Thông tin tham khảo về Hội An.", "intent":"HISTORY",
            "data_status":"VERIFIED", "subjects":[{"name":"Hội An", "entity_type":"DESTINATION"}], **kw}


@pytest.mark.parametrize("status", ["CANDIDATE", "UNVERIFIED", "CONFLICT", "CANDIDATE_REVIEW"])
def test_held_legacy_evidence_cannot_generate_suggestion(status):
    r = result(knowledge_evidence=[{"subject":"Hội An", "claim_key":"FOOD", "fact":"Fixture", "status":status}])
    assert relevant_suggestions(r, "Lịch sử Hội An") == []


@pytest.mark.parametrize("status", ["PENDING_RESEARCH", "CONFLICT", "CANDIDATE"])
def test_held_destination_cannot_generate_suggestion(status):
    r = result(destination_context=[{"name":"Hội An", "food":"Fixture", "knowledge_status":status}])
    assert relevant_suggestions(r, "Lịch sử Hội An") == []


@pytest.mark.parametrize("status", ["VERIFIED", "REFERENCE", ""])
def test_existing_reference_and_legacy_evidence_remains_usable(status):
    r = result(knowledge_evidence=[{"subject":"Hội An", "claim_key":"FOOD", "fact":"Fixture", "status":status}])
    assert relevant_suggestions(r, "Lịch sử Hội An") == ["Tìm hiểu ẩm thực của Hội An"]


def test_curated_destination_remains_usable():
    assert relevant_suggestions(result(destination_context=[{"name":"Hội An", "food":"Fixture", "knowledge_status":"CURATED"}]), "Lịch sử Hội An") == ["Tìm hiểu ẩm thực của Hội An"]


def test_other_destination_not_used():
    assert relevant_suggestions(result(knowledge_evidence=[{"subject":"Huế", "claim_key":"FOOD", "fact":"Fixture", "status":"VERIFIED"}]), "Lịch sử Hội An") == []

@pytest.mark.parametrize("status", ["CANDIDATE_REVIEW", "CONFLICT", "UNVERIFIED", "UNKNOWN"])
def test_unreliable_answer_cannot_suggest_even_with_prior_verified_facet(status):
    r = result(knowledge_evidence=[{"subject":"Hội An", "claim_key":"FOOD", "fact":"Fixture", "status":"VERIFIED"}])
    r["data_status"] = status
    assert relevant_suggestions(r, "Lịch sử Hội An") == []
