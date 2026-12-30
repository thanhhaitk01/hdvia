"""A reviewed dish does not separately identify the region's produce."""
import pytest

from answer_focus import FOOD_REQUIREMENTS
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


def example():
    return claim("qa:food-example", "dst:hue", "Huế", "topic:26", "FOOD",
                 "Món Mẫu Lam là món ăn của Huế trong tình huống mô phỏng.")


@pytest.mark.parametrize("question", [
    "Món ăn và sản vật nào gắn với Huế?",
    "Sản vật và món ăn nào tiêu biểu ở Huế?",
    "Đặc sản, món ăn và sản vật nào gắn trực tiếp với Huế?",
    "Dac san, mon an va san vat nao gan truc tiep voi Hue?",
    "Nêu các món ăn và nông sản của Huế.",
])
def test_dish_keeps_evidence_without_answering_independent_produce_request(answer_frozen, question):
    row = example()
    with offline():
        result = answer_frozen(question, [row])
    assert result["data_status"] == "PARTIAL" and row["value"] in result["answer"]
    assert result["cognition"]["complete"] is False
    assert result["answer_scope_gaps"] == [FOOD_REQUIREMENTS["local_produce"][0]]
    assert result["answer"].count(result["answer_scope_gaps"][0]) == 1
    proof, = result["knowledge_evidence"]
    assert proof["fact"] == row["value"] and proof["claim_key"] == row["topic_id"]
    assert proof["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": 2}]
    gaps = [x for x in result["cognition"]["coverage"] if x["topic_id"] == "local_produce"]
    assert len(gaps) == 1 and gaps[0]["status"] == "MISSING"


@pytest.mark.parametrize("question", [
    "Đặc sản hoặc món ăn tiêu biểu gắn với Huế là gì?",
    "Đặc sản ở Huế là gì? Không cần nói về sản vật.",
    "Món ăn hoặc sản vật tiêu biểu ở Huế là gì?",
])
def test_alternatives_or_waivers_do_not_add_a_second_request(answer_frozen, question):
    with offline():
        result = answer_frozen(question, [example()])
    assert result["data_status"] == "VERIFIED"
    assert not result.get("answer_scope_gaps")


def test_wrong_place_cannot_supply_either_requirement(answer_frozen):
    with offline():
        result = answer_frozen("Đặc sản, món ăn và sản vật nào gắn với Đà Lạt?", [example()])
    assert result["data_status"] == "UNKNOWN"
    assert not result["knowledge_evidence"]
