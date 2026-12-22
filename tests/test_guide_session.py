"""Regression: a guide can start with facts, even before a tour exists."""
from datetime import timedelta

from chat_context import read_context
from guide_source_cycle import START, TOPICS, discovery_plan, site_cards
from tests.test_conversation_issue59 import chat


def test_pre_tour_state_is_bounded_and_private(chat):
    hd, user = chat
    uid, ask = user("early")
    profile = ask("Đoàn có 35 khách, xe 45 chỗ, trong đó 10 khách lớn tuổi.")
    assert "35 khách" in profile["answer"] and not profile["replace_workspace"]
    signed = read_context(hd.app.secret_key,profile["context_token"],uid,1)
    assert signed["party"] == {"guests":35,"seats":45,"older":10}
    assert not signed["journey_id"]
    city = ask("Đà Nẵng",profile["context_token"])
    assert not city["replace_workspace"] and not city["result"].get("days")
    q = "Chia nhóm tối đa 8 người thì cần mấy nhóm?"
    split = ask(q,city["context_token"])
    assert "5 nhóm" in split["answer"] and "7 người" in split["answer"]
    change = ask("Đoàn mới có 29 khách.", split["context_token"])
    signed = read_context(hd.app.secret_key,change["context_token"],uid,1)
    assert signed["party"] == {"guests":29}
    assert "4 nhóm" in ask(q,change["context_token"])["answer"]
    assert "5 nhóm" not in ask(q)["answer"]
    assert "5 nhóm" not in ask(q,split["context_token"]+"x")["answer"]
    _, other = user("different")
    assert "5 nhóm" not in other(q,split["context_token"])["answer"]


def test_tour_embedded_party_and_new_tour_reset(chat):
    hd,user=chat
    uid,ask=user("implicit")
    tour=ask("Lập lịch trình Đà Nẵng – Hội An – Huế 3 ngày cho đoàn 35 khách, trong đó có 10 khách lớn tuổi. Nếu mưa thì làm gì?")
    assert tour["replace_workspace"]
    scope=read_context(hd.app.secret_key,tour["context_token"],uid,1)
    assert scope["party"]=={"guests":35,"older":10}
    split=ask("Mỗi nhóm tối đa 6 người, cần bao nhiêu nhóm?",tour["context_token"])
    assert "6 nhóm" in split["answer"]
    fresh=ask("Ngày 1: Hà Nội. Ngày 2: Quảng Ninh.",split["context_token"])
    assert "party" not in read_context(hd.app.secret_key,fresh["context_token"],uid,1)


def test_day_change_is_a_proposal_only(chat):
    _,user=chat
    _,ask=user("stop")
    tour=ask("Ngày 1: Đà Nẵng – Hội An. Ngày 2: Hội An – Huế. Ngày 3: Huế – Đà Nẵng.")
    proposal=ask("Cho thêm điểm dừng Lăng Cô vào ngày 2, giữ nguyên những ngày khác.",tour["context_token"])
    assert all(s in proposal["answer"] for s in ["Ngày 2","Lăng Cô","Chưa lưu"])
    assert not proposal["replace_workspace"]
    assert "không có" in ask("Thêm điểm dừng Lăng Cô vào ngày 9",tour["context_token"])["answer"]


def test_source_rotation():
    first = discovery_plan(START)
    assert [r["province"] for r in first] == ["Hà Nội","Quảng Ninh","Quảng Trị","Hồ Chí Minh"]
    plan = [task for n in range(68) for task in discovery_plan(START+timedelta(days=n))]
    assert len(plan)==len(set((r["scope"],r["topic"]) for r in plan))==34*len(TOPICS)
    assert len({r["scope"] for r in plan[:36]}) == 34
    assert all(not r["publication_authorized"] and r["government_directory"].startswith("https://chinhphu.vn/") for r in plan)
    assert set(row[0].removeprefix("TP. ") for row in site_cards().values())=={row["province"] for row in first}


def test_single_day_clocks_are_not_an_implicit_saved_tour(chat):
    _, user = chat
    _, ask = user("hours")
    response = ask("Đoàn ở Huế sắp như vậy được không?\n09h15–10h25 xem triển lãm\n10h05–11h15 nghe giới thiệu")
    assert "10:05–10:25" in response["answer"] and "20 phút" in response["answer"]
    assert not response["replace_workspace"]
    from guide_session import time_window_check
    assert time_window_check("08h00–09h00 đi bộ\n09h00–09h30 nghỉ") is None
    assert time_window_check("08h00–09h00 đi bộ\nHoặc\n08h15–09h00 đi xe") is None
    assert time_window_check("Ngày 1: Huế\n08h00–09h00 đi bộ\nNgày 2: Hội An\n08h15–09h00 đi xe") is None


