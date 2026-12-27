"""An independent culinary clause must keep its own evidence requirements."""
import pytest

from answer_focus import FOOD_REQUIREMENTS, required_food_checks, split_food_request
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


@pytest.mark.parametrize(("tail", "needs"), [
    ("Món có cần khuấy trước khi dùng không?", ()),
    ("Món này có nên dùng thìa nhỏ không?", ()),
    ("Mỗi chén mất bao nhiêu phút để trộn?", ()),
    ("Một đĩa mất bao nhiêu thời gian để trộn?", ()),
    ("Hành phi có được rắc lên khi bày đĩa không?", ("food_ingredients",)),
    ("Có ai cho hạt dẻ vào trước khi bày không?", ("food_ingredients",)),
    ("Một bát bao tiền ạ?", ("price",)),
    ("Cho mình hỏi mức giá hiện giờ.", ("price",)),
    ("Xin mức giá bán từng người.", ("price",)),
    ("Một suất phải trả mấy nghìn vậy?", ("price",)),
    ("Nhà hàng ngừng nhận khách lúc mấy giờ?", ("opening_hours",)),
    ("Tiệm nghỉ lúc mấy giờ?", ("opening_hours",)),
    ("Chiều mấy giờ quán hết phục vụ?", ("opening_hours",)),
    ("Không cần giá và xin hỏi phần ăn có vừng không?", ("food_ingredients",)),
    ("Bỏ qua giờ bán và xin cho biết giá hiện tại.", ("price",)),
    ("Bỏ qua giá và làm ơn cho biết giờ đóng cửa.", ("opening_hours",)),
    ("Đừng báo giá và giờ mở cửa.", ()),
    ("Hạt dẻ có được rải lên khi dọn không và giá hiện tại?", ("food_ingredients", "price")),
    ("Có dùng thìa không? Giá một bát bao nhiêu?", ("price",)),
])
def test_culinary_clause_with_exact_proof_and_empty_ledger(answer_frozen, tail, needs):
    question = "Cách thưởng thức món đặc trưng ở Hội An thế nào? " + tail
    requested, _ = split_food_request(question)
    assert required_food_checks(requested) == needs
    fact = ("Món mẫu dùng thìa nhỏ, bày trên đĩa và khuấy trước khi dùng trong 30 giây. "
            "Trộn từng phần trong 45 giây trước khi ăn.")
    proof = claim("qa:culinary", "dst:hoi-an", "Hội An", "topic:26/serving", "FOOD", fact)
    with offline():
        present = answer_frozen(question, [proof])
        empty = answer_frozen(question, [])
    for result in (present, empty):
        assert result["intent"] == "FOOD"
        assert tuple(result["cognition"].get("required_scopes", ())) == needs
        labels = {FOOD_REQUIREMENTS[key][0] for key in needs}
        assert set(result.get("answer_scope_gaps", ())) == labels
        assert all(label in result["answer"] for label in labels)
    assert present["data_status"] == ("PARTIAL" if needs else "VERIFIED")
    evidence, = present["knowledge_evidence"]
    assert evidence["entity_id"] == proof["entity_id"]
    assert evidence["claim_key"] == proof["topic_id"]
    assert evidence["claim_revisions"] == [{"knowledge_id": proof["knowledge_id"], "revision": 2}]
    assert evidence["source_urls"] == proof["sources"] and fact in present["answer"]
    assert empty["data_status"] == "UNKNOWN" and not empty["knowledge_evidence"]
