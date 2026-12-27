"""Separate a dated or live requirement from its stable evidence."""
import pytest

from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


HISTORY = ("topic:09", "HISTORY", "Hồ sơ mẫu ghi lại hai mốc hình thành đã đối chiếu.")
SEASON = ("topic:03/seasonal_tourism", "TOURISM", "Hồ sơ mẫu khuyến nghị tham quan vào mùa X và dự phòng vào mùa Y.")
VISIT = ("topic:40", "TOURISM", "Hồ sơ mẫu giới thiệu trải nghiệm ở vườn mẫu.")
MENU = ("topic:26", "FOOD", "Hồ sơ mẫu giới thiệu món Mẫu Đỏ.")


def local_claim(facet):
    topic, domain, text = facet
    return claim(f"qa:{topic}", "dst:hue", "Huế", topic, domain, text)


@pytest.mark.parametrize(("q", "facet", "needed"), [
    ("Lịch sử hình thành Huế thế nào? Cho tôi cả dân số năm 2021.", HISTORY, "dân số năm 2021"),
    ("Dân số Huế năm 2021 là bao nhiêu? Và lịch sử hình thành nơi này ra sao?", HISTORY, "dân số năm 2021"),
    ("Lịch sử hình thành Huế ra sao và tên địa danh được ghi lần đầu trong văn bản nào?", HISTORY, "văn bản ghi tên địa danh lần đầu"),
    ("Lịch sử Huế thế nào? Diện tích hiện hành là bao nhiêu km²?", HISTORY, "diện tích theo địa giới hiện hành"),
    ("Thăm Huế vào mùa nào? Lối đi cho xe lăn ở đâu?", SEASON, "lối đi cho xe lăn"),
    ("Cho tôi giờ hoàng hôn ngày 07/03/2028. Du khách nên tham quan Huế vào mùa nào?", SEASON, "giờ mặt trời lặn ngày 07/03/2028"),
    ("Du khách nên tham quan Huế vào mùa nào? Không cần gợi ý trang phục.", SEASON, None),
    ("Du khách nên tham quan Huế vào thời điểm nào? Bỏ qua chỗ cho xe lăn, nhưng cần gợi ý trang phục.", SEASON, "trang phục phù hợp"),
    ("Nên trải nghiệm gì khi đến Huế? Cho biết điện thoại liên hệ ở đó.", VISIT, "số điện thoại liên hệ"),
    ("Ở Huế nên ăn món gì và mỗi phần bán giá bao nhiêu?", MENU, "giá món ăn hiện tại"),
    ("Nên ăn món gì ở Huế? Địa chỉ nào đang mở cửa?", MENU, "địa chỉ đang mở cửa"),
])
def test_retains_supported_clause_and_exact_missing_requirement(answer_frozen, q, facet, needed):
    proof = local_claim(facet)
    with offline():
        result = answer_frozen(q, [proof])
        empty = answer_frozen(q, [])
    assert result["data_status"] == ("PARTIAL" if needed else "VERIFIED")
    assert (needed in result.get("answer_scope_gaps", ())) if needed else not result.get("answer_scope_gaps")
    assert needed is None or needed in result["answer"]
    evidence, = result["knowledge_evidence"]
    assert evidence["entity_id"] == proof["entity_id"] and evidence["claim_key"] == proof["topic_id"]
    assert evidence["claim_revisions"] == [{"knowledge_id": proof["knowledge_id"], "revision": 2}]
    assert evidence["source_urls"] == proof["sources"] and proof["value"] in result["answer"]
    assert empty["data_status"] == "UNKNOWN" and not empty["knowledge_evidence"]


def test_dated_measure_has_independent_exact_proof(answer_frozen):
    history = local_claim(HISTORY)
    population = local_claim(("topic:31/population_total", "ADMIN", 100_000))
    population.update(as_of="2021-04-04", scope="dân số mẫu tại địa giới tương ứng")
    question = "Lịch sử hình thành Huế thế nào? Cho tôi cả dân số năm 2021."
    with offline():
        partial = answer_frozen(question, [history, {**population, "as_of": "2020-04-04"}])
        complete = answer_frozen(question, [history, population])
    assert partial["data_status"] == "PARTIAL"
    assert {row["claim_key"] for row in partial["knowledge_evidence"]} == {HISTORY[0]}
    assert complete["data_status"] == "VERIFIED"
    assert {row["claim_key"] for row in complete["knowledge_evidence"]} == {HISTORY[0], population["topic_id"]}
