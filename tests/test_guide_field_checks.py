import unicodedata

import pytest

from guide_field_checks import field_check, field_reply
from tests.test_conversation_issue59 import chat


CASES = [
    ("Xe 29 chỗ chở đoàn ra chợ Đà Lạt, mình cho khách xuống ngay trước cổng được chứ?",
     ("29 chỗ", "biển báo", "điểm đón trả", "chưa xác minh"), "chinhphu.vn"),
    ("Xe khách đón đoàn ở lối vào bảo tàng được không?",
     ("tài xế", "ban quản lý"), "chinhphu.vn"),
    ("Ô tô có được dừng để trả khách ngay cổng khu du lịch không?",
     ("biển báo", "điểm đón trả"), "chinhphu.vn"),
    ("Ở Nha Trang, trước lúc đưa khách lên ca nô đi đảo mình cần rà soát những gì?",
     ("áo phao", "điểm danh", "sức chở", "cảng vụ", "thời tiết", "hoãn"), "gov.vn"),
    ("Cho mình checklist trước khi xuống thuyền ở Ninh Bình.",
     ("áo phao", "điểm danh", "rời bến"), "gov.vn"),
    ("Trước khi đi cano ra đảo cần lưu ý gì về an toàn?",
     ("áo phao", "khóa", "thời tiết"), "gov.vn"),
    ("Vé tham quan Ngũ Hành Sơn ở Đà Nẵng hôm nay bao nhiêu một người? Nếu chưa rõ, chỉ mình chỗ hỏi cho chắc nhé.",
     ("chưa xác minh", "quầy vé", "nguhanhson.org", "Thủy Sơn", "động Âm Phủ"), "nguhanhson.org"),
    ("Đoàn đi cả Thủy Sơn và động Âm Phủ, làm sao xác nhận chi phí?",
     ("nguhanhson.org", "thang máy"), "nguhanhson.org"),
    ("Sa Pa sáng mai có sương mù dày không? Nếu chưa có bản tin thì tra nguồn nào trước khi cho xe chạy?",
     ("chưa xác minh", "sương mù", "Trung tâm Dự báo", "tầm nhìn", "nchmf.gov.vn"), "nchmf.gov.vn"),
    ("Kiểm tra sương mù trên đèo Hải Vân ở đâu trước lúc khởi hành?",
     ("thời điểm", "tầm nhìn", "nchmf.gov.vn"), "nchmf.gov.vn"),
    ("Đoàn có cả người lớn lẫn học sinh, muốn chốt tiền vé vào Văn Miếu – Quốc Tử Giám hôm nay thì liên hệ đâu và hỏi gì?",
     ("chưa xác minh", "Văn Miếu", "quầy vé", "người lớn", "học sinh", "giấy tờ", "vanmieu.gov.vn"), "vanmieu.gov.vn"),
    ("Giá vé học sinh vào Văn Miếu-Quốc Tử Giám xác nhận ở đâu?",
     ("thẻ học sinh", "vanmieu.gov.vn"), "vanmieu.gov.vn"),
    ("Vé vào Văn Miếu Hà Nội cho sinh viên thì hỏi ai về mức phí?",
     ("sinh viên", "Văn Miếu", "vanmieu.gov.vn"), "vanmieu.gov.vn"),
    ("Đi Dinh Độc Lập cùng học sinh, hỏi ai để chốt tiền vé?",
     ("học sinh", "giấy tờ", "dinhdoclap.gov.vn"), "dinhdoclap.gov.vn"),
    ("Muốn kiểm tra giá vé Hoàng thành Thăng Long thì hỏi ai?",
     ("Trung tâm Bảo tồn Di sản Thăng Long", "hoangthanhthanglong.vn"), "hoangthanhthanglong.vn"),
    ("Giá vé Ngũ Hành Sơn cho người lớn và học sinh xác nhận ở đâu?",
     ("Thủy Sơn", "học sinh", "người lớn", "giấy tờ"), "nguhanhson.org"),
]


@pytest.mark.parametrize("message,expected,source", CASES)
def test_guidance_falls_back_without_asserting_current_conditions(message, expected, source):
    data = field_check(message)
    assert data["field_task"] == "SERVICE_CHECK"
    assert data["data_status"] == "UNKNOWN"
    assert any(source in url for url in data["guide_sources"])
    assert all(term.casefold() in data["answer"].casefold() for term in expected)
    assert field_reply(unicodedata.normalize("NFD", message.upper())) == data["answer"]
    assert not any(t in data["answer"] for t in ("đồng", "VNĐ", "₫", "đã được phép", "sẽ có sương"))


