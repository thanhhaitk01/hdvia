"""An island and its archipelago are different geographic subjects."""
import pytest

from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


@pytest.fixture
def missing_archipelago_seed(monkeypatch):
    import knowledge_recognition as recognition

    seeds = recognition._recognition_seed_rows()
    remaining = [row for row in seeds if row["id"] != "poi:cat-ba-archipelago"]
    assert len(remaining) == len(seeds) - 1
    monkeypatch.setattr(recognition, "_recognition_seed_rows", lambda: remaining)
    recognition.build_index.cache_clear()
    try:
        yield
    finally:
        recognition.build_index.cache_clear()


@pytest.mark.parametrize("question, mention", [
    ("Quần đảo Cát Bà thuộc địa phương nào?", "quần đảo cát bà"),
    ("Tôi có thể giới thiệu gì về Quần đảo Cát Bà?", "quần đảo cát bà"),
    ("Quan dao Cat Ba o dau?", "quan dao cat ba"),
])
def test_qualified_archipelago_is_not_a_partial_island_match(question, mention, missing_archipelago_seed):
    result = recognize(question)
    assert result["status"] == "UNRESOLVED_SPECIFIC"
    assert result["entities"] == []
    assert result["unresolved_geographic_mentions"] == [mention]


def test_ordinary_island_identity_is_preserved():
    [island] = recognize("Đảo Cát Bà có vị trí như thế nào?")["entities"]
    assert island["name"] == "Đảo Cát Bà"
    assert island["entity_type"] == "ISLAND"
    assert island["entity_id"] == "rec:3b195ea5a9463d762f97"
    [destination] = recognize("Cát Bà")["entities"]
    assert (destination["entity_id"], destination["entity_type"]) == ("dst:cat-ba", "DESTINATION")


@pytest.mark.parametrize("question", ["Quần đảo Cát Bà ở đâu?", "Quan dao Cat Ba o dau?"])
def test_archipelago_seed_is_a_name_only_and_cannot_borrow_a_location(question, answer_frozen):
    result = recognize(question)
    assert result["status"] == "RECOGNIZED" and not result.get("unresolved_geographic_mentions")
    [subject] = result["entities"]
    assert subject["entity_id"] == "poi:cat-ba-archipelago"
    assert subject["entity_type"] == "ARCHIPELAGO" and subject["name"] == "Quần đảo Cát Bà"
    assert subject["recognition_status"] == "NAME_REFERENCE"
    assert not subject["province"] and not subject["region"]
    with offline():
        empty = answer_frozen(question, [])
        assert empty["data_status"] == "UNKNOWN" and not empty["knowledge_evidence"]
        for name in ("Đảo Cát Bà", "Cát Bà"):
            [other] = recognize(name)["entities"]
            row = claim("qa:location:" + other["entity_id"], other["entity_id"], name,
                        "topic:01", "GEOGRAPHY", f"{name} thuộc Hải Phòng.")
            location = {**row, "related_entity_id": "adm:31",
                        "provenance": [{**row["provenance"][0], "related_entity_id": "adm:31"}]}
            answer = answer_frozen(question, [location])
            assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Đảo Cát Bà và quần đảo Cát Bà có phải là một không?",
    "Quần đảo Cát Bà khác đảo Cát Bà ở điểm nào?",
])
def test_comparison_preserves_known_and_unknown_subjects(question, missing_archipelago_seed):
    result = recognize(question)
    assert result["purpose"] == "COMPARE"
    assert result["unresolved_geographic_mentions"] == ["quần đảo cát bà"]
    assert [entity["name"] for entity in result["entities"]] == ["Đảo Cát Bà"]
    answer = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert answer["data_status"] == "UNKNOWN"
    assert answer["places"] == answer["knowledge_evidence"] == []
    assert [entity["name"] for entity in answer["subjects"]] == ["Đảo Cát Bà"]
    assert answer["scope_resolution"]["unresolved_subjects"] == ["quần đảo cát bà"]


def test_exact_indexed_archipelago_keeps_its_independent_identity(monkeypatch, missing_archipelago_seed):
    from knowledge_recognition import _recognition_seed_rows

    seed = {"id": "fixture:archipelago", "name": "Quần đảo Cát Bà",
            "type": "ARCHIPELAGO", "aliases": [], "topics": []}
    seeds = [*_recognition_seed_rows(), seed]
    monkeypatch.setattr("knowledge_recognition._recognition_seed_rows", lambda: seeds)
    from knowledge_recognition import build_index
    build_index.cache_clear()
    try:
        result = recognize("Đảo Cát Bà và Quần đảo Cát Bà có phải là một không?")
        assert result["purpose"] == "COMPARE"
        assert result["status"] == "RECOGNIZED"
        assert [row["name"] for row in result["entities"]] == ["Đảo Cát Bà", "Quần đảo Cát Bà"]
        assert result["entities"][1]["entity_id"] == seed["id"]
    finally:
        build_index.cache_clear()


def test_exact_archipelago_location_reads_only_its_reviewed_province_relation(answer_frozen, monkeypatch):
    from knowledge_recognition import _recognition_seed_rows, build_index

    subject = "Quần đảo Đèn Mẫu"
    seed = {"id": "qa:sample-archipelago", "name": subject, "type": "ARCHIPELAGO", "aliases": [], "topics": []}
    seeds = [*_recognition_seed_rows(), seed]
    monkeypatch.setattr("knowledge_recognition._recognition_seed_rows", lambda: seeds)
    row = claim("qa:sample-archipelago-location", seed["id"], subject, "topic:01", "GEOGRAPHY",
                f"{subject} thuộc Hải Phòng.")
    location = {**row, "related_entity_id": "adm:31",
                "provenance": [{**row["provenance"][0], "related_entity_id": "adm:31"}]}
    question = subject + " ở đâu?"
    build_index.cache_clear()
    try:
        with offline():
            assert answer_frozen(question, [row])["data_status"] == "UNKNOWN"
            result = answer_frozen(question, [location])
            assert result["data_status"] == "VERIFIED" and result["answer"] == location["value"]
            assert result["subjects"] == [{"entity_id": seed["id"], "entity_type": "ARCHIPELAGO", "name": subject}]
            assert result["knowledge_evidence"][0]["source_urls"] == location["sources"]
            for changes in ({"related_entity_id": "adm:48"}, {"publication_authorized": False},
                            {"value": location["value"].replace(".", "?")}, {"entity_id": "dst:cat-ba"}):
                unknown = answer_frozen(question, [{**location, **changes}])
                assert unknown["data_status"] == "UNKNOWN" and not unknown["knowledge_evidence"]
            contradictory = {**location, "related_entity_id": "adm:48",
                             "provenance": [{**row["provenance"][0], "related_entity_id": "adm:48"}]}
            assert answer_frozen(question, [contradictory])["data_status"] == "UNKNOWN"
    finally:
        build_index.cache_clear()
