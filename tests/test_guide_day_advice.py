"""Scoped travel advice, including anaphora across different days."""
from copy import deepcopy

import pytest

from chat_context import read_context
from guide_followup import focus_query, followup, needs_followup
from tests.test_conversation_issue59 import chat


def plan():
    return {"days": [{"day": 1, "places": ["Hà Nội"]},
                     {"day": 2, "places": ["Ninh Bình", "Thanh Hóa"], "estimated_drive_minutes": 80,
                      "recommended_buffer_minutes": 16},
                     {"day": 3, "places": ["Huế"]}]}


def test_date_not_tour_and_no_mutation():
    journey = plan()
    for message in ("Ngày 4 rảnh buổi sáng", "Ngày 1 tháng 2 chỉ có buổi sáng",
                    "Bỏ Huế ngày 3 để đi ít hơn", "Ngày 2 chỉ còn buổi sáng, thêm một điểm",
                    "Ngày 1 và ngày 2 ưu tiên gì buổi sáng?", "Ngày 1 nếu có bão, tìm nơi có mái che",
                    "Ngày 1 sáng mai có mưa không?", "Ngày 2 cần tư liệu thuyết minh gì?",
                    "Ngày 1 ít đi bộ, chuyển sang ngày 3", "Hôm đó ở đâu có mái che?"):
        assert followup(message, journey) is None, message


def test_one_day_only():
    route = plan()
    original = deepcopy(route)
    q = "Giữ nguyên ngày 1 và ngày 3, nếu ngày 2 chỉ còn buổi sáng thì có gấp không?"
    assert "ngày 1" not in focus_query(q)
    assert focus_query("Ngày 1 và ngày 2") == "Ngày 1 và ngày 2"
    advice = followup(q, route, {"older": 4})
    assert advice["_followup_day"] == 2 and advice["_reuse_context_journey"]
    assert all(x in advice["answer"] for x in ("Ninh Bình", "Thanh Hóa", "80 phút", "16 phút", "buổi sáng", "ghế"))
    assert all(x not in advice["answer"] for x in ("Huế", "Hà Nội"))
    assert route == original


def test_state_and_warnings():
    route = plan()
    q = "Nếu ngày 1 mưa, chỗ nào có mái che?"
    route["weather_impact"] = [{"day": 1, "official_messages": ["warning"]}]
    assert not followup(q, route)
    assert not needs_followup("Dịch sang tiếng Anh", {"journey_id": 2, "_followup_day": 1})
    assert not needs_followup("Hôm đó mưa, đi đâu trong nhà?", {"_followup_day": 2})
    assert not followup("Dịch sang tiếng Anh", {**route, "_spoken_day": True})
    assert not followup("Dịch phần vé máy bay sang tiếng Anh", {**route, "_spoken_day": 1})


@pytest.mark.parametrize("site,key", [
    ("Cần Thơ", "Bảo tàng Cần Thơ"), ("Nha Trang", "Hải dương học"),
    ("Đà Nẵng", "Điêu khắc Chăm"), ("Đà Lạt", "Nam Phương"), ("Hà Nội", "Phụ nữ"),
    ("Thanh Hóa", "Bảo tàng tỉnh"), ("Huế", "Cổ vật"), ("Ninh Bình", "Bảo tàng"),
])
def test_countrywide_shelter(site, key):
    journey = {"days": [{"day": 7, "places": [site]}], "_followup_day": 7}
    result = followup("Nếu hôm ấy mưa thì có điểm nào trong nhà?", journey)
    assert key in result["answer"] and "xác nhận" in result["answer"] and result["sources"][0].startswith("https://")
    assert result["data_status"] == "REFERENCE"
    spoken = followup("Ngày 7 soạn lời dẫn trên xe", journey)
    english = followup("Dịch lời dẫn trên sang tiếng Anh", {**journey, "_spoken_day": spoken["_spoken_day"]})
    assert english["sources"] == spoken["sources"] and "Welcome" in english["answer"]


