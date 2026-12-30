"""Regression coverage for independent food, safety and live-service requests."""
import pytest

from answer_focus import FOOD_REQUIREMENTS
from chat_context import contextualize
from conversation_engine import ConversationIntelligenceEngine
from knowledge_cognition import plan_query
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim

SERVING = "topic:26/serving"
SERVING_FACT = "Trong hồ sơ mô phỏng, món được dọn trong bát riêng."


def serving(city="Huế", eid="dst:hue"):
    return claim("sample:serving:" + eid, eid, city, SERVING, "FOOD",
                 SERVING_FACT, "https://serving.invalid/receipt")


@pytest.mark.parametrize(("question", "pending"), [
    ("Dùng các món ở Huế thế nào cho đúng vị? Có thể cam đoan món không có lạc chứ?",
     {"food_ingredients"}),
    ("Nguyên liệu gồm những gì, và cách thưởng thức món đặc trưng ở Huế ra sao?",
     {"food_ingredients"}),
    ("Khách mẫn cảm với lạc liệu ăn được? Cách thưởng thức đặc sản Huế ra sao?",
     {"food_allergy"}),
    ("Cách ăn món đặc trưng ở Huế thế nào? Giá món hôm nay bao nhiêu tiền?",
     {"price"}),
    ("Món đó giá bao nhiêu tiền? Cách thưởng thức đặc sản Huế ra sao?",
     {"price"}),
    ("Quán nào còn mở? Cách thưởng thức món đặc trưng tại Huế thế nào?",
     {"opening_hours"}),
    ("Giá hiện tại bao nhiêu? Cách thưởng thức món đặc trưng ở Huế thế nào? Có chứa đậu không?",
     {"price","food_ingredients"}),
    ("Cách thưởng thức món đặc trưng ở Huế thế nào? Có dùng lạc không, tôi bị dị ứng.",
     {"food_ingredients","food_allergy"}),
])
@pytest.mark.parametrize("has_serving", [False, True])
def test_independent_requirements_keep_serving_and_report_unmet_scope(answer_frozen, question, pending, has_serving):
    with offline():
        actual = answer_frozen(question, [serving()] if has_serving else [])
    assert actual["intent"] == "FOOD"
    assert actual["data_status"] == ("PARTIAL" if has_serving else "UNKNOWN")
    cognition = actual["cognition"]
    assert cognition["complete"] is False
    assert cognition["total"] == 1 + len(pending)
    assert cognition["fulfilled"] == int(has_serving)
    assert set(cognition["required_scopes"]) == pending
    slots = {item["topic_id"]: (item["entity_id"], item["status"]) for item in cognition["coverage"]}
    assert slots == {SERVING: ("dst:hue", "AVAILABLE" if has_serving else "MISSING"),
                     **{key: ("dst:hue", "MISSING") for key in pending}}
    assert {FOOD_REQUIREMENTS[key][0] for key in pending} <= set(actual["answer_scope_gaps"])
    assert (SERVING_FACT in actual["answer"]) == has_serving
    if has_serving:
        proof, = actual["knowledge_evidence"]
        assert proof["claim_key"] == SERVING and proof["entity_id"] == "dst:hue"
        assert proof["source_urls"] == ["https://serving.invalid/receipt"]
        assert proof["claim_revisions"] == [{"knowledge_id":"sample:serving:dst:hue","revision":2}]
    else:
        assert actual["knowledge_evidence"] == []


@pytest.mark.parametrize("question", [
    "Đừng tư vấn dị ứng. Cách thưởng thức món đặc trưng tại Huế như thế nào?",
    "Cách thưởng thức món đặc trưng tại Huế thế nào? Không cần tư vấn về dị ứng hay giá.",
    "Cách ăn món ở Huế ra sao? Không bị dị ứng. Tôi chỉ hỏi cách ăn.",
])
def test_waived_scope_does_not_create_missing_requirement(answer_frozen, question):
    usual = "Cách thưởng thức món đặc trưng ở Huế thế nào?"
    with offline():
        result = answer_frozen(question, [serving()])
        control = answer_frozen(usual, [serving()])
    assert result["data_status"] == "VERIFIED"
    assert result["cognition"]["complete"] is True
    assert result["cognition"]["total"] == result["cognition"]["fulfilled"] == 1
    assert result["knowledge_evidence"] == control["knowledge_evidence"]
    assert result["answer"] == control["answer"]
    assert not result.get("answer_scope_gaps")


def test_waiver_does_not_remove_following_active_request(answer_frozen):
    question = "Không cần tư vấn dị ứng; giá món hiện tại bao nhiêu? Cách ăn món đặc trưng ở Huế thế nào?"
    with offline():
        result = answer_frozen(question, [serving()])
    assert result["data_status"] == "PARTIAL"
    assert result["cognition"]["required_scopes"] == ["price"]
    assert {e["claim_key"] for e in result["knowledge_evidence"]} == {SERVING}


def test_food_serving_keeps_context_when_guest_switches_location(answer_frozen):
    raw = "Chuyển sang Hà Nội. Cách thưởng thức các món đặc trưng ở Hà Nội thế nào? Món có chứa lạc không?"
    q, scoped, clarification = contextualize(raw, {"subjects":["Huế"],"intent":"FOOD"},
                                            explicit_subject=True, explicit_places=("Hà Nội",))
    assert not scoped and not clarification
    with offline():
        result = answer_frozen(q, [serving(), serving("Hà Nội","dst:ha-noi")])
    assert result["cognition"]["required_scopes"] == ["food_ingredients"]
    assert {e["entity_id"] for e in result["knowledge_evidence"]} == {"dst:ha-noi"}


def test_meal_price_does_not_relabel_arts():
    question = "Cách thưởng thức nhã nhạc tại Huế thế nào? Giá vé bao nhiêu?"
    engine = ConversationIntelligenceEngine()
    with offline():
        detected = engine.detect_intents(question)
        plan = plan_query(question, recognize(question), "PRICE")
    assert engine._primary_intent(question, detected) != "FOOD"
    assert plan is None


def test_plain_place_name_is_not_an_accented_eating_phrase():
    engine = ConversationIntelligenceEngine()
    for question in ("Nghi lễ gắn với Hội An như thế nào?", "Tín ngưỡng ở Hội An như thế nào?"):
        assert engine._primary_intent(question, engine.detect_intents(question)) != "FOOD"
