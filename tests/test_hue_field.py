"""An editorial answer must never become a checked live quote."""
import re
import pytest
from guide_reference import reference_reply
from tests.test_conversation_issue59 import chat


def test_hue_student_then_edit_and_ticket(chat):
    _, user = chat
    _, post = user("hue-grade")
    first = post("Viết lời giới thiệu Đại Nội Huế cho học sinh lớp 6")
    assert "Các em" in first["answer"] and "Cơ Hạ" in first["answer"]
    assert first["result"]["data_status"] == "REFERENCE"
    assert any("dsvh.gov.vn/" in url for url in first["result"]["guide_sources"])
    short = post("Rút gọn thành hai câu", first["context_token"])
    assert "Các em" in short["answer"] and "Đại Nội" in short["answer"]
    assert len(short["answer"]) < len(first["answer"])
    price = post("Còn giá vé hôm nay thì sao?", short["context_token"])
    assert "eticket.hueworldheritage.org.vn/chon-ve" in price["answer"]
    assert "chưa xác minh" in price["answer"]
    assert price["result"]["data_status"] == "REFERENCE"


def test_ticket_source_and_no_invented_fares(chat):
    _, user = chat
    _, post = user("hue-ticket")
    price = post("Giá vé Đại Nội Huế hôm nay chính xác bao nhiêu? Nếu chưa rõ thì kiểm tra ở đâu?")
    assert "chưa xác minh" in price["answer"] and "Trung tâm Bảo tồn Di tích Cố đô Huế" in price["answer"]
    assert "https://eticket.hueworldheritage.org.vn/chon-ve" in price["answer"]
    assert not re.search(r"\d", price["answer"])
    assert price["result"]["intent"] == "PRICE" and price["result"]["data_status"] == "REFERENCE"


@pytest.mark.parametrize("question, anchor", [
    ("Viet loi gioi thieu Dai Noi Hue cho hoc sinh lop 6", "Các em"),
    ("Soạn bài thuyết minh về Hoàng thành Huế cho học sinh lớp 7", "Tử Cấm Thành"),
    ("Giới thiệu Ngọ Môn Huế cho trẻ em", "Ngũ Phụng"),
    ("Thuyết minh Ngọ Môn Huế", "1833"),
    ("Gợi ý hai điểm nổi bật ở Huế", "điện Thái Hòa"),
    ("Giá vé lăng Tự Đức ở Huế", "Tự Đức"),
    ("Vé tham quan Lăng vua Khải Định hôm nay bao nhiêu?", "Khải Định"),
    ("Giá vé lăng Minh Mạng Huế", "Minh Mạng"),
    ("Giá vé lăng Gia Long hôm nay", "Gia Long"),
])
def test_bounded_hue_questions(question, anchor):
    result = reference_reply(question)
    assert anchor in result["answer"]
    assert all(reference_reply(q) for q in result["guide_choices"])


@pytest.mark.parametrize("question", [
    "Thời tiết Đại Nội Huế hôm nay", "Đại Nội Huế và Đà Nẵng 2 ngày",
    "Giá vé Đại Nội Huế năm 2024", "Giá vé và giờ mở cửa Đại Nội Huế",
    "So sánh lăng Tự Đức và Đại Nội", "Trời mưa có nên đi Ngọ Môn không?",
    "Lịch sử và kiến trúc Đại Nội Huế", "Học sinh lớp 6 có được miễn vé Đại Nội Huế không?",
    "Ngọ Môn mở mấy giờ?", "Giá vé xe từ Đà Nẵng đến Huế",
])
def test_do_not_replace_unrelated_or_mixed_intents(question):
    assert reference_reply(question) is None