def test_signed_turns(chat):
    hd, user = chat
    uid, post = user("bilingual-day")
    trip = post("Lập lịch trình Đà Nẵng – Hội An – Huế 3 ngày cho đoàn gia đình.")
    a = post("Ngày thứ hai cả đoàn chỉ rảnh buổi chiều, nên ưu tiên đi đâu trước?", trip["context_token"])
    assert "buổi chiều" in a["answer"] and "phố cổ" in a["answer"].lower()
    b = post("Nếu hôm đó mưa, gợi ý thêm một nơi có mái che gần phố cổ nhé.", a["context_token"])
    assert "Gốm sứ" in b["answer"] and "xác nhận" in b["answer"]
    c = post("Đổi sang ngày cuối nhé. Cho tôi lời mở đầu thuyết minh trên xe, ngắn thôi.", b["context_token"])
    assert "sông Hương" in c["answer"]
    d = post("Giữ ý vừa rồi, chuyển sang tiếng Anh giúp tôi.", c["context_token"])
    assert "Perfume River" in d["answer"] and "dynasty" in d["answer"]
    for step in (a, b, c, d):
        assert not step["replace_workspace"]
        assert read_context(hd.app.secret_key, step["context_token"], uid, 1)["journey_id"] == trip["workspace"]["journey_id"]
    _, stranger = user("other-session")
    assert "Perfume River" not in stranger("Dịch sang tiếng Anh", c["context_token"])["answer"]


def test_known_time_budget_and_rest():
    result = followup("Ngày 2 chỉ còn 2 tiếng, liệu có kịp?", plan())
    assert "24 phút" in result["answer"]
    assert "hết quỹ thời gian" in followup("Ngày 2 cả đoàn chỉ có 1 giờ", plan())["answer"]
    assert "nghỉ ở Ninh Bình" in followup("Ngày 2 đoàn có người già, đi ít hơn thì nên ưu tiên gì?", plan())["answer"]


def test_two_days_on_shore_and_rain_backups(chat):
    _, user = chat
    _, post = user("ashore")
    tour = post("Lập lịch trình Hải Phòng – Hạ Long 2 ngày")
    sea = post("Ngày sau tàu không chạy thì thay bằng gì trên bờ?", tour["context_token"])
    assert not sea["replace_workspace"]
    assert all(x in sea["answer"] for x in ("Ngày 2", "Hạ Long", "Bảo tàng Quảng Ninh", "trên bờ", "xác nhận"))
    central = post("Lập lịch trình Đà Nẵng – Hội An – Huế 3 ngày")
    change = post("Giữ nguyên ngày 1 và ngày 3. Nếu ngày 2 mưa lớn thì thay đi bộ ngoài trời bằng hoạt động trong nhà nào ở Hội An?", central["context_token"])
    assert not change["replace_workspace"]
    assert all(x in change["answer"] for x in ("Ngày 2", "Hội An", "Gốm sứ", "giữ nguyên", "nhóm"))
    assert "Huế" not in change["answer"]


def test_ashore_variants_and_safeguards():
    trip = plan()
    q = "Hôm sau nếu thuyền ngừng chạy thì ở đất liền làm gì?"
    assert not followup(q, trip)
    trip["_followup_day"] = 2
    assert "Cổ vật" in followup(q, trip)["answer"]
    trip["_followup_day"] = 3
    assert not followup(q, trip)
    assert not followup("Ngày 2 có bão, tàu không chạy thì thay bằng gì trên bờ?", trip)
    assert not followup("Ngày 2 thay chuyến đi bằng hoạt động trong nhà ở Thanh Hóa.", trip)
    assert not followup("Ngày 2 nếu mưa, thay đi bộ ngoài trời bằng hoạt động trong nhà rồi thêm điểm mới.", trip)


def test_round_trip_summary_includes_return(chat):
    _, user = chat
    _, post = user("roundtrip")
    trip = post("Ngày 1: Đà Nẵng – Hội An. Ngày 2: Hội An – Huế. Ngày 3: Huế – Đà Nẵng.")
    assert "**Lộ trình:** Đà Nẵng → Hội An → Huế → Đà Nẵng." in trip["answer"]
    assert "chừa buffer" not in trip["answer"]


