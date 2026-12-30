"""Keep elided ingredient, portion-price and hours questions in their own scope."""
import pytest

from answer_focus import FOOD_REQUIREMENTS, required_food_checks, split_food_request
from chat_context import contextualize
from conversation_engine import ConversationIntelligenceEngine
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim

SERVING = "topic:26/serving"
FACT = "Món mẫu được dùng trong bát riêng."


def serving(entity="dst:hoi-an", locality="Hội An"):
    return claim("qa:serving-scope:" + entity, entity, locality, SERVING, "FOOD", FACT,
                 "https://evidence.invalid/serving")


@pytest.mark.parametrize(("tail", "required"), [
    ("Món này có đậu nành không?", ("food_ingredients",)),
    ("Trong suất ăn có trứng hay không?", ("food_ingredients",)),
    ("Người nấu rắc hành phi lên trên không?", ("food_ingredients",)),
    ("Có bỏ hạt điều vào không?", ("food_ingredients",)),
    ("Một tô hết bao nhiêu nhỉ?", ("price",)),
    ("Mỗi đĩa là bao nhiêu?", ("price",)),
    ("Quán phục vụ tới giờ nào?", ("opening_hours",)),
    ("Mấy giờ ngừng phục vụ?", ("opening_hours",)),
    ("Khỏi báo giá và cho tôi biết quán bán đến mấy giờ?", ("opening_hours",)),
    ("Khỏi nêu giá hôm nay nhưng phần ăn có tôm không?", ("food_ingredients",)),
    ("Đừng đề cập nguyên liệu và giá của món.", ()),
    ("Đừng báo giá hiện tại; món có hạt điều không? Một phần hết bao nhiêu?", ("food_ingredients", "price")),
    ("Món này có sữa không và mỗi suất bán bao nhiêu?", ("food_ingredients", "price")),
])
@pytest.mark.parametrize("has_claim", [True, False])
def test_scope_and_fulfillment_match_the_active_clauses(answer_frozen, tail, required, has_claim):
    question = "Cách thưởng thức món đặc trưng ở Hội An thế nào? " + tail
    requested, _ = split_food_request(question)
    assert required_food_checks(requested) == required
    with offline():
        result = answer_frozen(question, [serving()] if has_claim else [])
    assert result["intent"] == "FOOD"
    expected_status = ("PARTIAL" if required else "VERIFIED") if has_claim else "UNKNOWN"
    assert result["data_status"] == expected_status
    scope = result["cognition"]
    assert tuple(scope.get("required_scopes", ())) == required
    assert scope["fulfilled"] == int(has_claim)
    assert scope["total"] == 1 + len(required)
    assert scope["complete"] == (has_claim and not required)
    by_topic = {row["topic_id"]: row for row in scope["coverage"]}
    assert set(by_topic) == {SERVING, *required}
    assert all(by_topic[key]["status"] == "MISSING" for key in required)
    assert set(result.get("answer_scope_gaps", ())) == {FOOD_REQUIREMENTS[key][0] for key in required}
    if has_claim:
        proof, = result["knowledge_evidence"]
        assert proof["fact"] == FACT and proof["entity_id"] == "dst:hoi-an" and proof["claim_key"] == SERVING
        assert proof["source_urls"] == ["https://evidence.invalid/serving"]
        assert proof["claim_revisions"] == [{"knowledge_id":"qa:serving-scope:dst:hoi-an","revision":2}]
    else:
        assert not result["knowledge_evidence"]


def test_waiver_before_a_separate_place_followup_does_not_rebind_to_old_place(answer_frozen):
    q, _, clarification = contextualize("Đừng đề cập giá hôm nay. Còn món đặc trưng ở Huế ăn thế nào? Có tôm không?",
                                         {"subjects":["Hội An"],"intent":"FOOD"},
                                         explicit_subject=True, explicit_places=("Huế",))
    with offline():
        result = answer_frozen(q,[serving(),serving("dst:hue","Huế")])
    assert not clarification
    assert result["data_status"] == "PARTIAL"
    assert {e["entity_id"] for e in result["knowledge_evidence"]} == {"dst:hue"}
    assert result["cognition"]["required_scopes"] == ["food_ingredients"]


@pytest.mark.parametrize("q", ["Tín ngưỡng ở Hội An như thế nào?", "Giá vé tham quan Hội An là bao nhiêu?",
                              "Hội An có bao nhiêu đồng bào?", "Món này có vị cay không?",
                              "Mỗi suất bao nhiêu người ăn?", "Một phần bao nhiêu gam?", "Một suất bao nhiêu miếng?",
                              "Món này có giao đến khách sạn không?"])
def test_non_ingredient_and_non_food_price_phrases_do_not_add_food_checks(q):
    text, _ = split_food_request(q)
    assert required_food_checks(text) == ()
    if "món" not in q.casefold():
        engine = ConversationIntelligenceEngine()
        assert engine._primary_intent(q, engine.detect_intents(q)) != "FOOD"
