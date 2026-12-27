import copy

import pytest

from knowledge_synthesis import collect_facet
from qa.release_reference_cases import CASES, _observe_answer, evaluate
from selfqa_catalog import catalog
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


def annotation(value, work, part, aspect, sources, **scope):
    return {"review_status": "ANNOTATED_EXISTING_REVIEWED_CLAIM", "excerpt": value,
            "work_key": work, "part_key": part, "aspect": aspect,
            "source_urls": sources, **scope}


def architecture(identity, locality, ledger_id, revision, excerpts):
    urls = [f"https://example.invalid/{ledger_id}/{index}" for index, _ in enumerate(excerpts)]
    value = " ".join(entry[0] for entry in excerpts)
    record = claim(ledger_id, identity, locality, "topic:27", "ARCHITECTURE", value)
    record.update(revision=revision, sources=urls,
                  provenance=[{"source": "QA", "locator": f"Sentence {index + 1}", "url": url}
                              for index, url in enumerate(urls)],
                  architecture_annotations=[annotation(*entry[:4], [url], **entry[4])
                                            for entry, url in zip(excerpts, urls, strict=True)])
    return record


@pytest.mark.parametrize("identity, locality, numbers, works", [
    ("dst:ha-noi", "Hà Nội", (121, 135, 136),
     (("Công trình Mẫu A có ba lối vào.", "work-a", "entrance", "LAYOUT", {}),
      ("Công trình Mẫu B bố trí quanh một sân vuông.", "work-b", "courtyard", "LAYOUT", {}))),
    ("dst:hue", "Huế", (83, 97, 98),
     (("Quần thể Mẫu có ba vòng thành.", "sample-complex", "whole", "LAYOUT", {}),
      ("Đài Mẫu trong quần thể có chức năng phòng thủ.", "sample-complex", "tower", "FUNCTION", {}))),
])
def test_architectural_works_and_parts_do_not_conflict_in_stopped_answers(
        answer_frozen, monkeypatch, identity, locality, numbers, works):
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    first = architecture(identity, locality, "qa:work-a", 1, works[:1])
    second = architecture(identity, locality, "qa:work-b", 5, works[1:])
    with offline():
        for number in numbers:
            question = catalog()[number - 1]
            spoken = answer_frozen(question, [first, second])
            reversed_result = answer_frozen(question, [second, first])
            assert spoken["answer"] == reversed_result["answer"]
            evidence = spoken["knowledge_evidence"]
            assert evidence == reversed_result["knowledge_evidence"]
            assert len(evidence) == 2
            assert {entry["fact"] for entry in evidence} == {item[0] for item in works}
            for record in (first, second):
                expected, = [entry for entry in evidence if entry["claim_ids"] == [record["knowledge_id"]]]
                assert expected["entity_id"] == identity
                assert expected["claim_revisions"] == [{"knowledge_id": record["knowledge_id"],
                                                        "revision": record["revision"]}]
                assert expected["source_urls"] == record["sources"]


def test_bridge_proof_separates_content_and_designation_sources_in_stopped_answer(answer_frozen, monkeypatch):
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    identity = "poi:thanh-toan-covered-bridge"
    locality = "Cầu ngói Thanh Toàn"
    roof = ("Cầu ngói Thanh Toàn là cầu gỗ lợp ngói trong hồ sơ thử.", "bridge", "roof", "MATERIAL",
            {"assertion_key": "wood-and-tile"})
    paraphrase = ("Hồ sơ thử mô tả cầu gỗ lợp ngói tại Cầu ngói Thanh Toàn.", "bridge", "roof", "MATERIAL",
                  {"assertion_key": "wood-and-tile"})
    designation = ("Hồ sơ thử ghi xếp hạng vào năm 1901.", "bridge", "whole", "DESIGNATION_DATE",
                   {"event_year": 1901})
    seating = ("Hồ sơ thử ghi chỗ nghỉ ở hai bên cầu.", "bridge", "seats", "DESIGN", {})
    first = architecture(identity, locality, "qa:bridge-a", 3, [roof, designation])
    second = architecture(identity, locality, "qa:bridge-b", 1, [paraphrase, seating])
    case = CASES["bridge-locality-architecture"]
    # A synthetic evidence envelope exercises the existing pin without reading the URL.
    first["sources"][0] = first["provenance"][0]["url"] = case.source
    first["architecture_annotations"][0]["source_urls"] = [case.source]

    with offline():
        result = answer_frozen(case.question, [second, first])
    evidence = result["knowledge_evidence"]
    assert len(evidence) == 3
    assert evaluate("bridge-locality-architecture", _observe_answer(result)) == "PASS"
    shared, = [entry for entry in evidence if len(entry["source_urls"]) == 2]
    assert shared["fact"] == roof[0]
    assert shared["claim_revisions"] == [{"knowledge_id": "qa:bridge-a", "revision": 3},
                                         {"knowledge_id": "qa:bridge-b", "revision": 1}]
    assert shared["source_urls"] == [first["sources"][0], second["sources"][0]]
    ranked, = [entry for entry in evidence if entry["event_year"] == 1901]
    assert ranked["fact"] == designation[0] and ranked["source_urls"] == [first["sources"][1]]
    seated, = [entry for entry in evidence if entry["fact"] == seating[0]]
    assert seated["source_urls"] == [second["sources"][1]]


