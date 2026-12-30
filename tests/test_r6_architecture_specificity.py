import pytest

from knowledge_synthesis import collect_facet
from qa.release_reference_cases import CASES
from selfqa_feedback_loop import offline
from test_r2_architecture import architecture
from test_reviewed_answer_scopes import answer_frozen


def _bridge(record_id, revision, text):
    return architecture("poi:thanh-toan-covered-bridge", "Cầu ngói Thanh Toàn", record_id, revision, [
        (text, "test-bridge", "whole", "MATERIAL", {"assertion_key": "bridge-structure"}),
    ])


@pytest.mark.parametrize("generic_id,detailed_id", [("qa:a", "qa:z"), ("qa:z", "qa:a")])
def test_architecture_detail_survives_shared_assertion_with_its_own_source(
        answer_frozen, monkeypatch, generic_id, detailed_id):
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    common = _bridge(generic_id, 8, "Cầu mẫu có kết cấu gỗ.")
    detailed = _bridge(detailed_id, 1, "Cầu mẫu có kết cấu gỗ, mái lợp ngói.")
    board = architecture(common["entity_id"], common["entity"], "qa:yard", 3, [
        ("Nhà mẫu cạnh cầu có sân vuông.", "test-neighbor", "yard", "LAYOUT", {}),
    ])
    question = CASES["bridge-locality-architecture"].question
    with offline():
        result = answer_frozen(question, [common, detailed, board])
        backwards = answer_frozen(question, [board, detailed, common])
    assert result["data_status"] == "VERIFIED"
    assert result["answer"] == backwards["answer"]
    assert result["knowledge_evidence"] == backwards["knowledge_evidence"]
    assert detailed["value"] in result["answer"] and board["value"] in result["answer"]
    assert common["value"] not in result["answer"]
    assert result["answer"].count("kết cấu gỗ") == 1
    evidence = {row["fact"]: row for row in result["knowledge_evidence"]}
    for row in (common, detailed, board):
        assert evidence[row["value"]]["source_urls"] == row["sources"]
        assert evidence[row["value"]]["claim_revisions"] == [
            {"knowledge_id": row["knowledge_id"], "revision": row["revision"]},
        ]


def test_mismatched_roof_material_with_same_assertion_is_held():
    first = _bridge("qa:roof-a", 10, "Cầu mẫu có kết cấu gỗ, mái lợp ngói.")
    second = _bridge("qa:roof-b", 1, "Cầu mẫu có kết cấu gỗ, mái lợp tôn.")
    other = architecture(first["entity_id"], first["entity"], "qa:seat", 1, [
        ("Lan can của cầu mẫu có ghế nghỉ.", "test-bridge", "seat", "FUNCTION", {}),
    ])
    for records in ([first, second, other], [other, second, first]):
        facts, conflicts = collect_facet(records, lambda row: row["value"], "topic:27")
        assert conflicts == ["test-bridge:whole:material"]
        assert [fact["value"] for fact in facts] == [other["value"]]


def test_unannotated_material_conflict_remains_held():
    first = _bridge("qa:annotated", 1, "Cầu mẫu có kết cấu gỗ.")
    second = _bridge("qa:full", 2, "Cầu mẫu có kết cấu gỗ, mái lợp ngói.")
    second.pop("architecture_annotations")
    for rows in ([first, second], [second, first]):
        assert collect_facet(rows, lambda row: row["value"], "topic:27") == ([], ["__unreconciled__"])


def test_roof_detail_and_reviewed_paraphrase_render_once(answer_frozen, monkeypatch):
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    common = _bridge("qa:a", 5, "Kết cấu của cầu mẫu là gỗ.")
    detail = _bridge("qa:b", 2, "Cầu mẫu có kết cấu gỗ, mái lợp ngói.")
    paraphrase = _bridge("qa:c", 3, "Mái cầu mẫu lợp ngói trên kết cấu gỗ.")
    question = CASES["bridge-locality-architecture"].question
    with offline():
        result = answer_frozen(question, [paraphrase, common, detail])
    assert result["answer"].count("lợp ngói") == 1
    assert common["value"] not in result["answer"]
    specific, = [row for row in result["knowledge_evidence"] if row["fact"] == detail["value"]]
    assert specific["source_urls"] == [*detail["sources"], *paraphrase["sources"]]
    assert common["sources"][0] not in specific["source_urls"]


def test_roof_detail_stays_hidden_if_its_revision_fails_confirmation(answer_frozen, monkeypatch):
    import knowledge_sync_engine

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    common = _bridge("qa:available", 3, "Cầu mẫu có kết cấu gỗ.")
    detailed = _bridge("qa:withdrawn", 7, "Cầu mẫu có kết cấu gỗ, mái lợp ngói.")
    question = CASES["bridge-locality-architecture"].question
    original = knowledge_sync_engine.confirm_cognition_selection

    def confirm(entity_id, facet, fact):
        return (detailed["knowledge_id"] not in fact["claim_ids"]
                and original(entity_id, facet, fact))

    monkeypatch.setattr(knowledge_sync_engine, "confirm_cognition_selection", confirm)
    with offline():
        result = answer_frozen(question, [common, detailed])
    assert result["data_status"] == "PARTIAL"
    assert common["value"] in result["answer"] and "lợp ngói" not in result["answer"]
    evidence, = result["knowledge_evidence"]
    assert evidence["source_urls"] == common["sources"]
