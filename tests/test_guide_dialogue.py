"""Regression suite for day scoping, task routing and private conversation memory."""
import pytest
from tests.test_conversation_issue59 import chat
from tests.test_field_brief import TOUR
from chat_context import read_context, contextualize
from guide_dialogue import party_update, grouping, dispatch

TWO = "Ngày 1: Đà Nẵng – Hội An. Ngày 2: Hội An – Huế. Lên lịch giúp mình."
GROUP = "Đoàn có 35 khách, xe 45 chỗ, trong đó 10 khách lớn tuổi."


def test_group_and_precise_turns(chat):
    hd, user = chat
    uid, post = user("group")
    tour = post(TWO)
    assert "Lên lịch giúp mình" not in tour["answer"]
    token = tour["context_token"]
    revised = post(GROUP, token)
    signed = read_context(hd.app.secret_key, revised["context_token"], uid, 1)
    assert signed["party"] == dict(guests=35, seats=45, older=10)
    assert signed["journey_id"] == tour["workspace"]["journey_id"]
    assert "đi bộ" in revised["answer"] and not revised["replace_workspace"]
    rain = post("Nếu ngày thứ hai ở Hội An mưa lớn thì sao?", revised["context_token"])
    assert all(term in rain["answer"] for term in ("Ngày 2", "Hội An", "giả định", "35 khách"))
    mismatch = post("Ngày thứ hai ở Hà Nội mưa thì sao?", rain["context_token"])
    assert "chưa khớp" in mismatch["answer"]
    split = post("Chia nhóm tối đa 8 người thì cần mấy nhóm?", mismatch["context_token"])
    assert "5 nhóm" in split["answer"] and "7 người" in split["answer"]
    note = post("Soạn tin nhắn báo khách cần mang gì cho ngày cuối.", split["context_token"])
    assert "Huế" in note["answer"] and "ngày 2" in note["answer"]
    _, outsider = user("outsider")
    assert "35 khách" not in outsider("Ngày 2 mưa thì sao?", note["context_token"])["answer"]
    fresh = post("Ngày 1: Hà Nội. Ngày 2: Ninh Bình.", note["context_token"])
    assert "party" not in read_context(hd.app.secret_key, fresh["context_token"], uid, 1)


def test_multiple_updates_and_conflict(chat):
    hd, user = chat
    uid, post = user("seat")
    tour = post(TWO)
    msg = post("Đoàn 50 khách", tour["context_token"])
    msg = post("Xe 29 chỗ", msg["context_token"])
    assert "thiếu ít nhất 21" in msg["answer"]
    bad = post("Có 60 khách lớn tuổi", msg["context_token"])
    assert "tổng đoàn" in bad["answer"]
    assert read_context(hd.app.secret_key, bad["context_token"], uid, 1)["party"] == {"guests":50,"seats":29}


def test_day_and_repeat_stop_edit_no_implicit_save(chat):
    hd, user = chat
    _, post = user("changes")
    tour = post(TWO)
    proposal = post("Bỏ Hội An khỏi ngày 2 giúp tôi",tour["context_token"])
    assert "Ngày 1: Đà Nẵng → Hội An" in proposal["answer"]
    assert "Ngày 2: Huế" in proposal["answer"]
    assert "chưa lưu" in proposal["answer"] and proposal["change_proposal"]
    assert not proposal["replace_workspace"]
    assert proposal["context_token"] == tour["context_token"]
    assert not post("Bỏ Huế khỏi ngày 1", tour["context_token"]).get("change_proposal")
    assert hd.engine.mutate_journey(TWO, "Bỏ Hội An")["changed"] is False
    only = hd.engine.mutate_journey("Ngày 1: Hội An. Ngày 2: Huế.", "Bỏ Hội An khỏi ngày 1")
    assert not only["changed"] and only["notes"]


def test_answer_to_date_prompt(chat):
    _, user = chat
    _, post = user("dates")
    tour = post(TOUR)
    token = tour["context_token"]
    assert "chưa hợp lệ" in post("31/02/2028", token)["answer"]
    proposed = post("25/12/2028", token)
    assert proposed["departure_proposal"]["date"] == "2028-12-25"
    assert not proposed["replace_workspace"]
    assert contextualize("25/12/2028", {"journey_id":8})[1] is False
    assert "ngày nào" in post("Nếu trời mưa thì sao?", token)["answer"]


@pytest.mark.parametrize("query", ["Xe 45 chỗ vào được không?", "Đoàn có 3 xe 45 chỗ", "Không có 5 khách",
                                  "Xe 45 chỗ hoặc xe 29 chỗ", "Từ 10 khách", "Có 10 khách ăn chay"])
