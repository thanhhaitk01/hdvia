"""Room counts use the stated occupancy and a separate signed allocation."""
import pytest

from chat_context import read_context
from guide_capacity import capacity_reply
from guide_session import group_turn
from tests.test_conversation_issue59 import chat

BASE = "Đoàn có 38 khách, mỗi phòng ở tối đa 3 người. Mình cần đặt ít nhất bao nhiêu phòng?"
SINGLES = ("Hai người trong đoàn ấy muốn ở riêng, mỗi người một phòng, "
           "số còn lại vẫn ở ghép như cũ. Vậy tổng cộng mấy phòng?")


def test_room_split_in_signed_chat(chat):
    hd, user = chat
    uid, ask = user("rooms")
    first = ask(BASE)
    assert "ít nhất 13 phòng" in first["answer"]
    token = first["context_token"]
    scope = read_context(hd.app.secret_key, token, uid, 1)
    assert scope["party"] == {"room_guests": 38, "room_limit": 3}
    response = ask(SINGLES, token)
    assert all(k in response["answer"] for k in ("14 phòng", "2 phòng riêng", "36 khách", "12 phòng"))
    assert not response["replace_workspace"]
    assert read_context(hd.app.secret_key, response["context_token"], uid, 1)["party"]["room_singles"] == 2
    _, other = user("rooms-other")
    assert "14 phòng" not in other(SINGLES, token)["answer"]
    assert "14 phòng" not in ask(SINGLES, token + "x")["answer"]
    reset = ask("Đoàn mới có 26 khách.", token)
    assert read_context(hd.app.secret_key, reset["context_token"], uid, 1)["party"] == {"guests": 26}
    assert "14 phòng" not in ask(SINGLES, reset["context_token"])["answer"]


def test_room_split_in_open_itinerary(chat):
    hd, user = chat
    uid, ask = user("rooms-tour")
    tour = ask("Ngày 1: Hà Nội. Ngày 2: Quảng Ninh.")
    first = ask(BASE, tour["context_token"])
    result = ask(SINGLES, first["context_token"])
    assert "14 phòng" in result["answer"] and not result["replace_workspace"]
    change = ask("Đoàn có 23 khách", result["context_token"])
    assert read_context(hd.app.secret_key, change["context_token"], uid, 1)["party"] == {"guests": 23}


@pytest.mark.parametrize("total,limit,private", [
    (1, 1, 1), (5, 2, 4), (27, 4, 3), (71, 3, 10), (33, 5, 33), (9999, 10, 99),
])
def test_minimum_rooms_with_private_subset(total, limit, private):
    question = (f"Đoàn {total} người, {limit} khách/phòng, trong đó {private} người mỗi người một phòng. "
                "Cần bao nhiêu phòng?")
    answer = capacity_reply(question)
    assert f"ít nhất {private + (total-private+limit-1)//limit} phòng" in answer
    if private == total:
        assert "Xếp 0 khách" not in answer


def test_no_guessed_capacity_or_party():
    assert "tối đa" in capacity_reply("Đoàn 31 khách cần mấy phòng?")
    assert "bao nhiêu khách" in capacity_reply("Mỗi phòng tối đa 4 người, cần mấy phòng?")
    assert "bao nhiêu khách" in capacity_reply(SINGLES)
    assert "ít nhất 9 phòng" in capacity_reply("Mỗi phòng 3 người, đặt mấy phòng?", {"guests": 26})
    assert "ít nhất 7 phòng" in capacity_reply("19 khách cần mấy phòng 3 người?")
    assert "ít nhất 11 phòng" in capacity_reply("27 khách, 2 khách phòng đơn, còn lại 3 người/phòng, cần mấy phòng?")
    assert "bao nhiêu khách cần phòng riêng" in capacity_reply(SINGLES, {"room_guests": 1, "room_limit": 2})


