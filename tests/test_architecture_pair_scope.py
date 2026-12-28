"""Exercise real question wording with isolated fictional architecture claims."""
from copy import deepcopy
import pytest
from selfqa_catalog import catalog
from selfqa_feedback_loop import offline
from self_qa_loop import evaluate_case
from test_reviewed_answer_scopes import answer_frozen, claim

PLACES = [(22, 'dst:da-nang', 'Đà Nẵng'), (60, 'dst:hoi-an', 'Hội An'),
          (98, 'dst:hue', 'Huế'), (136, 'dst:ha-noi', 'Hà Nội'),
          (248, 'adm:79', 'Thành phố Hồ Chí Minh')]
F1 = "Công trình Mẫu có cửa giữa và cửa bên."
F2 = "Cửa giữa dùng cho nghi lễ, cửa bên dùng cho sinh hoạt."
URL = "https://architecture.example.invalid/qa"


@pytest.fixture(params=PLACES, ids=[str(n) for n, _, _ in PLACES])
def fixture(request):
    n, eid, name = request.param
    q = catalog()[n-1]
    assert name in q and "kiến trúc" in q
    row = claim("test:arch:focus", eid, name, "topic:27", "ARCHITECTURE", F1+" "+F2, URL)
    row["architecture_annotations"] = [
        dict(work_key="sample", part_key="gate", aspect=aspect, excerpt=text,
             review_status="ANNOTATED_EXISTING_REVIEWED_CLAIM", source_urls=[URL])
        for text, aspect in [(F1,"LAYOUT"),(F2,"FUNCTION")]]
    return q, row


def run(answer_frozen, q, rows):
    with offline():
        result = answer_frozen(q, rows)
        decision = evaluate_case(q, "ARCHITECTURE", result)
        assert not decision["ok"]
        assert result["data_status"] in {"PARTIAL", "UNKNOWN", "REFERENCE"}
        return result


def test_architecture_pair_is_background_without_a_reviewed_explanation(answer_frozen, fixture):
    q, row = fixture
    result = run(answer_frozen, q, [row])
    assert result["data_status"] == "PARTIAL"
    assert result["answer_scope_gaps"] and not result["cognition"]["complete"]
    assert {r["fact"] for r in result["knowledge_evidence"]} == {F1,F2}
    assert all(r["source_urls"] == [URL] for r in result["knowledge_evidence"])


@pytest.mark.parametrize("case", ["missing_source","withdrawn","unapproved","wrong_id","wrong_name",
                                  "wrong_domain","absent_name","absent_domain","wrong_topic","malformed_note","unbound_sentence"])
def test_unqualified_rows_cannot_supply_the_pair(answer_frozen, fixture, case):
    q, row = fixture
    if case == "missing_source": row["sources"] = []
    if case == "withdrawn": row["status"] = "REVOKED"
    if case == "unapproved": row["publication_authorized"] = False
    if case == "wrong_id": row["entity_id"] = "dst:test-other"
    if case == "wrong_name": row["entity"] = "Địa phương khác"
    if case == "wrong_domain": row["domain"] = "FOOD"
    if case == "absent_name": row.pop("entity")
    if case == "absent_domain": row.pop("domain")
    if case == "wrong_topic": row["topic_id"] = "topic:26"
    if case == "malformed_note":
        row["architecture_annotations"][1]["source_urls"] = ["https://example.invalid/unrelated"]
    if case == "unbound_sentence":
        row["architecture_annotations"][1]["excerpt"] = F1
    result = run(answer_frozen, q, [row])
    assert F2 not in result["answer"]
    assert all(F2 not in e["fact"] for e in result.get("knowledge_evidence", []))


def test_conflict_does_not_choose_one_function(answer_frozen, fixture):
    q, row = fixture
    other = deepcopy(row)
    text = "Cửa giữa dùng cho sinh hoạt, cửa bên dùng cho nghi lễ."
    other.update(knowledge_id="test:arch:conflict", value=F1+" "+text)
    other["architecture_annotations"][1]["excerpt"] = text
    for rows in ([row,other], [other,row]):
        result = run(answer_frozen, q, rows)
        assert F2 not in result["answer"] and text not in result["answer"]


@pytest.mark.parametrize("dimension", ["work_key", "part_key", "phase_key"])
def test_separate_components_never_establish_an_explanation(answer_frozen, fixture, dimension):
    q, row = fixture
    row["architecture_annotations"][1][dimension] = "other"
    result = run(answer_frozen, q, [row])
    assert result["answer_scope_gaps"] and not result["cognition"]["complete"]
    facts = {r["fact"]:r["claim_slot"] for r in result["knowledge_evidence"]}
    assert facts[F1] == "sample:gate:layout"
    assert facts[F2] == {"work_key": "other:gate:function", "part_key": "sample:other:function",
                         "phase_key": "sample:gate:function:other"}[dimension]
