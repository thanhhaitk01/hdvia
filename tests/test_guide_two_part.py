"""Ground the story independently of the real-time operational decision."""
import pytest

from guide_dialogue import dispatch
from guide_retrieval import topic_reference
from tests.test_conversation_issue59 import chat


@pytest.mark.parametrize("question,details", [
    ("Thưa đoàn thế nào về tác dụng của cây bẹo ở chợ nổi Cái Răng?", ("treo", "ghe")),
    ("Trên đường xuống Cần Thơ, khách hỏi cây bẹo ở chợ nổi Cái Răng có tác dụng gì. Mình kể sao cho khách nhớ?", ("treo", "sào")),
    ("Đoàn mình vừa qua Thanh Hóa, khách được tặng bánh gai Tứ Trụ. Nói ngắn gọn cho khách biết vỏ bánh ấy có gì mà màu lại sẫm thế?", ("lá gai", "nếp")),
    ("Màu đen ở lớp vỏ bánh gai Tứ Trụ là do đâu?", ("lá gai", "sẫm")),
])
def test_concrete_details(chat, question, details):
    _, create = chat
    _, ask = create("facet")
    answer = ask(question)
    assert all(word in answer["answer"] for word in details), answer["answer"]
    assert answer["result"]["data_status"] == "REFERENCE"


@pytest.mark.parametrize("message", [
    "Bánh gai Tứ Trụ có lá gì, giá bao nhiêu?",
    "Mua bánh gai Tứ Trụ ở đâu?", "Cây bẹo ở Cái Răng có gây nguy hiểm không?",
    "Giờ đi chợ Cái Răng để xem cây bẹo?", "Bánh gai Tứ Trụ sẫm màu có an toàn khi dị ứng đậu không?",
    "Bánh gai Tứ Trụ có từ năm nào?", "Cây bẹo ở chợ nổi Ngã Năm treo gì?",
])
def test_keep_uncovered_details_open(message):
    assert topic_reference(message) is None


@pytest.mark.parametrize("text,terms", [
    ("Giới thiệu đôi nét về vịnh Hạ Long và cho biết chiều nay tàu có được rời bến không, mình đưa cả đoàn đi được chứ?",
     ("cảng vụ", "chưa", "đá vôi")),
    ("Kể về vịnh Hạ Long cho đoàn. Tàu có được xuất bến sáng nay không?", ("cảng vụ", "đá vôi")),
    ("Khách muốn nghe Quan họ Bắc Ninh. Giải thích giúp liền anh, liền chị là ai rồi cho mình biết tối nay mấy giờ có suất diễn ở Nhà hát Dân ca Quan họ?",
     ("liền anh", "liền chị", "nhà hát", "chưa")),
    ("Giới thiệu Nhã nhạc cung đình Huế và tối nay có suất diễn lúc nào?", ("triều đình", "chưa", "biểu diễn")),
    ("Giới thiệu ca trù, tối nay có lịch biểu diễn không?", ("phách", "chưa", "biểu diễn")),
])
def test_combine_static_and_current_through_chat(chat, text, terms):
    _, make = chat
    _, post = make("mixed")
    response = post(text)
    assert response["result"]["data_status"] == "UNKNOWN"
    value = response["answer"].lower()
    assert all(word in value for word in terms), value
    assert not response["replace_workspace"]
    assert "giờ" not in value or "chưa" in value


@pytest.mark.parametrize("q", [
    "Kể về vịnh Hạ Long và giờ có người bị thương trên tàu, tàu được rời bến không?",
    "Giới thiệu vịnh Hạ Long và Sa Pa, chiều nay tàu được phép đi không?",
    "Kể về Quan họ và cho biết tối nay mấy giờ biểu diễn, giá vé thế nào?",
    "Giới thiệu ca trù và giờ chạy tàu hỏa?", "Kể về ca trù và tối nay ở Huế có mưa không?",
    "Giới thiệu vịnh Hạ Long, giờ tàu ra Phú Quốc đóng cửa chưa?",
    "Giới thiệu ca trù và lịch biểu diễn của Quan họ?",
    "Tàu rời bến được không? Giới thiệu vịnh Hạ Long và cho biết có sạt lở không?",
])
def test_do_not_redirect_operational_hazards_or_multiple_subjects(q):
    assert (dispatch(q) or {}).get("field_task") != "MIXED_CHECK"
