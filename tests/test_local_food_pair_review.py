import pytest
from test_reviewed_answer_scopes import answer_frozen, claim
from selfqa_feedback_loop import offline
from cognitive_evidence_bridge import typed_review

QUESTION = "Đặc sản, món ăn và sản vật nào gắn trực tiếp với Đà Nẵng?"
OTHER = "Đặc sản hoặc món ăn tiêu biểu gắn với Đà Nẵng là gì?"


def pair():
    records = []
    for role, item, text in (
        ("LOCAL_DISH", "Cuốn QA", "Cuốn QA là món ăn đặc sản tại Đà Nẵng."),
        ("LOCAL_PRODUCE", "Tương QB", "Tương QB là sản vật được sản xuất ở Đà Nẵng."),
    ):
        key = role.lower()
        row = claim("qa:" + key, "dst:da-nang", "Đà Nẵng", "topic:26", "FOOD",
                    text, "https://example.invalid/" + key)
        row.update(question=QUESTION, claim_slot=key, food_annotation={
            "role": role, "item": item, "excerpt": text,
            "review_status": "ANNOTATED_EXISTING_REVIEWED_CLAIM",
            "entity_id": row["entity_id"], "knowledge_id": row["knowledge_id"],
            "revision": row["revision"], "question": QUESTION,
        })
        records.append(row)
    return records


def run(answer_frozen, rows, question=QUESTION):
    with offline():
        return answer_frozen(question, rows)


def test_two_explicit_food_roles(answer_frozen):
    rows = pair()
    for ordered in (rows, rows[::-1]):
        result = run(answer_frozen, ordered)
        assert result["data_status"] == "VERIFIED"
        assert all(row["value"] in result["answer"] for row in rows)
        assert len(result["knowledge_evidence"]) == 2
        assert not result.get("answer_scope_gaps")
        assert result["cognition"]["complete"]
        assert set(result["cognition"]["food_roles"]) == {"LOCAL_DISH", "LOCAL_PRODUCE"}
        assert typed_review(result)["status"] == "TRACEABLE_SCOPE"


@pytest.mark.parametrize("change", [
    {"role": "LOCAL_DISH"}, {"role": "UNKNOWN"}, {"role": []}, {"item": "Không có"},
    {"item": ""}, {"review_status": "DRAFT"}, {"revision": 1}, {"revision": True},
    {"entity_id": "dst:hue"}, {"question": OTHER}, {"knowledge_id": "qa:else"},
    {"excerpt": "Tương QB"}, {"excerpt": None},
])
def test_wrong_food_annotation(answer_frozen, change):
    rows = pair()
    rows[1]["food_annotation"].update(change)
    r = run(answer_frozen, rows)
    assert r["data_status"] != "VERIFIED"
    assert rows[1]["value"] not in r["answer"]


@pytest.mark.parametrize("change", [
    {"status": "REVOKED"}, {"sources": [], "provenance": []}, {"entity_id": "dst:hue"},
    {"revision": 3}, {"publication_authorized": False}, {"publication_status": None},
    {"related_entity_id": "dst:hue"}, {"question": OTHER}, {"food_annotation": None},
    {"claim_slot": "local_dish"}, {"domain": "CULTURE"}, {"valid_to": "2023-12-30"},
])
def test_invalid_food_row(answer_frozen, change):
    rows = pair()
    rows[1].update(change)
    assert run(answer_frozen, rows)["data_status"] != "VERIFIED"


def test_food_pair_limitations(answer_frozen):
    rows = pair()
    for subset in (rows[:1], rows[1:], [], [dict(r, food_annotation={}) for r in rows]):
        assert run(answer_frozen, subset)["data_status"] != "VERIFIED"
    assert "Tương QB" not in run(answer_frozen, rows, OTHER)["answer"]
    for r in rows:
        del r["food_annotation"]
    assert run(answer_frozen, rows)["data_status"] == "PARTIAL"
    assert run(answer_frozen, rows, QUESTION[:-1] + " và giá hiện nay?")["data_status"] != "VERIFIED"


@pytest.mark.parametrize("text", [
    "Tương QB không phải là sản vật của Đà Nẵng.",
    "Tương QB là sản vật của Huế.",
    "Tương QB được bán ở Đà Nẵng.",
    "Tương QB là sản vật của Đà Nẵng?",
    "Tương QB là sản vật của Đà Nẵng nhưng nguồn đã đính chính.",
])
def test_reject_other_food_scope(answer_frozen, text):
    rows = pair()
    rows[1]["value"] = rows[1]["food_annotation"]["excerpt"] = text
    r = run(answer_frozen, rows)
    assert r["data_status"] != "VERIFIED"
    assert text not in r["answer"]