def test_missing_occupancy_resets_previous_allocation():
    old = {"room_guests": 38, "room_limit": 3, "room_singles": 2}
    state = group_turn("Đoàn 31 khách cần mấy phòng?", {"party": old})
    assert "tối đa" in state["answer"] and state["_party"] == {"room_guests": 31}
    new = group_turn("Mỗi phòng tối đa 4 người.", {"party": state["_party"]})
    assert "ít nhất 8 phòng" in new["answer"]
    assert "31 khách" in new["answer"]
    assert capacity_reply("Mỗi phòng tối đa 4 người.") is None


@pytest.mark.parametrize("bad", [0, -1, True, "38", 10000, 2.5])
def test_room_values_must_be_bounded_integers(bad):
    assert capacity_reply(SINGLES, {"room_guests": bad, "room_limit": 3}) is None
    assert capacity_reply(SINGLES, {"room_guests": 38, "room_limit": bad}) is None


def test_what_if_does_not_change_the_actual_group():
    room = group_turn(BASE, {})
    state = {"party": room["_party"]}
    trial = group_turn("Nếu 5 khách ở phòng đơn, phải đặt mấy phòng?", state)
    assert "16 phòng" in trial["answer"] and trial["_party"] == state["party"]
    confirmed = group_turn("3 khách cần phòng đơn, vậy phải đặt mấy phòng?", state)
    assert "15 phòng" in confirmed["answer"]
    follow = group_turn("Nếu mỗi phòng ở được 4 người thì cần mấy phòng?", {"party": confirmed["_party"]})
    assert "12 phòng" in follow["answer"] and follow["_party"] == confirmed["_party"]
    new = group_turn("Đoàn 19 khách, mỗi phòng tối đa 3 người, đặt mấy phòng?", {"party": confirmed["_party"]})
    assert "7 phòng" in new["answer"] and "room_singles" not in new["_party"]


@pytest.mark.parametrize("question", [
    "Đoàn có -23 người, mỗi phòng 2 khách, cần mấy phòng?",
    "Đoàn khoảng 23 người, mỗi phòng 3 khách, cần mấy phòng?",
    "Đoàn ít nhất 23 người, mỗi phòng 3 khách, cần mấy phòng?",
    "Đoàn 30 khách và 2 HDV, mỗi phòng 4 người cần mấy phòng?",
    "Đoàn 21 khách, 3 trẻ em, mỗi phòng 2 người, cần mấy phòng?",
    "Đoàn 15 khách, mỗi phòng 0 người, cần mấy phòng?",
    "Đoàn 15 khách, mỗi phòng 2.5 người, cần mấy phòng?",
    "Đoàn 15 khách, mỗi phòng 2 hoặc 3 người, cần mấy phòng?",
    "Đoàn 15 khách, thuê 3 phòng đơn rồi, cần mấy phòng 3 người nữa?",
    "Thêm 5 khách ở riêng, cần mấy phòng?",
    "Hai khách muốn ở chung một phòng riêng, vậy mấy phòng?",
    "Đoàn 23 khách, mỗi phòng 3 người. Cần mấy phòng và giá bao nhiêu?",
    "Đoàn 23 khách, mỗi phòng 3 người, có khách bị bất tỉnh, cần mấy phòng?",
    "Đoàn 30 khách ở Hải Phòng, mỗi xe điện chở tối đa 7 khách, cần mấy xe?",
])
def test_no_room_guess_for_unsupported_requests(question):
    response = capacity_reply(question, {"guests": 28, "room_guests": 9, "room_limit": 2})
    assert response is None or "phòng" not in response


def test_room_data_kept_separate_from_group_and_transport():
    ride = group_turn("Đoàn 23 khách, mỗi xe điện chở 4 khách. Cần mấy xe?", {"party": {"guests": 26}})
    room = group_turn(BASE, {"party": ride["_party"]})
    assert {k: room["_party"][k] for k in ride["_party"]} == ride["_party"]
    assert "4 bàn" in group_turn("Mỗi bàn 8 khách, đặt mấy bàn?", {"party": room["_party"]})["answer"]
    assert "thiếu 1 chỗ" in group_turn("Thêm 2 khách thì còn đủ không?", {"party": room["_party"]})["answer"]


