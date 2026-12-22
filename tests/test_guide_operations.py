"""Field advice works without a booking service, network or model."""
import pytest

from guide_capacity import capacity_reply
from guide_dialogue import dispatch
from guide_operations import field_answer
from guide_reminder import timed_reminder


@pytest.mark.parametrize("q,task,parts", [
    ("Chủ đò bảo thiếu 3 áo phao mà vẫn muốn cho đoàn lên, nên làm gì?",
     "LIFE_JACKET_SUPPLY", ("Không cho", "bổ sung", "điểm danh", "hoãn")),
    ("Nghe nói đoạn đường vào bản bị sạt lở, xe có nên đi tiếp?",
     "ROAD_CHECK", ("Chưa thể xác nhận", "đỗ an toàn", "cảnh sát giao thông", "hoãn")),
    ("Làm sao biết sáng mai phà có được phép rời bến?",
     "SAILING_CHECK", ("chưa xác minh", "cảng vụ", "đơn vị vận chuyển", "trên bờ")),
    ("Hôm nay cáp treo Fansipan đóng cửa lúc mấy giờ?",
     "SERVICE_CHECK", ("chưa xác minh", "Sun World Fansipan Legend", "chuyến xuống cuối")),
    ("Cáp treo ở nơi khác có chạy không?",
     "SERVICE_CHECK", ("chưa xác minh", "đơn vị vận hành")),
    ("Khách vừa đến nhà hàng mới báo ăn chay, xử lý thế nào?",
     "SPECIAL_MEAL", ("Hỏi riêng", "bếp", "nước mắm", "phụ phí", "thay thế")),
])
def test_advice(q, task, parts):
    data = dispatch(q)
    assert data["data_status"] == "REFERENCE" and data["field_task"] == task
    assert all(term in data["answer"] for term in parts)
    assert not data["days"]
    if task in ("LIFE_JACKET_SUPPLY", "ROAD_CHECK", "SAILING_CHECK"):
        assert ".gov.vn/" in data["guide_sources"][0]


@pytest.mark.parametrize("q,answer", [
    ("Đi mất 50 phút, phải có mặt tại sân bay lúc 14h30, muốn dư thêm 20 phút. Xe chạy lúc mấy giờ?", "13:20"),
    ("Cần tới bến lúc 00:10. Xe chạy mất 35 phút. Khởi hành lúc nào?", "23:35 ngày hôm trước"),
    ("Đoàn cần đến ga lúc 3 giờ 10 chiều, đi mất 1 giờ 20 phút, dự phòng 30 phút. Nên xuất phát lúc nào?", "13:20"),
    ("Di chuyển 25 phút. Phải đến lúc 8h, nên đi lúc mấy giờ?", "07:35"),
])
def test_departure(q, answer):
    data = field_answer(q)
    assert data["field_task"] == "DEPARTURE_TIME"
    assert answer in data["answer"]


@pytest.mark.parametrize("q", [
    "Bất tỉnh khi đi thuyền thiếu áo phao", "Khách bị vùi lấp vì sạt lở đường đèo, làm gì?",
    "Tôi cần địa chỉ nhà hàng ăn chay ở Hà Nội", "Tên cáp treo Fansipan có ý nghĩa gì?",
    "Tôi muốn đặt ca nô đi đảo", "Khách dị ứng khó thở ở nhà hàng có suất chay, làm gì?",
    "Xe chạy mất 25 phút, cần đến lúc 15:75. Đi lúc nào?",
    "Xe chạy mất 25 phút, cần đến lúc 08:15 hoặc 9h. Khởi hành lúc nào?",
    "Phải đến sân bay lúc 15h, đi mất 20-40 phút. Khởi hành lúc nào?",
    "Cần đến khách sạn lúc 3:45 pm, đi mất 30 phút. Xuất phát lúc nào?",
    "Nếu cấm biển không có tàu ra đảo thì có phương án dự phòng nào?",
    "Máy bay cất cánh lúc 18h. Phải đến sân bay lúc nào nếu xe chạy mất 40 phút?",
    "Phải tới ga lúc 10h, đi mất 30 phút đã gồm 5 phút dự phòng. Khởi hành lúc nào?",
    "Đi lúc mấy giờ? Phải đến lúc 10h, đi mất 25 phút và muốn dư thêm một tiếng.",
])
def test_no_guess_or_emergency_override(q):
    assert field_answer(q) is None


