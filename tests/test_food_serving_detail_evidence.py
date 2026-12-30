"""Keep literal serving evidence distinct from preparation and shop hours."""
import pytest

from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


def serving(fact, *, entity="dst:hue", name="Huế", claim_id="qa:serving-detail"):
    row = claim(claim_id, entity, name, "topic:26/serving", "FOOD", fact,
                "https://fixtures.invalid/individual-serving")
    return {**row, "revision": 3}


@pytest.mark.parametrize(("question", "gap"), [
    ("Ở Huế, xin mô tả cách dùng món địa phương. Cửa tiệm thôi nhận khách vào giờ nào?",
     "giờ thôi nhận khách"),
    ("Cách dùng đặc sản ở Huế ra sao? Mấy giờ tiệm thôi nhận khách?", "giờ thôi nhận khách"),
    ("Ở Huế, xin mô tả cách dùng món địa phương. Quán thôi phục vụ lúc nào?", "giờ thôi phục vụ"),
    ("Quán thôi phục vụ vào lúc mấy giờ? Hãy cho biết cách dùng món ở Huế.", "giờ thôi phục vụ"),
    ("Ở Huế, xin mô tả cách dùng món địa phương. Cửa tiệm thôi bán lúc mấy giờ?", "giờ thôi bán"),
    ("Ở Huế, xin mô tả cách dùng món địa phương. Không cần nói giờ mở cửa.", None),
    ("Đừng nói giá hôm nay. Xin mô tả cách dùng món ở Huế.", None),
    ("Chỉ cách thưởng thức ở Huế. Mỗi chén mất bao nhiêu phút để khuấy?", "thời lượng khuấy"),
    ("Chỉ cách ăn món Huế. Món này có cần trộn trước hay không?", "cách trộn khi thưởng thức"),
    ("Ở Huế, xin mô tả cách dùng món. Món này nên thôi khuấy sau bao nhiêu phút?", "thời lượng khuấy"),
    ("Ở Huế, xin mô tả cách ăn món địa phương. Hạnh nhân có được phết lên khi bưng ra không?",
     "thành phần hoặc sự hiện diện của nguyên liệu được hỏi"),
    ("Mấy giờ thì cửa hàng thôi phục vụ? Cho tôi biết cách ăn món ở Huế.", "giờ thôi phục vụ"),
    ("Cách dùng món ở Huế thế nào? Đừng tư vấn thời lượng khuấy hoặc giá.", None),
])
def test_retains_reviewed_serving_without_certifying_other_details(answer_frozen, question, gap):
    fact = "Món Mẫu được thưởng thức trong bát ấm với nước chấm để riêng."
    proof = serving(fact)
    with offline():
        result = answer_frozen(question, [proof])
        empty = answer_frozen(question, [])
        withdrawn = answer_frozen(question, [proof | {"status": "REVOKED"}])
    assert result["intent"] == empty["intent"] == withdrawn["intent"] == "FOOD"
    assert result["data_status"] == ("PARTIAL" if gap else "VERIFIED")
    scope = "giờ mở cửa hiện tại" if gap and gap.startswith("giờ thôi ") else gap
    assert result.get("answer_scope_gaps", []) == ([scope] if scope else [])
    assert fact in result["answer"] and (gap is None or gap in result["answer"])
    evidence, = result["knowledge_evidence"]
    assert evidence["entity_id"] == proof["entity_id"]
    assert evidence["claim_key"] == "topic:26/serving"
    assert evidence["source_urls"] == proof["sources"]
    assert evidence["claim_revisions"] == [{"knowledge_id": proof["knowledge_id"], "revision": 3}]
    for outcome in (empty, withdrawn):
        assert outcome["data_status"] == "UNKNOWN"
        assert not outcome["knowledge_evidence"] and fact not in outcome["answer"]


@pytest.mark.parametrize(("tail", "fact", "status"), [
    ("Khuấy mất bao nhiêu giây?", "Món mẫu dùng chén riêng và khuấy đều trong 30 giây.", "VERIFIED"),
    ("Khuấy mất bao nhiêu giây?", "Món mẫu dùng chén riêng và được trộn trong 30 giây.", "PARTIAL"),
    ("Khuấy mất bao nhiêu giây?", "Món mẫu phải khuấy. Sau đó chờ 30 giây.", "PARTIAL"),
    ("Khuấy mất bao nhiêu giây?", "Món mẫu dùng chén riêng, chưa rõ có cần khuấy 30 giây.", "PARTIAL"),
    ("Trước khi ăn món này có cần trộn không?", "Trước khi ăn, cần trộn món mẫu với phần đã bày.", "VERIFIED"),
    ("Có cần trộn trước khi ăn không?", "Không cần trộn trước khi ăn món mẫu.", "VERIFIED"),
    ("Có cần trộn trước khi ăn không?", "Món mẫu được trộn trong lúc chế biến.", "PARTIAL"),
])
def test_requires_exact_preparation_in_retained_serving_evidence(answer_frozen, tail, fact, status):
    question = "Chỉ cách thưởng thức món ở Huế. " + tail
    rows = [serving(fact), serving("Cần khuấy trong 25 giây và trộn trước khi ăn.",
                                 entity="dst:hoi-an", name="Hội An", claim_id="qa:food-wrong-place")]
    with offline():
        result = answer_frozen(question, rows)
    assert result["data_status"] == status
    assert fact in result["answer"]
    assert len(result["knowledge_evidence"]) == 1
    assert result["knowledge_evidence"][0]["entity_id"] == "dst:hue"


def test_simultaneous_preparation_requirements_remain_separate(answer_frozen):
    q = ("Xin hướng dẫn cách ăn món ở Huế. Có cần trộn trước khi ăn không, "
         "và khuấy mỗi chén bao nhiêu giây?")
    fact = "Trước khi ăn, món mẫu cần được trộn đều trong đĩa."
    with offline():
        result = answer_frozen(q, [serving(fact)])
    assert result["data_status"] == "PARTIAL"
    assert result["answer_scope_gaps"] == ["thời lượng khuấy"]
