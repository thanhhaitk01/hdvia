"""Offline field interpretation only for the facets in the approved catalogue."""
import unicodedata

import pytest

from guide_retrieval import retrieve
from guide_source_cycle import site_cards
from guide_vietnam import SITES, reference
from tests.test_conversation_issue59 import chat


CASES = {
    "Đoan Môn": (
        ("Cột cờ", "điện Kính Thiên", "cửa giữa", "đếm"),
        ("Dừng ở Đoan Môn, nên cho khách quan sát gì trước?",
         "Đứng trước cổng Đoan Môn, làm sao giúp khách hình dung trục chính của Hoàng thành?",
         "Ở Đoan Môn, mời học sinh nhìn vào chi tiết nào đầu tiên?"),
    ),
    "Địa đạo Vịnh Mốc": (
        ("ba tầng", "gia đình", "sinh hoạt"),
        ("Khách hỏi dưới hầm Vịnh Mốc có cả làng sống được không?",
         "Ở Vịnh Mốc, chi tiết nào giúp học sinh hiểu vì sao người ta gọi đây là làng dưới lòng đất?",
         "Tại địa đạo Vịnh Mốc, các gia đình sinh hoạt ra sao?"),
    ),
    "Dinh Độc Lập": (
        ("rèm hoa đá", "tầng hai", "đốt trúc"),
        ("Nhìn mặt ngoài Dinh Độc Lập nên kể câu chuyện kiến trúc nào?",
         "Chi tiết nào trên Dinh Độc Lập gợi hình ảnh cây trúc?",
         "Ở Sài Gòn, nên chú ý gì trên mặt tiền Dinh Độc Lập?"),
    ),
}


def test_observations_via_chat(chat):
    _, user = chat
    _, ask = user("observe")
    for site, (terms, questions) in CASES.items():
        for question in questions:
            result = ask(question)
            answer = result.get("field_brief") or result["answer"]
            assert all(t.casefold() in answer.casefold() for t in terms), (question, answer)
            assert result["result"]["data_status"] == "REFERENCE"
            assert result["result"]["subjects"][0]["name"] == site
            assert "Củ Chi" not in answer


def test_observations_reuse_existing_references():
    for site, (_, questions) in CASES.items():
        for question in questions:
            note = reference(unicodedata.normalize("NFD", question.upper()))
            assert note["guide_sources"][0] == (SITES | site_cards())[site][2]
            assert note["reference_scope"] == {"name": site, "vietnam_topic": "DESTINATION"}
            assert "VERIFIED" not in note.values()
            assert retrieve(question, {}) is None


@pytest.mark.parametrize("q", [
    "Dừng ở Đoan Môn, vé vào xem bao nhiêu?", "Giá vé Đoan Môn khi quan sát cửa giữa?",
    "Dừng ở Đoan Môn, có vé quan sát không?", "Đến Đoan Môn, có được quan sát không?",
    "Quan sát Đoan Môn khi nào?", "Dinh Độc Lập có cho khách quan sát mặt ngoài không?",
    "CÓ BÁN VÉ nhìn mặt tiền Dinh Độc Lập không?", "Các gia đình ở Vịnh Mốc sinh hoạt khi nào?",
    "Vịnh Mốc có gia đình sống ở đây không?", "Vịnh Mốc có sóng không?",
    "Trời có mưa khi khách quan sát Đoan Môn không?", "Quan sát Đoan Môn từ xe lăn được không?",
    "Đoan Môn và Dinh Độc Lập có kiến trúc thế nào?", "Đoan Môn và Củ Chi, nên quan sát gì?",
    "Đoan Môn có liên quan gì đến lịch sử của triều Nguyễn?", "Sạt lở khi quan sát Đoan Môn?",
    "Xe dừng trước Đoan Môn cho khách quan sát được không?", "Địa đạo Vịnh Mốc bao nhiêu người sống?",
    "Hôm nay các gia đình ở Vịnh Mốc còn sống trong hầm không?", "Kể về cả làng Vịnh Mốc năm 1966?",
    "Trong hầm Vịnh Mốc có sóng điện thoại không?", "Ở Vịnh Mốc, chi tiết nào giúp hình dung hầm Củ Chi?",
    "Có thể sống dưới hầm Vịnh Mốc an toàn khi trời mưa không?", "Địa đạo Vịnh Mốc và làng Cổ Đô?",
    "Ai đổi tên Dinh Độc Lập?", "Giờ mở cửa Dinh Độc Lập?", "Đứng trước Dinh Độc Lập có được chụp ảnh không?",
    "Cho xem hình ảnh mặt ngoài Dinh Độc Lập", "Tầng hai Dinh Độc Lập có đóng cửa không?",
    "Nhìn mặt ngoài Dinh Độc Lập, nên kể chuyện lịch sử năm nào?", "Mặt ngoài Dinh Độc Lập có an toàn không?",
])
def test_uncovered_or_live_subjects_are_not_served_as_observations(q):
    assert retrieve(q, SITES | site_cards()) is None