@pytest.mark.parametrize("unit,total,limit", [("xe điện", 38, 6), ("thuyền", 21, 7), ("xe trung chuyển", 12, 5)])
def test_vehicle(unit, total, limit):
    answer = capacity_reply(f"Đoàn {total} người, mỗi {unit} chở tối đa {limit} khách. Cần thuê mấy {unit} cho một lượt?")
    assert f"ít nhất {(total+limit-1)//limit} {unit}" in answer
    assert "một lượt" in answer


def test_explicit_passenger_limit():
    assert "5 xe điện" in capacity_reply("Đoàn 29 hành khách. Mỗi xe điện chở 6 hành khách. Thuê mấy xe?")


@pytest.mark.parametrize("q", [
    "Đoàn 30 khách, mỗi xe điện 8 chỗ cần mấy xe điện?",
    "Mỗi xe điện chở 8 khách, cần mấy xe điện cho 24 khách trong hai lượt?",
    "Đoàn 18 người, mỗi xe điện tối đa 7 người bao gồm tài xế. Cần mấy xe điện?",
])
def test_no_assumed_passenger_capacity(q):
    assert capacity_reply(q) is None


def test_time_place_draft():
    assert timed_reminder("Khách hẹn tập trung ở cổng chính lúc 7h15 sáng. Soạn một câu tiếng Anh để tôi nhắc đoàn.") == "Please meet at the main gate at 07:15."
    assert timed_reminder("Khách hẹn tập trung ở sảnh lúc 6h chiều. Viết câu tiếng Anh để nhắc cả đoàn.") == "Please meet in the lobby at 18:00."


@pytest.mark.parametrize("q,expected", [
    ("Đoàn từ Mỹ Tho có 27 người, mỗi xuồng ngồi tối đa 4 khách. Nếu đi cùng một đợt phải gọi mấy xuồng?", "7 xuồng"),
    ("Đoàn từ Cần Thơ gồm 19 khách, mỗi ghe chở 5 khách. Cần mấy ghe cho 1 đợt?", "4 ghe"),
])
def test_origin_does_not_change_passenger_count(q, expected):
    assert expected in capacity_reply(q)


@pytest.mark.parametrize("q", [
    "Đoàn từ 21 đến 23 người cần mấy xuồng, mỗi xuồng chở 6 khách?",
    "Đoàn 21 người cần mấy xuồng nếu đi hai đợt, mỗi xuồng chở 6 khách?",
    "Đoàn 22 người cần mấy xuồng, mỗi xuồng chở 6 người gồm người lái?",
    "Đoàn 12 người cần mấy ghe, mỗi ghe chở 5 người nhưng thiếu áo phao?",
])
def test_decline_uncertain_boat_split(q):
    assert capacity_reply(q) is None


def test_lost_property_and_island_verification():
    response = field_answer("Ở Phú Quốc khách để quên ví trên xe đã rời khách sạn, nên làm bước nào trước?")
    assert response["field_task"] == "LOST_PROPERTY"
    assert all(t in response["answer"] for t in ["tài xế", "đỗ an toàn", "ghế", "bàn giao", "Hỏi riêng"])
    assert "lễ tân" in field_answer("Khách bỏ quên túi ở khách sạn, làm gì?")["answer"]
    assert field_answer("Khách bị cướp mất ví trên xe") is None
    answer = field_answer("Khách muốn đi đảo Lý Sơn ngày kia. Chốt chuyến tàu luôn được chưa và hỏi lịch ở đâu?")
    assert answer["field_task"] == "SAILING_CHECK" and "cảng vụ" in answer["answer"]
    assert field_answer("Tàu hỏa đi qua biển chạy lúc mấy giờ?") is None