def test_same_component_and_phase_conflict_withholds_only_that_aspect():
    first = architecture("qa:place", "Phố Mẫu", "qa:archive-a", 2, [
        ("Cổng mẫu được dựng năm 1840.", "gate", "whole", "CONSTRUCTION_DATE",
         {"phase_key": "original", "event_year": 1840}),
        ("Cổng mẫu được tu bổ năm 1903.", "gate", "whole", "RENOVATION_DATE",
         {"phase_key": "restoration", "event_year": 1903}),
    ])
    second = architecture("qa:place", "Phố Mẫu", "qa:archive-b", 8, [
        ("Cổng mẫu được dựng năm 1842.", "gate", "whole", "CONSTRUCTION_DATE",
         {"phase_key": "original", "event_year": 1842}),
    ])
    facts, conflicts = collect_facet([first, second], lambda row: row["value"], "topic:27")
    assert len(conflicts) == 1
    assert [entry["value"] for entry in facts] == ["Cổng mẫu được tu bổ năm 1903."]
    assert facts[0]["event_year"] == 1903
    assert facts[0]["claim_revisions"] == [{"knowledge_id": "qa:archive-a", "revision": 2}]


@pytest.mark.parametrize("left, right", [
    ("Gian mẫu rộng 320 mét vuông.", "Gian mẫu rộng 220 mét vuông."),
    ("Gian mẫu có ba lối vào.", "Gian mẫu có hai lối vào."),
    ("Gian mẫu dùng ngói.", "Gian mẫu không dùng ngói."),
])
def test_explicit_architecture_equivalence_cannot_override_quantity_or_negation(left, right):
    records = [architecture("qa:place", "Phố Mẫu", f"qa:claim-{i}", 1, [
        (sentence, "work", "room", "DESIGN", {"assertion_key": "shared"}),
    ]) for i, sentence in enumerate((left, right))]
    assert collect_facet(records, lambda row: row["value"], "topic:27") == ([], ["work:room:design"])


def test_unbound_or_incomplete_architectural_edits_cannot_verify_other_spans(answer_frozen, monkeypatch):
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    first = architecture("dst:ha-noi", "Hà Nội", "qa:source-a", 3, [
        ("Hồ sơ mẫu nêu phần mái bằng ngói.", "bridge", "roof", "MATERIAL", {}),
        ("Không có căn cứ rằng cầu được xếp hạng năm 1901.", "bridge", "whole", "DESIGNATION_DATE", {}),
    ])
    second = architecture("dst:ha-noi", "Hà Nội", "qa:source-b", 1, [
        ("Tư liệu thử nêu có chỗ ngồi.", "bridge", "seat", "LAYOUT", {}),
    ])
    first["architecture_annotations"].pop()
    collect = lambda rows: collect_facet(rows, lambda row: row["value"], "topic:27")
    facts, conflicts = collect([first, second])
    assert len(facts) == 2 and len(conflicts) == 1
    assert not any("xếp hạng" in fact["value"] for fact in facts)
    with offline():
        result = answer_frozen(catalog()[120], [first, second])
    assert result["data_status"] == "PARTIAL"
    coverage, = result["cognition"]["coverage"]
    assert coverage["reviewed_scope_incomplete"] and coverage["conflict_count"] == 0

    forged = copy.deepcopy(first)
    forged["architecture_annotations"].append(
        annotation("cầu được xếp hạng năm 1901.", "bridge", "whole", "DESIGNATION_DATE", first["sources"]))
    assert collect([forged, second]) == ([], ["__unreconciled__"])
    wrong_source = copy.deepcopy(second)
    wrong_source["architecture_annotations"][0]["source_urls"] = first["sources"]
    assert collect([first, wrong_source]) == ([], ["__unreconciled__"])
    unannotated = {key: value for key, value in second.items() if key != "architecture_annotations"}
    assert collect([first, unannotated]) == ([], ["__unreconciled__"])