@pytest.mark.parametrize("with_tour", [False, True])
def test_checks_through_offline_conversation(chat, with_tour):
    _, user = chat
    _, post = user("field-checks")
    token = post("Ngày 1: Đà Nẵng – Hội An. Ngày 2: Hội An – Huế.")["context_token"] if with_tour else None
    for message, expected, _ in (CASES[0], CASES[3], CASES[6], CASES[8], CASES[10]):
        response = post(message, token)
        answer = response.get("field_brief") or response["answer"]
        assert all(term.casefold() in answer.casefold() for term in expected), answer
        assert response["result"]["data_status"] == "UNKNOWN"
        assert not response["replace_workspace"]


def test_other_site_has_no_unrelated_operator_or_price():
    data = field_check("Vé tham quan Lam Kinh bao nhiêu, liên hệ ai để kiểm tra giá hôm nay?")
    assert "quầy vé" in data["answer"] and "nguhanhson" not in data["answer"]
    assert not data["guide_sources"]
    other = field_check("Vé tham quan Văn Miếu Trấn Biên cho học sinh kiểm tra giá ở đâu?")
    assert not other["guide_sources"] and "vanmieu.gov.vn" not in other["answer"]
    assert "học sinh" in other["answer"]


@pytest.mark.parametrize("message", [
    None, 0, "", " " * 400 + "Xe đón khách ở đâu?",
    "Xe đón khách ở đâu khi khách gặp tai nạn?", "Trước khi lên ca nô có khách bị ngất, cần kiểm tra gì?",
    "Khách bị đột quỵ, xe trả khách ở đâu?", "Cho xe chở khách xuống đèo được không?",
    "Mất liên lạc trong sương mù, tìm đoàn ở đâu?", "Xe hỏng phanh, cho khách xuống xe được chứ?",
    "Trước khi lên ca nô, thiếu áo phao thì nên làm gì?", "Trước khi xuống thuyền khách không chịu mặc áo phao cần làm gì?",
    "Tàu hỏa đi qua Nha Trang cần chuẩn bị những gì?", "Trước khi lên tàu điện cần kiểm tra gì?",
    "Cho khách xuống xe ngay cổng được chứ, khách đang khó thở.",
    "Trước lúc lên ca nô đang có lệnh cấm biển, kiểm tra gì?", "Thuyền đang chìm, trước khi xuống thuyền cần làm gì?",
    "Đón khách ở bến xe lúc mấy giờ?", "Xe 29 chỗ và xe 45 chỗ đón đoàn được không?",
    "Xe đi qua đèo bị sạt lở, nên cho khách xuống xe không?",
    "Xe có được đón khách tại chợ và giá vé tham quan hỏi ở đâu?", "Lời giới thiệu Đà Lạt cho khách trước khi xuống xe?",
    "Vé Ngũ Hành Sơn 40.000 đồng, tính tiền vé cho 12 người?",
    "Vé tàu ra đảo hỏi ai để biết giá?", "Giá vé máy bay tra ở đâu?", "Làm sao xác nhận chi phí lưu trú ở Ngũ Hành Sơn?",
    "Giá vé Văn Miếu – Quốc Tử Giám và Hoàng thành Thăng Long hỏi ai?",
    "Kiểm tra tiền vé vào Văn Miếu - Quốc Tử Giám và Dinh Độc Lập ở đâu?",
    "Học sinh đến Văn Miếu - Quốc Tử Giám bị ngất, tiền vé liên hệ đâu?",
    "Vé Văn Miếu – Quốc Tử Giám 70.000 đồng, có 12 học sinh thì hỏi ai tính tổng tiền vé?",
    "Giá vé xe đến Văn Miếu – Quốc Tử Giám hỏi ở đâu?",
    "Sáng mai Sa Pa có sương mù không?", "Sương mù dày, xe đã gặp nạn, tra nguồn nào?",
    "Sương mù là gì, nguồn gốc ra sao?", "Kiểm tra sương mù ở đâu và cần mang gì khi đi ca nô?",
    "Sương mù kèm sạt lở, tra nguồn nào?", "Đang lái xe bị mất tầm nhìn trong sương mù, kiểm tra ở đâu?",
    "Trước khi lên ca nô, 38 khách, mỗi ca nô 8 khách cần bao nhiêu chiếc?",
])
def test_preserve_specialists_and_ambiguous_queries(message):
    assert field_reply(message) is None


def test_online_photo_cannot_confirm_visibility():
    result = field_check("Sáng mai đèo Ô Quy Hồ có sương mù không, căn cứ vào ảnh trên mạng được không hay xem nguồn nào?")
    assert result["data_status"] == "UNKNOWN"
    assert "ảnh" in result["answer"].lower() and "nchmf.gov.vn" in result["answer"]
