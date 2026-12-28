"""Read-only selection of a named archipelago and its exact administrative parent."""
import pytest

from qa.release_reference_cases import CASES, _observe_answer, evaluate
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


CODE = "cat-ba-location"
CASE = CASES[CODE]
SUBJECT = "Quần đảo Cát Bà"


def _sample(relation, parent="adm:31"):
    row = claim(f"mock:archipelago:{parent}", "poi:cat-ba-archipelago", SUBJECT,
                "topic:01", "GEOGRAPHY", f"{SUBJECT} {relation}", CASE.source)
    row["related_entity_id"] = parent
    row["provenance"][0]["related_entity_id"] = parent
    return row


@pytest.mark.parametrize("relation", [
    "nằm trên địa bàn thành phố Hải Phòng.",
    "thuộc TP.Hải Phòng.",
    "là một cụm đảo thuộc thành phố Hải Phòng.",
    "thuộc TP. Hải Phòng.",
])
def test_archipelago_keeps_the_exact_source_sentence(answer_frozen, relation):
    row = _sample(relation)
    with offline():
        result = answer_frozen(CASE.question, [row])
    assert result["data_status"] == "VERIFIED" and result["answer"] == row["value"]
    evidence, = result["knowledge_evidence"]
    assert evidence["fact"] == row["value"] and evidence["source_urls"] == [CASE.source]
    assert evidence["claim_ids"] == [row["knowledge_id"]]
    assert evaluate(CODE, _observe_answer(result)) == "PASS"


@pytest.mark.parametrize("relation", [
    "không nằm trên địa bàn thành phố Hải Phòng.",
    "là một cụm đảo chưa thuộc thành phố Hải Phòng.",
    "là một phần của cụm đảo thuộc thành phố Hải Phòng.",
    "nằm trên địa bàn thành phố Đà Nẵng.",
    "nằm trên thành phố Hải Phòng.",
    "thuộc TPHải Phòng.",
    "thuộc TP.Hải Phòng?",
    "thuộc TP.Hải Phòng hay Đà Nẵng.",
    "thuộc TP.Hải Phòng. Thông tin này chưa được kiểm chứng.",
])
def test_archipelago_does_not_extract_a_partial_relation(answer_frozen, relation):
    with offline():
        result = answer_frozen(CASE.question, [_sample(relation)])
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def test_archipelago_requires_consistent_parent_and_bound_provenance(answer_frozen):
    row = _sample("thuộc TP.Hải Phòng.")
    other = _sample("nằm trên địa bàn thành phố Đà Nẵng.", "adm:48")
    unbound = dict(row, provenance=[dict(row["provenance"][0], related_entity_id=None)])
    with offline():
        for rows in ([row, other], [other, row], [unbound]):
            result = answer_frozen(CASE.question, rows)
            assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
            assert row["value"] not in result["answer"] and other["value"] not in result["answer"]


@pytest.mark.parametrize("denial", [
    "không thuộc TP.Hải Phòng.",
    "không nằm trên địa bàn thành phố Hải Phòng.",
    "không còn trực thuộc thành phố Hải Phòng.",
])
def test_archipelago_rejects_direct_conflict_for_same_parent(answer_frozen, denial):
    row = _sample("nằm trên địa bàn thành phố Hải Phòng.")
    other = dict(_sample(denial), knowledge_id="mock:archipelago:denial")
    with offline():
        for rows in ([row, other], [other, row]):
            result = answer_frozen(CASE.question, rows)
            assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
        for ignored in (dict(other, status="REVOKED"), _sample("không thuộc thành phố Đà Nẵng.", "adm:48")):
            result = answer_frozen(CASE.question, [row, ignored])
            assert result["data_status"] == "VERIFIED" and result["answer"] == row["value"]

