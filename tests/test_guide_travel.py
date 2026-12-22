"""Exercise bounded field advice, references, follow-up scopes and review rotation."""
from datetime import timedelta
import pytest

from chat_context import contextualize
from guide_reference import continue_reference
from guide_travel import CARDS, GROUPS, START, review_focus, travel_reference
from source_reference_catalog import reference_locator
from tests.test_conversation_issue59 import chat


@pytest.mark.parametrize("key", sorted(CARDS))
def test_travel_brief_and_source_scope(key):
    row = CARDS[key]
    first = travel_reference(row["question"])
    assert first["reference_scope"]["travel_id"] == key
    assert first["guide_sources"] == list(row["sources"])
    assert len(set(row["sources"])) >= 2
    for url in row["sources"]:
        checked = reference_locator(url)
        assert checked and checked[0].startswith("https://") and not checked[2]
    for field in ("explain", "actions", "check"):
        assert row[field] and row[field] in first["answer"]
    ctx = {"reference_scope":first["reference_scope"], "subjects":[row["title"]]}
    for field, q in (("actions","Các bước xử lý?"), ("script","Nói thế nào với khách?"),
                     ("check","Hỏi ai?"), ("explain","Giải thích thêm")):
        query = continue_reference(q, ctx)
        reply = travel_reference(query)
        assert reply and reply["answer"] == row[field]
        assert reply["reference_scope"] == first["reference_scope"]
    assert not continue_reference("Hôm nay có mở cửa không?", ctx)
    assert not continue_reference("Hỏi ai?", dict(ctx, subjects=["khác"]))


@pytest.mark.parametrize("q", [
    "Giá vé xem rối nước hôm nay?", "Khách ăn chay bị dị ứng đậu, làm sao?",
    "Khách vừa ngất khi đi trekking phải làm gì?", "Xe đón đoàn có bị tắc đường không?",
    "Nên khám bệnh gì trước khi tắm khoáng?", "Nên đi ngắm san hô ở Phú Quốc thế nào?",
    "Thăm làng nghề ở Huế cần gì?", "Khách Việt mất hộ chiếu tại Huế cần làm gì?",
    "Khách nước ngoài ở Thái Lan mất hộ chiếu làm sao?", "Xin evisa đi Nhật Bản thế nào?",
    "Miễn thị thực điện tử Việt Nam cho nước nào?", "Còn vé tàu tập thể không?",
    "Khách phàn nàn về giá vé, cần bồi thường bao nhiêu?", "Làm sao đi trekking và chèo kayak?",
    "Làm sao đưa đoàn có trẻ nhỏ đi khi mưa lớn?", "Gợi ý xe lăn giá bao nhiêu?",
    "Khách đi lạc giữa đám đông làm sao?", "Địa chỉ nhận phòng ở đâu?",
    "Đặt phòng giúp đoàn đợi nhận phòng", "Làm thế nào khi khách bị đuối nước lúc ngắm san hô?",
    "Khách đi xe đạp chảy máu phải làm gì?", "Tour du lịch cộng đồng còn chỗ không?",
    "Không muốn đi thăm làng nghề thì làm sao?", "Tắm khoáng trong 30 phút được không?",
    "Đi bảo tàng Chăm có mở cửa thứ mấy?", None, 123,
])
def test_preserve_specific_or_live_requests(q):
    assert not travel_reference(q)


def test_travel_schedule_is_pending_only():
    assert sum(len(rows) for _,rows in GROUPS) == len(CARDS) == 50
    reviews = [review_focus(START + timedelta(days=i)) for i in range(len(CARDS))]
    assert set(r["id"] for r in reviews) == set(CARDS)
    assert all(r["status"] == "PENDING_REVIEW" and not r["publication_authorized"] for r in reviews)
    assert review_focus(START + timedelta(days=len(CARDS))) == reviews[0]
    with pytest.raises(ValueError):
        review_focus(START - timedelta(days=1))


def test_named_food_and_scoped_continuation(chat):
    _,create = chat
    _,ask = create("first")
    _,other = create("second")
    assert contextualize("Giới thiệu món này cho đoàn thế nào?", {})[2]
    assert contextualize("Giới thiệu mì Quảng cho tour này thế nào?", {})[2]
    first = ask(CARDS["localfood"]["question"])
    assert CARDS["localfood"]["actions"] in first["answer"]
    assert first["result"]["data_status"] == "REFERENCE"
    token = first["context_token"]
    q = "Nói thế nào với khách?"
    reply = ask(q, token)
    line = CARDS["localfood"]["script"]
    assert line in reply["answer"]
    assert line not in other(q, token)["answer"]
    assert line not in ask(q, token + "bad")["answer"]
    next_turn = ask("Cần xác nhận với ai?", reply["context_token"])
    assert CARDS["localfood"]["check"] in next_turn["answer"]


@pytest.mark.parametrize("q,expected", [
    ("Đoàn tới sảnh khách sạn mà phòng chưa sẵn sàng, HDV chia việc sao đây?", "hotel"),
    ("Vali không ra, giờ xử lý sao?", "baggage"),
    ("Đoàn có người cao tuổi ở Hội An nên đi đâu?", None),
    ("Phòng chưa xong thì được nhận phòng lúc mấy giờ?", None),
    ("Khách quốc tế bị mất hộ chiếu tại Canada, HDV làm sao?", None),
])
def test_incident_vs_live_and_destination_questions(q, expected):
    result = travel_reference(q)
    assert (result["reference_scope"]["travel_id"] if result else None) == expected
