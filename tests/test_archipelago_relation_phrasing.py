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
    "không thuộc về thành phố Hải Phòng.",
    "không hề thuộc thành phố Hải Phòng.",
    "không phải là một quần đảo thuộc thành phố Hải Phòng.",
    "không nằm trong phạm vi hành chính của thành phố Hải Phòng.",
    "chẳng hề nằm trong địa giới hành chính của TP.Hải Phòng.",
    "không còn là một cụm đảo trực thuộc TP. Hải Phòng.",
    "là một quần đảo không thuộc quyền quản lý hành chính của Hải Phòng.",
])
@pytest.mark.parametrize("prompt", [CASE.question, "Quần đảo Cát Bà thuộc thành phố nào?"])
def test_archipelago_rejects_direct_conflict_for_same_parent(answer_frozen, denial, prompt):
    row = _sample("nằm trên địa bàn thành phố Hải Phòng.")
    other = dict(_sample(denial), knowledge_id="mock:archipelago:denial")
    with offline():
        for rows in ([row, other], [other, row]):
            result = answer_frozen(prompt, rows)
            assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
        for ignored in (dict(other, status="REVOKED"), _sample("không thuộc thành phố Đà Nẵng.", "adm:48")):
            result = answer_frozen(prompt, [row, ignored])
            assert result["data_status"] == "VERIFIED" and result["answer"] == row["value"]
        assert answer_frozen(prompt, [other])["data_status"] == "UNKNOWN"


@pytest.mark.parametrize("detail", [
    "không thuộc về thành phố Hải Phòng?",
    "không chỉ thuộc thành phố Hải Phòng.",
    "không nằm trên tuyến phà của thành phố Hải Phòng.",
    "không phải là một điểm du lịch thuộc thành phố Hải Phòng.",
    "không có chuyến tàu từ thành phố Hải Phòng.",
    "không thuộc thành phố Hải Phòng vào thời điểm năm 1910.",
    "không thuộc quyền quản lý của doanh nghiệp ở TP.Hải Phòng.",
    "không phải không thuộc thành phố Hải Phòng.",
    "không thuộc về thành phố Đà Nẵng.",
    "thuộc về thành phố Hải Phòng.",
])
def test_other_statements_do_not_change_approved_relation(answer_frozen, detail):
    row = _sample("thuộc TP.Hải Phòng.")
    unrelated = dict(_sample(detail), knowledge_id="mock:archipelago:context")
    with offline():
        result = answer_frozen(CASE.question, [unrelated, row])
        assert result["data_status"] == "VERIFIED" and result["answer"] == row["value"]
        assert [r["claim_ids"] for r in result["knowledge_evidence"]] == [[row["knowledge_id"]]]
        assert answer_frozen(CASE.question, [unrelated])["data_status"] == "UNKNOWN"


_PRESENT = ("hiện", "hiện tại", "hiện nay", "nay", "bây giờ")


@pytest.mark.parametrize("prompt", [CASE.question, "Quần đảo Cát Bà thuộc thành phố nào?"])
@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("heading", [
    SUBJECT, *(f"{SUBJECT} {word}" for word in _PRESENT),
    *(f"{word.capitalize()}, {SUBJECT.lower()}" for word in _PRESENT),
])
@pytest.mark.parametrize("kind", ["current", "withdrawn", "future", "other_parent", "unbound", "question"])
def test_present_denial_only_blocks_current_bound_parent(answer_frozen, prompt, first, heading, kind):
    positive = _sample("thuộc thành phố Hải Phòng.")
    parent = "adm:48" if kind == "other_parent" else "adm:31"
    city = "Đà Nẵng" if kind == "other_parent" else "Hải Phòng"
    denial = dict(_sample("", parent), knowledge_id="mock:denial",
                  value=f"{heading} không thuộc thành phố {city}.")
    if kind == "withdrawn":
        denial["status"] = "REVOKED"
    elif kind == "future":
        denial["valid_from"] = "2999-01-01"
    elif kind == "unbound":
        denial["provenance"][0]["related_entity_id"] = None
    elif kind == "question":
        denial["value"] = denial["value"][:-1] + "?"
    with offline():
        result = answer_frozen(prompt, [denial, positive] if first else [positive, denial])
    assert denial["value"] not in result["answer"]
    if kind == "current":
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
        assert positive["value"] not in result["answer"]
    else:
        assert result["data_status"] == "VERIFIED" and result["answer"] == positive["value"]
        evidence, = result["knowledge_evidence"]
        assert evidence["fact"] == positive["value"] and evidence["source_urls"] == positive["sources"]
        assert evidence["claim_ids"] == [positive["knowledge_id"]]


def test_mixed_current_and_expired_denials_never_create_a_new_affirmation(answer_frozen):
    yes = _sample("thuộc TP.Hải Phòng.")
    no = dict(_sample("hiện nay không còn nằm trên địa bàn thành phố Hải Phòng."),
              knowledge_id="mock:denial", topic_id="topic:14", domain="ADMIN")
    expired = dict(no, knowledge_id="mock:expired", valid_to="2020-01-01")
    unrelated = dict(_sample("hiện nay không chỉ thuộc TP.Hải Phòng."), knowledge_id="mock:other")
    double = dict(_sample("hiện không phải không thuộc TP.Hải Phòng."), knowledge_id="mock:double")
    opening = dict(no, value="Hiện nay quần đảo Cát Bà không thuộc TP.Hải Phòng.")
    with offline():
        controls = [yes, expired, unrelated, double]
        result = answer_frozen(CASE.question, controls)
        assert result["answer"] == yes["value"] and result["data_status"] == "VERIFIED"
        for rows in (controls + [no], [no] + controls, [no], [yes, opening],
                     [_sample("hiện nay thuộc thành phố Hải Phòng.")],
                     [dict(yes, value="Hiện nay, quần đảo Cát Bà thuộc TP.Hải Phòng.")]):
            result = answer_frozen(CASE.question, rows)
            assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
            assert all(r["value"] not in result["answer"] for r in rows)
