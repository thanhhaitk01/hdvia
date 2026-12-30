"""Only current, review-cleared evidence belongs in the chat's verified links."""
import pytest

from answer_recovery import archipelago_location_question, select_archipelago_location
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


def verified_links(rows, status="VERIFIED", *, archived=False):
    import app

    result = {"answer": "Nội dung mẫu.", "data_status": status, "knowledge_evidence": rows}
    with app.app.test_request_context("/api/v1/conversation"):
        reply = app._conversation_reply("Mẫu", result, None, "", False, archived=archived).get_json()
    return reply["answer_basis"].get("verified_sources", [])


@pytest.mark.parametrize("change", [
    {"review_only": True}, {"publication_authorized": False},
    {"publication_policy": "REVIEW_REQUIRED"}, {"source_read_authorized": False},
    {"candidate_id": "candidate:unconfirmed"}, {"status": "REVOKED"},
    {"publication_status": "NOT_PUBLISHED"}, {"revision": False}, {"revision": 0},
    {"valid_from": "2099-01-01"}, {"valid_from": "not a date"}, {"valid_to": "2024-01-01"},
])
def test_chat_does_not_label_held_evidence_as_verified(change):
    held = {"status": "VERIFIED", "source_urls": ["https://example.invalid/held"], **change}
    good = {"status": "VERIFIED", "source_urls": ["https://example.invalid/current"],
            "revision": 2, "valid_from": "2020-01-01", "publication_authorized": True}
    assert verified_links([held]) == []
    assert verified_links([held, good], "PARTIAL") == good["source_urls"]


def test_chat_keeps_eligible_links_once_and_excludes_archived_replies():
    first, second = "https://example.invalid/one", "https://example.invalid/two#page=3"
    legacy = {"status": "VERIFIED", "source_urls": [first, "http://example.invalid/skip"]}
    confirmed = {"status": "VERIFIED", "source_urls": [second, first],
                 "candidate_id": "candidate:confirmed", "curator_approved_for_publication": True,
                 "identity_resolution_status": "DISTINCT_ENTITY_CONFIRMED"}
    assert verified_links([legacy, confirmed]) == [first, second]
    assert verified_links([legacy], archived=True) == []
    assert verified_links([legacy], "UNKNOWN") == []


@pytest.fixture
def archipelago_relation():
    row = claim("qa:location", "poi:cat-ba-archipelago", "Quần đảo Cát Bà",
                "topic:01", "GEOGRAPHY", "Quần đảo Cát Bà thuộc thành phố Hải Phòng.")
    row["related_entity_id"] = "adm:31"
    row["provenance"][0]["related_entity_id"] = "adm:31"
    return row


@pytest.mark.parametrize("question", [
    "Quần đảo Cát Bà ở tỉnh nào?",
    "Quần đảo Cát Bà nằm ở thành phố nào?",
    "Quần đảo Cát Bà nằm tại địa phương nào?",
    "Quần đảo Cát Bà thuộc tỉnh hay thành phố nào?",
    "Quan dao Cat Ba o tinh thanh nao?",
])
def test_administrative_location_uses_only_the_reviewed_relation(question, archipelago_relation, answer_frozen):
    row = archipelago_relation
    with offline():
        result = answer_frozen(question, [row])
        assert result["intent"] == "GEOGRAPHY" and result["data_status"] == "VERIFIED"
        assert result["answer"] == row["value"]
        assert verified_links(result["knowledge_evidence"]) == row["sources"]
        for changes in ({"value": "Quần đảo Cát Bà thuộc tỉnh Hải Phòng."},
                        {"related_entity_id": "adm:48"}, {"entity_id": "dst:cat-ba"},
                        {"review_only": True}):
            missing = answer_frozen(question, [row | changes])
            assert missing["data_status"] == "UNKNOWN" and not missing["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Quần đảo Cát Bà nằm ở tỉnh Quảng Ninh phải không?",
    "Quần đảo Cát Bà ở thành phố Hải Phòng hay Đà Nẵng?",
    "Quần đảo Cát Bà ở huyện nào?",
    "Quần đảo Cát Bà ở tỉnh nào trước đây?",
    "Quần đảo Cát Bà ở tỉnh nào và có gì nổi bật?",
    "Đảo Cát Bà ở tỉnh nào?",
])
def test_named_alternatives_and_other_scopes_are_not_plain_location_lookups(question):
    [entity] = recognize("Quần đảo Cát Bà")["entities"]
    assert not archipelago_location_question(question, entity)


def test_a_province_relation_does_not_identify_a_city_within_the_province():
    subject = {"entity_id": "qa:archipelago", "entity_type": "ARCHIPELAGO", "name": "Quần đảo Mẫu"}
    row = claim("qa:province", subject["entity_id"], subject["name"],
                "topic:01", "GEOGRAPHY", "Quần đảo Mẫu thuộc tỉnh Khánh Hòa.")
    row["related_entity_id"] = "adm:56"
    row["provenance"][0]["related_entity_id"] = "adm:56"
    province = select_archipelago_location("Quần đảo Mẫu ở tỉnh nào?", subject, lambda: [row])
    assert province["answer"] == row["value"]
    assert select_archipelago_location("Quần đảo Mẫu ở thành phố nào?", subject, lambda: [row]) is None


@pytest.mark.parametrize("archived", [False, True])
@pytest.mark.parametrize("restriction", [
    {"review_only": True}, {"publication_authorized": False}, {"status": "REVOKED"},
    {"publication_status": "NOT_PUBLISHED"}, {"valid_from": "2099-12-03"},
    {"status": "REJECTED"}, {"status": "PENDING_REVIEW"}, {"status": "EXPIRED"}, {"status": "CANDIDATE"},
])
def test_restricted_facts_never_escape_in_nested_reply_fields(archived, restriction):
    import app
    import copy
    private = "DO_NOT_PUBLISH_THIS_FACT"
    url = "https://example.invalid/withheld"
    row = {"status": "VERIFIED", "source_urls": [url], "fact": private, **restriction}
    result = {"answer": private, "knowledge_evidence": [row], "data_status": "VERIFIED",
              "sources": [url], "research_references": [url], "predicted_questions": [private]}
    original = copy.deepcopy(result)
    with app.app.test_request_context("/api/v1/conversation"):
        response = app._conversation_reply("Test", result, None, "sensitive-context", False, archived=archived)
        payload = response.get_json()
        assert private not in response.get_data(as_text=True)
        assert url not in response.get_data(as_text=True)
        assert payload["answer_basis"]["data_status"] == "UNKNOWN"
        assert payload["result"]["data_status"] == "UNKNOWN"
        assert payload["replace_workspace"] is False
        assert not payload["context_token"]
    assert result == original


def test_disallowed_shared_url_is_not_repeated_in_partial_response():
    url = "https://example.invalid/same"
    good = {"status": "VERIFIED", "source_urls": [url, "https://example.invalid/different"]}
    held = {"status": "VERIFIED", "source_urls": [url], "review_only": True}
    assert verified_links([good, held], "PARTIAL") == ["https://example.invalid/different"]

def test_facts_are_checked_before_context_or_journey_creation(monkeypatch):
    import app
    blocked = {"data_status": "VERIFIED", "answer": "internal",
               "knowledge_evidence": [{"status": "VERIFIED", "publication_authorized": False}]}
    monkeypatch.setattr(app, "_analyze_before_evidence_check", lambda *a, **kw: (blocked, None))
    result, error = app._ai_query_analyze("test")
    assert not error and not result["knowledge_evidence"] and result["data_status"] == "UNKNOWN"
    assert "internal" not in result["answer"]