def test_group_must_be_unambiguous(query):
    assert party_update(query) is None


@pytest.mark.parametrize("total,cap,groups", [(23,5,5),(80,20,4),(4,6,1),(17,3,6),(45,8,6)])
def test_balanced_groups(total,cap,groups):
    text = grouping(f"đoàn {total} người chia nhóm tối đa {cap} khách")
    assert f"ít nhất {groups} nhóm" in text


def test_do_not_guess_group_sizes_or_hijack_emergency():
    assert not grouping("50 khách chia nhóm tối đa 0 người")
    assert not grouping("50 khách và 3 trẻ chia nhóm tối đa 8 người")
    assert not dispatch("Khách bất tỉnh, không mặc áo phao")
    assert not dispatch("Khách lạc quan khi đến Đà Lạt")


def test_unscheduled_field_tasks(chat):
    _, user = chat
    _, post = user("field")
    for question, terms in [
        ("Một khách đi lạc trong chợ, làm sao đây?", ["điểm danh", "bảo vệ"]),
        ("Chuyến bay đến muộn, cần liên hệ tài xế và nhà hàng thế nào?", ["tài xế", "nhà hàng"]),
        ("Khách từ chối mặc áo phao khi đi thuyền", ["áo phao","thuyền trưởng"]),
        ("Vì sao Hội An từng là thương cảng quốc tế?", ["Thu Bồn", "đường sông"]),
        ("Giới thiệu Thành Nhà Hồ", ["1397","Thanh Hóa"]),
    ]:
        answer = post(question)
        assert all(term in answer["answer"] for term in terms)
        assert not answer["replace_workspace"]


def test_menu_followup_is_scoped(chat):
    _, user = chat
    _, post = user("dishes")
    token = post("Ẩm thực Huế")["context_token"]
    text = "Món nào trong số đó nên hỏi khách trước về dị ứng tôm?"
    answer = post(text, token)["answer"]
    assert "bánh nậm" in answer and "dùng chung" in answer
    assert "bánh nậm" not in post(text)["answer"]


def test_long_paste_preserves_last_day(chat):
    hd,_ = chat
    raw = "x" * 21000 + "\nNgày 5: Huế"
    assert hd._normalize_journey_input("Test", raw)[1] == raw
    with pytest.raises(ValueError):
        hd._normalize_journey_input("Test", "x" * 50001)


def test_day_advice_does_not_change_route(chat):
    _, user = chat
    _, post = user("mobility")
    trip = post("Lập lịch trình Đà Lạt – Nha Trang 2 ngày")
    assert "Vịnh Nha Trang" in trip["answer"]
    change = post("Điều chỉnh ngày đầu tiên để ít đi bộ.", trip["context_token"])
    assert "Ngày 1" in change["answer"] and "Đà Lạt" in change["answer"]
    assert "lối không bậc" in change["answer"] and not change["replace_workspace"]
    weather = post("Nếu ngày cuối sóng lớn, có phương án dự phòng nào?", change["context_token"])
    assert "Viện Hải dương học" in weather["answer"] and not weather["replace_workspace"]
    assert "chưa có xác nhận" in weather["answer"]


def test_field_service_and_attraction_precedence(chat):
    _, user = chat
    _, post = user("on-tour")
    for message, probe in [
        ("Tôi nên nhắc gì ở đền khi có người làm lễ?", "nhường lối"),
        ("Khách sạn không đủ phòng, cần làm gì?", "lễ tân"),
        ("Giới thiệu về địa đạo Củ Chi ở TP.HCM", "thương binh"),
        ("Giới thiệu Bến Ninh Kiều cho khách", "sông Hậu"),
        ("Nhà hàng xếp bàn tối đa 9 khách. Đoàn có 28 khách, cần bao nhiêu bàn?", "4 bàn"),
    ]:
        answer = post(message)
        assert probe in answer["answer"] and answer["result"]["data_status"] == "REFERENCE"
    location = post("Bến Ninh Kiều ở đâu?")
    assert "Cần Thơ" in location["answer"]
    assert location["result"]["data_status"] == "REFERENCE"
    assert not location["result"]["knowledge_evidence"]
    from guide_reference import site_note
    for other in ("Giá vé địa đạo Củ Chi", "Giờ mở cửa Bến Ninh Kiều", "Địa đạo Củ Chi hay Bến Ninh Kiều"):
        assert not site_note(other)
