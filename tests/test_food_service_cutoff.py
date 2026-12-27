"""Closing a service, waiving a topic and asking about a step have separate scopes."""
import pytest

from answer_focus import FOOD_REQUIREMENTS
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


SERVING = "Món thử được bày trong đĩa nhỏ, kèm một chén nước chấm."
BASE = "Xin chỉ cách ăn món ở Hội An."
STEP = "cách trộn khi thưởng thức"
HOURS = FOOD_REQUIREMENTS["opening_hours"][0]


def serving(fact):
    return claim("qa:serving-cutoff", "dst:hoi-an", "Hội An", "topic:26/serving",
                 "FOOD", fact, "https://fixtures.invalid/serving-cutoff")


@pytest.mark.parametrize(("question", "gaps", "detail"), [
    ("Nhà hàng đón khách cuối vào lúc nào? " + BASE, [HOURS], "giờ đón khách cuối"),
    (BASE + " Sau giờ nào thì quán không còn nhận thêm khách?", [HOURS], "không còn nhận thêm khách"),
    (BASE + " Khi nào tiệm ngưng phục vụ?", [HOURS], "giờ ngưng phục vụ"),
    (BASE + " Quán thôi đón thêm khách lúc nào?", [HOURS], "giờ thôi đón thêm khách"),
    (BASE + " Trộn đều trước khi dùng có cần thiết không ạ?", [STEP], STEP),
    (BASE + " Trộn trước khi ăn có bắt buộc không và khi nào tiệm dừng bán?", [HOURS, STEP], STEP),
    ("Khỏi cho mình giờ mở cửa với giá hôm nay. " + BASE, [], ""),
    (BASE + " Trừ phần giá hiện tại và giờ đóng cửa.", [], ""),
    (BASE + " Khỏi cho tôi giá hoặc giờ mở cửa nhưng có phải trộn trước khi ăn không?", [STEP], STEP),
    (BASE + " Trừ giờ nhận khách cuối, cho tôi biết giá hôm nay.", [FOOD_REQUIREMENTS["price"][0]], ""),
])
def test_serving_claim_does_not_prove_cutoff_or_required_step(answer_frozen, question, gaps, detail):
    row = serving(SERVING)
    with offline():
        result = answer_frozen(question, [row])
        withdrawn = answer_frozen(question, [row | {"status": "REVOKED"}])
    assert result["intent"] == "FOOD"
    assert result["data_status"] == ("PARTIAL" if gaps else "VERIFIED")
    assert result.get("answer_scope_gaps", []) == gaps
    assert detail in result["answer"] and SERVING in result["answer"]
    proof, = result["knowledge_evidence"]
    assert proof["entity_id"] == row["entity_id"] and proof["claim_key"] == row["topic_id"]
    assert proof["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": 2}]
    assert proof["source_urls"] == row["sources"] and proof["fact"] == SERVING
    assert withdrawn["data_status"] == "UNKNOWN" and not withdrawn["knowledge_evidence"]
    assert SERVING not in withdrawn["answer"]


@pytest.mark.parametrize("question", [
    "Việc trộn trước khi ăn có bắt buộc không?",
    "Trước khi ăn, có phải trộn đều không?",
])
@pytest.mark.parametrize(("fact", "status"), [
    ("Trước khi ăn, cần trộn đều món thử.", "VERIFIED"),
    ("Không cần trộn món thử trước khi ăn.", "VERIFIED"),
    ("Cần trộn đều khi nấu món thử.", "PARTIAL"),
    ("Trước khi ăn, cần khuấy món thử.", "PARTIAL"),
])
def test_reordered_requirement_uses_only_the_requested_step(answer_frozen, question, fact, status):
    with offline():
        result = answer_frozen(BASE + " " + question, [serving(fact)])
    assert result["data_status"] == status
    assert result.get("answer_scope_gaps", []) == ([STEP] if status == "PARTIAL" else [])
    assert result["knowledge_evidence"][0]["fact"] == fact