@pytest.mark.parametrize("limit,expected", [
    ("Khách sạn đề nghị ghép 3 khách mỗi phòng", 16),
    ("Bên lưu trú cho ở nhiều nhất bốn người một phòng", 12),
    ("Nhà nghỉ báo mỗi phòng chỉ được ở hai người", 24),
    ("Lễ tân nói có thể xếp tối đa 5 khách/phòng", 10),
    ("Cơ sở lưu trú quy định một phòng ở không quá 6 người", 8),
    ("Homestay cho ghép 4 người 1 phòng", 12),
])
def test_arrangements_reported_by_lodging_provider(limit, expected):
    q = f"{limit}. Đoàn mình có 47 người, xếp gọn nhất thì cần bao nhiêu phòng?"
    reply = capacity_reply(q)
    assert f"ít nhất {expected} phòng cho 47 khách" in reply


def test_private_rooms_come_from_the_original_group(chat):
    _, user = chat
    _, ask = user("rooms-provider")
    base = ask("Nhà nghỉ đề nghị ghép tối đa 4 khách một phòng. Đoàn tôi có 49 khách, cần thuê mấy phòng?")
    assert "ít nhất 13 phòng" in base["answer"]
    change = ask("Giờ có 5 người trong số đó xin ở phòng đơn. Những khách khác vẫn ở ghép như trước. "
                 "Tính lại giúp mình tổng cộng bao nhiêu phòng?", base["context_token"])
    assert all(s in change["answer"] for s in ("16 phòng cho 49 khách", "5 phòng riêng", "44 khách", "11 phòng"))


@pytest.mark.parametrize("query", [
    "Bây giờ 4 khách trong đoàn xin ở phòng đơn, số còn lại ghép như cũ. Chốt lại tổng mấy phòng?",
    "4 người trong số này muốn mỗi người một phòng, những người khác vẫn ghép như trước. Cần mấy phòng?",
    "Có bốn người trong nhóm đề nghị ở phòng đơn, còn lại vẫn ghép. Tổng số bao nhiêu phòng?",
])
def test_change_only_allocation(query):
    party = {"room_guests": 27, "room_limit": 4}
    answer = capacity_reply(query, party)
    assert "10 phòng cho 27 khách" in answer and "23 khách vào 6 phòng" in answer
    assert "bao nhiêu khách" in capacity_reply(query)


@pytest.mark.parametrize("query", [
    "Nhà nghỉ gợi ý từ 3 tới 4 người một phòng, đoàn 29 khách, cần bao nhiêu phòng?",
    "Bên lưu trú đề nghị ghép 4 khách mỗi phòng, thêm 7 người nữa, xếp gọn nhất cần mấy phòng?",
    "Đoàn 32 khách, bên lưu trú chưa cho ở 4 người một phòng. Chốt mấy phòng?",
    "Bên lưu trú đề nghị ghép 4 người mỗi phòng nhưng còn 2 phòng đôi, 33 khách cần mấy phòng?",
    "Bây giờ 3 khách khác mới nhập đoàn xin ở phòng đơn, chốt lại mấy phòng?",
    "Bây giờ 2 khách trong số đó xin ở chung phòng, còn lại vẫn ở ghép. Tổng mấy phòng?",
    "Bên lưu trú đã đặt ghép cho khách sạn mấy phòng?",
    "Đoàn 47 khách, khách sạn đề nghị ghép hai người một phòng. Cần mấy phòng cho 2 HDV nữa?",
])
def test_ambiguous_provider_terms_have_no_allocation(query):
    party = {"room_guests": 27, "room_limit": 4}
    assert capacity_reply(query, party) is None


