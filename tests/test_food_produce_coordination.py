"""A coordinated request needs both food and produce evidence, in either order."""
import pytest

from answer_focus import FOOD_REQUIREMENTS, required_food_checks, split_food_request
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


@pytest.mark.parametrize("question", [
    "Hà Nội có món ăn và các sản vật nào đáng biết?",
    "Giới thiệu các món ăn và các loại nông sản nổi bật tại Hà Nội.",
    "Món ăn cùng với sản vật nào nổi tiếng tại Hà Nội?",
    "Hà Nội có những món ăn đặc trưng và nông sản nào?",
    "Nói về nông sản và những món ngon khi tới Hà Nội.",
])
def test_dish_alone_cannot_answer_both_parts(answer_frozen, question):
    row = claim("qa:dish-only", "dst:ha-noi", "Hà Nội", "topic:26", "FOOD",
                "Món Mẫu Lam là món ăn của Hà Nội trong tình huống mô phỏng.")
    with offline():
        reply = answer_frozen(question, [row])
    assert reply["intent"] == "FOOD"
    assert reply["data_status"] == "PARTIAL"
    assert reply["answer_scope_gaps"] == [FOOD_REQUIREMENTS["local_produce"][0]]
    assert row["value"] in reply["answer"]
    proof, = reply["knowledge_evidence"]
    assert proof["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": 2}]


@pytest.mark.parametrize("question", [
    "Nong san dac trung cung voi cac mon ngon cua Ha Noi?",
    "Sản vật tiêu biểu và những loại đặc sản ở Hà Nội?",
    "Mon an đặc trưng và cac loai nong san o Ha Noi?",
])
def test_modifiers_and_optional_accents(question):
    assert required_food_checks(split_food_request(question)[0]) == ("local_produce",)


@pytest.mark.parametrize("question", [
    "Nêu món ăn hoặc các loại nông sản ở Hà Nội.",
    "Sản vật hay những món ngon ở Hà Nội?",
    "Kể vài món ăn ở Hà Nội. Bỏ qua phần sản vật.",
    "Không cần nêu món ăn và các sản vật của Hà Nội.",
    "Khong can neu mon an va cac san vat cua Ha Noi.",
    "Nêu món ăn chế biến từ các loại nông sản của Hà Nội.",
    "Món ăn dùng cùng với nông sản nào ở Hà Nội?",
    "Món ăn và nồng sản của Hà Nội?",
    "Các sản vật và nông sản của Hà Nội?",
    "Nêu món ăn và các món ngon ở Hà Nội.",
])
def test_no_false_produce_request(question):
    assert "local_produce" not in required_food_checks(split_food_request(question)[0])
