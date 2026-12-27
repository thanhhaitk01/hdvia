from itertools import product

import pytest

from knowledge_synthesis import collect_facet
from selfqa_feedback_loop import offline
from test_r2_architecture import architecture
from test_reviewed_answer_scopes import answer_frozen


QUESTION = "Kiến trúc cầu ngói Thanh Toàn ở Huế đặc sắc thế nào?"
TILED_ROOF = "Cầu mẫu có kết cấu gỗ, mái lợp ngói."
PAIRS = [
    ("C1", "detail", "Cầu mẫu có kết cấu gỗ.", TILED_ROOF),
    ("C2", "conflict", TILED_ROOF, "Cầu mẫu có kết cấu gỗ, mái lợp tôn."),
    ("C3", "same", TILED_ROOF, "Cầu mẫu có kết cấu gỗ và mái lợp ngói."),
    ("M03", "detail", TILED_ROOF, "Cầu mẫu có kết cấu gỗ, lợp bằng ngói đất nung."),
    ("M05", "conflict", TILED_ROOF, "Cầu mẫu có kết cấu gỗ, mái phủ tôn."),
    ("M06", "conflict", TILED_ROOF, "Cầu mẫu có kết cấu gỗ, mái được che bằng tôn."),
    ("M07", "detail", TILED_ROOF, "Cầu mẫu có kết cấu gỗ và mái lợp ngói âm dương."),
    ("M08", "detail", TILED_ROOF, "Cầu mẫu có kết cấu gỗ, mái lợp ngói đất nung."),
]


def records_for(left, right, swap_ids):
    ids = ("synthetic:z", "synthetic:a") if swap_ids else ("synthetic:a", "synthetic:z")
    records = []
    for text, identity, revision, source in zip((left, right), ids, (5, 2), ("a", "b"), strict=True):
        row = architecture("poi:thanh-toan-covered-bridge", "Cầu ngói Thanh Toàn", identity, revision, [
            (text, "sample-bridge", "frame", "MATERIAL", {"assertion_key": "frame-material"}),
        ])
        # A source and its revision move with the quote when claim IDs swap.
        url = f"https://example.invalid/architecture/{source}"
        row["sources"] = row["architecture_annotations"][0]["source_urls"] = [url]
        row["provenance"][0]["url"] = url
        records.append(row)
    return records


def assert_evidence(evidence, value_key, records, kind):
    if kind == "same":
        fact, = evidence
        assert fact[value_key] in {record["value"] for record in records}
        groups = [(fact, sorted(records, key=lambda row: row["knowledge_id"]))]
    else:
        by_text = {fact[value_key]: fact for fact in evidence}
        assert len(by_text) == len(evidence) == 2
        assert by_text.keys() == {record["value"] for record in records}
        groups = [(by_text[record["value"]], [record]) for record in records]
    for fact, supporting_records in groups:
        assert fact["source_urls"] == [row["sources"][0] for row in supporting_records]
        assert fact["claim_ids"] == [row["knowledge_id"] for row in supporting_records]
        assert fact["claim_revisions"] == [
            {"knowledge_id": row["knowledge_id"], "revision": row["revision"]}
            for row in supporting_records
        ]


@pytest.fixture(autouse=True)
def stopped(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    with offline():
        yield


@pytest.mark.parametrize("kind,left,right,swap_ids,reverse_input", [
    pytest.param(kind, left, right, swap, reverse,
                 id=f"{case}-{'swap' if swap else 'original'}-{'BA' if reverse else 'AB'}")
    for case, kind, left, right in PAIRS
    for swap, reverse in product((False, True), repeat=2)
])
def test_architecture_collector_permutations(kind, left, right, swap_ids, reverse_input):
    records = records_for(left, right, swap_ids)
    facts, conflicts = collect_facet(records[::-1] if reverse_input else records, lambda row: row["value"], "topic:27")
    if kind == "conflict":
        assert not facts and conflicts == ["sample-bridge:frame:material"]
    else:
        assert not conflicts
        assert_evidence(facts, "value", records, kind)
        if kind == "detail":
            by_text = {fact["value"]: fact for fact in facts}
            assert by_text[left]["display_covered_by"] == [right]
            assert not by_text[right].get("display_covered_by")


@pytest.mark.parametrize("kind,left,right,swap_ids", [
    pytest.param(kind, left, right, swap, id=f"{case}-{'swap' if swap else 'original'}")
    for case, kind, left, right in PAIRS
    for swap in (False, True)
])
def test_architecture_conversation_permutations(answer_frozen, kind, left, right, swap_ids):
    records = records_for(left, right, swap_ids)
    result = answer_frozen(QUESTION, records)
    revised_order = answer_frozen(QUESTION, records[::-1])
    for field in ("answer", "data_status", "knowledge_evidence"):
        assert result[field] == revised_order[field]
    if kind == "conflict":
        assert result["data_status"] in {"UNKNOWN", "CONFLICT"}
        assert "chưa có đủ" in result["answer"]
        assert not result["knowledge_evidence"]
        assert left not in result["answer"] and right not in result["answer"]
    else:
        assert result["data_status"] == "VERIFIED"
        assert_evidence(result["knowledge_evidence"], "fact", records, kind)
        shown = result["knowledge_evidence"][0]["fact"] if kind == "same" else right
        assert shown in result["answer"]
        if kind == "detail":
            assert left not in result["answer"]


@pytest.mark.parametrize("separate_scope", ["work_key", "part_key", "phase_key"])
def test_roof_coverings_in_different_scopes_survive(answer_frozen, separate_scope):
    covered = "Cầu mẫu có kết cấu gỗ, mái được che bằng tôn."
    records = records_for(TILED_ROOF, covered, False)
    records[1]["architecture_annotations"][0][separate_scope] = "other"
    if separate_scope == "phase_key":
        records[0]["architecture_annotations"][0].update(phase_key="original", event_year=1901)
        records[1]["architecture_annotations"][0]["event_year"] = 1913

    facts, conflicts = collect_facet(records, lambda row: row["value"], "topic:27")
    assert not conflicts
    assert_evidence(facts, "value", records, "separate")
    assert len({fact["slot"] for fact in facts}) == 2
    assert all(not fact.get("display_covered_by") for fact in facts)

    result = answer_frozen(QUESTION, records)
    assert result["data_status"] == "VERIFIED"
    assert TILED_ROOF in result["answer"] and covered in result["answer"]
    assert_evidence(result["knowledge_evidence"], "fact", records, "separate")


@pytest.mark.parametrize("left,right", [
    ("Cầu mẫu có dầm gỗ lim, mái lợp ngói.", "Cầu mẫu có kết cấu gỗ, lợp ngói đất nung."),
    ("Cầu mẫu có mái lợp ngói đất nung.", "Cầu mẫu có mái lợp ngói âm dương."),
])
def test_roof_details_do_not_hide_independent_information(answer_frozen, left, right):
    records = records_for(left, right, False)
    result = answer_frozen(QUESTION, records)
    assert result["data_status"] == "VERIFIED"
    assert left in result["answer"] and right in result["answer"]
    assert_evidence(result["knowledge_evidence"], "fact", records, "separate")