def test_scoped_guide_retrieval_and_short_transfer(chat):
    _, user = chat
    _, ask = user("lotusguide")
    province = ask("Giới thiệu tỉnh Đồng Tháp")
    food = ask("Ở đó có món nào từ sen để giới thiệu không?", province["context_token"])
    assert "Ngó sen" in food["answer"], food["answer"]
    assert "đá vôi" in ask("Khách trên xe hỏi hang Đầu Gỗ hình thành như thế nào?")["answer"]
    window = ask("Đưa đoàn qua Huế, tôi chỉ có một tiếng rưỡi, nên đi đâu gần ga?")
    assert "90 phút" in window["answer"] and "quay lại" in window["answer"]


def test_scoped_retrieval_abstains():
    from guide_retrieval import retrieve
    from guide_vietnam import SITES
    for q in ("Giá món sen ở Đồng Tháp?", "Dị ứng món sen ở Đồng Tháp",
              "Thời tiết tại Hang Đầu Gỗ", "Lúc nào Cầu Rồng phun lửa?",
              "Hang Đầu Gỗ và Chùa Cầu hình thành như thế nào?", "Món sen ở Huế",
              "Nhà hàng nào ở Đồng Tháp không bán món sen?", "Đồng Tháp trồng sen từ bao giờ?"):
        assert retrieve(q, SITES) is None


def test_vehicle_arithmetic_is_bound_to_signed_chat(chat):
    hd, user = chat
    uid, ask = user("seats")
    first = ask("Đoàn có 67 khách và 3 hướng dẫn viên cùng đi xe điện, mỗi xe chở được 8 người chưa tính tài xế. Cần tối thiểu mấy xe vậy?")
    assert "9 xe điện" in first["answer"] and "70 người" in first["answer"]
    token = first["context_token"]
    assert read_context(hd.app.secret_key, token, uid, 1)["party"] == {
        "ride_unit": "xe điện", "ride_guests": 67, "ride_limit": 8, "ride_guides": 3}
    change = "Có thêm 4 khách nhập đoàn nữa thì số xe vừa tính còn đủ không?"
    answer = ask(change, token)
    assert "74 người" in answer["answer"] and "thiếu 2 chỗ" in answer["answer"] and "10 xe" in answer["answer"]
    assert "74 người" not in ask(change, token+"x")["answer"]
    _, other = user("otherseats")
    assert "74 người" not in other(change, token)["answer"]
    fresh = ask("Ngày 1: Huế. Ngày 2: Hội An.", token)
    assert not read_context(hd.app.secret_key, fresh["context_token"], uid, 1).get("party")


def test_vehicle_delta_limits_and_hypotheticals():
    from guide_session import group_turn
    from guide_capacity import capacity_reply
    first = group_turn("Đoàn 21 khách và 2 HDV cùng đi xe trung chuyển, mỗi xe chở 6 khách. Cần mấy xe?", {})
    state = {"party": first["_party"]}
    assert "4 xe trung chuyển" in first["answer"]
    trial = group_turn("Nếu thêm 3 khách thì còn đủ chỗ không?", state)
    assert "thiếu 2 chỗ" in trial["answer"] and trial["_party"] == state["party"]
    actual = group_turn("Thêm 1 khách thì còn đủ không?", state)
    assert "vừa đủ chỗ" in actual["answer"] and actual["_party"]["ride_guests"] == 22
    assert "ride_limit" not in group_turn("Đoàn mới có 31 khách", state)["_party"]
    for q in ("Thêm 1 khách không đi thì sao?", "Bớt 55 khách thì sao?", "Thêm 4 khách thì xuồng còn đủ không?",
              "Thêm 4 khách và 3 người nữa thì còn đủ không?", "Thêm 4 khách thì còn đủ không nếu có 2 xe?"):
        assert capacity_reply(q, state["party"]) is None


def test_saved_tour_retains_ride_delta_until_profile_change(chat):
    hd, user = chat
    uid, ask = user("tourride")
    tour = ask("Ngày 1: Hà Nội. Ngày 2: Quảng Ninh.")
    seats = ask("Đoàn 27 khách và 2 HDV cùng đi xe điện, mỗi xe chở 6 người. Cần mấy xe?", tour["context_token"])
    assert "5 xe điện" in seats["answer"]
    change = ask("Thêm 2 khách thì còn đủ không?", seats["context_token"])
    assert "thiếu 1 chỗ" in change["answer"] and "6 xe điện" in change["answer"]
    assert not seats["replace_workspace"] and not change["replace_workspace"]
    updated = ask("Đoàn có 17 khách", change["context_token"])
    assert read_context(hd.app.secret_key, updated["context_token"], uid, 1)["party"] == {"guests": 17}