def test_same_item_cannot_supply_both_roles(answer_frozen):
    rows = pair()
    rows[1]["food_annotation"]["item"] = "Cuốn QA"
    rows[1]["value"] = rows[1]["food_annotation"]["excerpt"] = "Cuốn QA là sản vật của Đà Nẵng."
    assert run(answer_frozen, rows)["data_status"] != "VERIFIED"


def test_question_restricted_pair_does_not_certify_extras(answer_frozen):
    rows = pair()
    for suffix in (" và giá bán hiện nay?", " và cách thưởng thức?", " và nguồn gốc món ăn?",
                   " và ở Huế?", " năm 2021?", " có an toàn với người dị ứng lạc không?"):
        r = run(answer_frozen, rows, QUESTION[:-1] + suffix)
        assert r["data_status"] != "VERIFIED"
        assert all(row["value"] not in r["answer"] for row in rows)


def test_local_food_matrix(answer_frozen):
    from selfqa_catalog import catalog
    from knowledge_recognition import recognize
    for q in (q for q in catalog() if "món ăn và sản vật nào" in q):
        with offline():
            entity, = recognize(q)["entities"]
        records = pair()
        for row in records:
            row.update(question=q, entity_id=entity["entity_id"], entity=entity["name"],
                       value=row["value"].replace("Đà Nẵng", entity["name"]))
            row["food_annotation"].update(question=q, entity_id=entity["entity_id"], excerpt=row["value"])
        r = run(answer_frozen, records, q)
        assert r["data_status"] == "VERIFIED", q
        assert typed_review(r)["status"] == "TRACEABLE_SCOPE"
        for sub in (records[:1], records[1:], []):
            assert run(answer_frozen, sub, q)["data_status"] != "VERIFIED"
        records[1]["status"] = "REVOKED"
        assert run(answer_frozen, records, q)["data_status"] != "VERIFIED"


@pytest.mark.parametrize("prefix", ["Tương QB không phải", "Tương QB có thể",
                                    "Tương QB chưa chắc", "Hỏi. Tương QB", "Có lẽ Tương QB"])
def test_annotation_must_not_absorb_qualifiers(answer_frozen, prefix):
    rows = pair()
    note = rows[1]["food_annotation"]
    note["item"] = prefix
    note["excerpt"] = rows[1]["value"] = prefix + " là sản vật của Đà Nẵng."
    r = run(answer_frozen, rows)
    assert r["data_status"] != "VERIFIED"
    assert note["excerpt"] not in r["answer"]


def test_served_locally_not_proof_of_specialty(answer_frozen):
    rows = pair()
    rows[0]["food_annotation"]["excerpt"] = rows[0]["value"] = "Cuốn QA là món ăn ở Đà Nẵng."
    assert run(answer_frozen, rows)["data_status"] != "VERIFIED"


@pytest.mark.parametrize("extra", [" và mua ở đâu?", " và do ai làm?", " và giá bao nhiêu?",
                                   " và ăn tại quán nào?", " và do ai sản xuất?"])
def test_question_annotations_cannot_expand_scope(answer_frozen, extra):
    rows = pair()
    extended = QUESTION[:-1] + extra
    for row in rows:
        row["question"] = row["food_annotation"]["question"] = extended
    assert run(answer_frozen, rows, extended)["data_status"] != "VERIFIED"


@pytest.mark.parametrize("q", ["Món ăn và sản vật nào của Đà Nẵng?",
                               "Ở Đà Nẵng có món ăn và sản vật gì?",
                               "Sản vật và món ăn nào gắn với Đà Nẵng?"])
def test_direct_local_food_variants(answer_frozen, q):
    rows = pair()
    for row in rows:
        row["question"] = row["food_annotation"]["question"] = q
    assert run(answer_frozen, rows, q)["data_status"] == "VERIFIED"


def test_multiple_supported_items_and_corroboration(answer_frozen):
    from copy import deepcopy
    rows = pair()
    extra = deepcopy(rows[0])
    extra["knowledge_id"] = extra["food_annotation"]["knowledge_id"] = "qa:third"
    extra["claim_slot"] = "another_dish"
    extra["food_annotation"]["item"] = "Món QC"
    extra["value"] = extra["food_annotation"]["excerpt"] = "Món QC là món ăn đặc sản ở Đà Nẵng."
    again = deepcopy(rows[1])
    again["knowledge_id"] = again["food_annotation"]["knowledge_id"] = "qa:corroboration"
    r = run(answer_frozen, [*rows, extra, again])
    assert r["data_status"] == "VERIFIED"
    assert len(r["knowledge_evidence"]) == 3
    assert typed_review(r)["status"] == "TRACEABLE_SCOPE"
    extra["claim_slot"] = rows[0]["claim_slot"]
    assert run(answer_frozen, [*rows, extra, again])["data_status"] != "VERIFIED"