def test_uniform_room_type_and_new_mix(chat):
    _, user = chat
    _, ask = user("room-types")
    start = ask("Chỗ nghỉ chỉ có một loại phòng, mỗi phòng tối đa 5 người. Đoàn 62 khách cần đặt mấy phòng cho đủ?")
    assert "13 phòng cho 62 khách" in start["answer"]
    change = ask("Có bốn khách trong số này xin ở riêng, mỗi khách 1 phòng. Số còn lại ghép như ban đầu. "
                 "Tất cả cần mấy phòng?", start["context_token"])
    assert "16 phòng cho 62 khách" in change["answer"] and "58 khách vào 12 phòng" in change["answer"]
    mix = ask("Đoàn 25 người, bên lưu trú có phòng đôi và phòng bốn nhưng chưa nói còn bao nhiêu phòng mỗi loại. "
              "Chốt 7 phòng có đủ không?", change["context_token"])
    assert "từng loại" in mix["answer"] and "62 khách" not in mix["answer"]
    assert "ít nhất" not in mix["answer"] and "?" in mix["answer"]


@pytest.mark.parametrize("q", [
    "Khách sạn chỉ còn 1 hạng phòng, mỗi phòng 3 khách. Mình có 36 người, đặt tất cả mấy phòng?",
    "Nhà nghỉ còn duy nhất một loại phòng. Mỗi phòng 3 người, đoàn 36 khách. Thuê bao nhiêu phòng là đủ?",
])
def test_one_type_describes_capacity_not_inventory(q):
    assert "12 phòng cho 36 khách" in capacity_reply(q)


def test_private_subset_is_not_unknown_inventory():
    q = "Đoàn có 27 khách, 3 khách xin ở phòng đơn, mỗi phòng 4 người. Đặt mấy phòng cho đủ?"
    assert "9 phòng cho 27 khách" in capacity_reply(q)


@pytest.mark.parametrize("q", [
    "Lễ tân chưa báo số phòng trống từng loại. 9 phòng có đủ cho đoàn 22 khách không?",
    "Đoàn 31 người, chỗ nghỉ có phòng 2 người và phòng 4 người, chốt 8 phòng thì đủ không?",
    "Có hai loại phòng nhưng chưa rõ mỗi loại còn mấy phòng. Đặt bao nhiêu phòng cho 29 khách?",
])
def test_mixed_types_require_inventory_and_capacity(q):
    memory = {"room_guests": 23, "room_limit": 4}
    result = capacity_reply(q, memory, memory=memory)
    assert "Chưa thể chốt" in result and "từng loại" in result and "tối đa" in result and "?" in result
    assert "23" not in result and memory == {"room_guests": 23, "room_limit": 4}


@pytest.mark.parametrize("guests,count,first,second,expected", [
    (37,10,"đôi","bốn","từ 9 phòng loại 4 khách"),
    (31,8,"4 người","2 người","từ 8 phòng loại 4 khách"),
    (33,10,"2 người","3 người","thiếu 3"),
    (25,9,"5 khách","3 khách","27 chỗ cho 25 khách"),
    (19,7,"hai","năm","từ 2 phòng loại 5 khách"),
])
def test_two_sizes_conditional_only(guests, count, first, second, expected):
    q = f"Đoàn {guests} người, chỗ nghỉ có phòng {first} và phòng {second}, chốt {count} phòng thì đủ không?"
    reply = capacity_reply(q)
    assert "từng loại" in reply and "Nếu cơ sở xác nhận" in reply and expected in reply
    for qualifier in (" có trẻ em", " cộng thêm 2 người", " có khách muốn ở riêng", " thiếu 1 giường"):
        assert "Nếu cơ sở xác nhận" not in capacity_reply(q + qualifier)


def test_room_minimum_shows_shortfall():
    reply = capacity_reply("Đoàn 53 người, mỗi phòng 4 khách. Mấy phòng là đủ?")
    assert "13 phòng thì có 52 chỗ, thiếu 1 chỗ" in reply