def test_short_stop_signed_followup_without_tour(chat):
    _, user = chat
    _, post = user("shortvisits")
    start = post("Đoàn có người cao tuổi, ghé Hội An buổi chiều đi bộ ít thì nên đi đâu?")
    assert "phố cổ" in start["answer"].lower() and "ngồi nghỉ" in start["answer"]
    assert not start["replace_workspace"]
    question = "Nếu trời mưa lúc đó thì đổi sang đâu?"
    rain = post(question, start["context_token"])
    assert "Bảo tàng Gốm sứ" in rain["answer"] and "ngồi nghỉ" in rain["answer"]
    assert "Bảo tàng Gốm sứ" not in post(question)["answer"]
    fresh = post("Chỉ có hai tiếng ở trung tâm Đà Lạt, muốn ngắm cảnh thì đi đâu?", rain["context_token"])
    assert "120 phút" in fresh["answer"] and "Hồ Xuân Hương" in fresh["answer"]
    less = post("Nếu chỉ còn 40 phút thì giữ lại chỗ nào?", fresh["context_token"])
    assert "40 phút" in less["answer"] and "Hồ Xuân Hương" in less["answer"]
    assert "Hội An" not in less["answer"]


def test_short_visit_yields_to_other_questions():
    from guide_followup import short_visit
    previous = {"reference_scope":{"short_visit":True,"name":"Đà Lạt","minutes":120}}
    for q in ("Nếu chỉ còn 30 phút thì giữ lại chỗ nào ở Huế và Hội An?",
              "Nếu chỉ còn 30 phút ở ga thì nên đi đâu?",
              "Ông bà đi đâu nếu có cảnh báo ngập ở Đà Lạt?",
              "Nếu mưa thì dự báo ở đó thế nào?", "Ở đó có chỗ nào cho xe lăn?"):
        assert short_visit(q, previous, []) is None
    assert short_visit("Nếu chỉ còn 40 phút thì giữ lại chỗ nào?", {}, []) is None
    assert short_visit("Nếu chỉ còn 40 phút thì giữ lại chỗ nào?", previous, [{"name":"Cao Bằng"}]) is None


def test_central_walk_and_indoor_alternative(chat):
    hd, user = chat
    uid, post = user("city-walk")
    first = post("Ở Hải Phòng, đoàn có 90 phút quanh Nhà hát thành phố trước giờ ăn trưa. Gợi ý vài chỗ gần đó đi bộ được nha.")
    assert all(part in first["answer"] for part in ("90 phút", "Quảng trường Nhà hát", "vườn hoa", "ăn trưa")), first["answer"]
    assert not first["replace_workspace"]
    scope = read_context(hd.app.secret_key, first["context_token"], uid, 1)["reference_scope"]
    assert scope["name"] == "Hải Phòng" and scope["minutes"] == 90
    question = "Nếu nắng quá thì cho mình phương án B, chỉ ghé một chỗ trong nhà gần đấy thôi."
    backup = post(question, first["context_token"])
    assert all(part in backup["answer"] for part in ("90 phút", "Bảo tàng Hải Phòng", "66 Điện Biên Phủ", "xác nhận")), backup["answer"]
    assert "vườn hoa" not in backup["answer"] and not backup["replace_workspace"]
    assert "Bảo tàng Hải Phòng" not in post(question)["answer"]


def test_short_visit_variants_and_live_constraints():
    from guide_followup import short_visit
    first = short_visit("Đoàn còn một tiếng rưỡi ở trung tâm Hải Phòng, đi dạo đâu trước bữa trưa?", {}, [])
    assert first["reference_scope"]["minutes"] == 90
    assert "haiphong.gov.vn/" in first["guide_sources"][0]
    context = {"reference_scope": first["reference_scope"]}
    fewer = short_visit("Nếu chỉ còn 30 phút thì giữ lại chỗ nào?", context, [])
    assert "Quảng trường Nhà hát" in fewer["answer"] and "vườn hoa" not in fewer["answer"]
    for question in ("Gần đó có chỗ nào trong nhà tránh nắng?", "Lỡ trời mưa thì ghé đâu gần đây?",
                     "Nắng quá, tìm giúp một nơi có mái che ở đó."):
        alt = short_visit(question, context, [])
        assert "Bảo tàng Hải Phòng" in alt["answer"] and "xác nhận" in alt["answer"]
    for question in ("Ở đó chiều nay nắng không?", "Nếu có bão thì ghé đâu trong nhà gần đó?",
                     "Ở đó có điểm nào trong nhà đang mở cửa?", "Ăn gì ở đó trong 30 phút?",
                     "Gần đó có chỗ nào trong nhà ở Huế và Đà Lạt?"):
        assert short_visit(question, context, []) is None
