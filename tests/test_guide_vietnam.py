"""Field checks on catalogue coverage, narrow site questions and scope."""
import pytest

from guide_vietnam import reference, SITES
from guide_source_cycle import site_cards
from province_data import PROVINCES_CURRENT
from guide_reference import continue_reference
from tests.test_conversation_issue59 import chat


@pytest.mark.parametrize("row", PROVINCES_CURRENT, ids=lambda row: row["code"])
def test_current_province_guest_introduction(row):
    answer = reference("Giới thiệu " + row["name"])
    assert answer and answer["subjects"][0]["name"] in answer["answer"]
    assert answer["guide_sources"] and "VERIFIED" not in answer.values()
    assert any(word in answer["answer"] for word in ("điểm", "Phố cổ", "ẩm thực", "sông"))
    spoken = reference(answer["guide_choices"][0])
    assert spoken and "quý khách" in spoken["answer"].lower()


@pytest.mark.parametrize("name", sorted(set(SITES) | set(site_cards())))
def test_site_and_followup(name):
    reply = reference("Giới thiệu " + name)
    assert reply["guide_sources"][0].startswith("https://")
    message = continue_reference("Viết thành bài thuyết minh trên xe", {
        "reference_scope": reply["reference_scope"], "subjects":[name]})
    assert name in message
    assert "quý khách" in reference(message)["answer"].lower()


@pytest.mark.parametrize("question", [
    "Tràng An ngày mai có thuyền không?", "Hội An với Đà Nẵng 3 ngày",
    "Chùa Cầu thờ ai?", "Giá vé Chùa Cầu", "Xe 45 chỗ vào chùa Cầu được không?",
    "Lịch phun lửa Cầu Rồng", "Thời tiết Cao Bằng", "Thanh Hóa 2 ngày",
    "Lịch sử Thanh Hóa năm 1975", "Thành phố Thanh Hóa", "Hồ Chí Minh",
    "Đoàn có người dị ứng, nên ăn gì ở Đà Nẵng?", "Cầu Rồng lúc mấy giờ?",
    "Vé Tràng An bao nhiêu?", "Cần giám sát đoàn trẻ em ở Tràng An như thế nào?"
])
def test_leave_other_intents_to_specialists(question):
    assert reference(question) is None


def test_ambiguous_hubs_not_reassigned():
    assert "Mỹ Sơn" not in reference("Tỉnh Quảng Ngãi")["answer"]
    assert "Phong Nha" not in reference("Thành phố Huế")["answer"]
    assert "Yên Tử," not in reference("Thành phố Bắc Ninh")["answer"].replace("Tây Yên Tử", "Tây")


@pytest.mark.parametrize("question, expected", [
    ("Vì sao gọi là Cầu Rồng ở Đà Nẵng?", ["con rồng", "sông Hàn"]),
    ("Giới thiệu ngắn về chợ nổi Cái Răng cho đoàn khách lần đầu đến miền Tây.", ["Cần Thơ", "cây bẹo"]),
    ("Tràng An thuộc tỉnh nào và khách thường đi tham quan bằng phương tiện gì?", ["Ninh Bình", "thuyền"]),
    ("Nên kể cho khách điều gì đặc biệt về Chùa Cầu ở Hội An?", ["Nhật Bản", "phần chùa"]),
    ("Kể tên ba đặc sản Đà Nẵng để tôi giới thiệu cho đoàn.", ["mì Quảng", "bánh tráng", "bún chả cá"]),
    ("Giới thiệu vài nét về văn hóa Thanh Hóa", ["Tứ Trụ"]),
    ("Ẩm thực Hội An có gì nổi bật?", ["cao lầu","cơm gà"]),
])
def test_specific_topic_in_conversation(chat, question, expected):
    _, user = chat
    _, post = user("references")
    result = post(question)
    assert all(word.casefold() in result["answer"].casefold() for word in expected), result["answer"]
    if "Tràng An" in question:
        assert result["result"]["data_status"] == "VERIFIED"
        assert "Tham khảo" in result["answer"]
    else:
        assert result["result"]["data_status"] == "REFERENCE"


def test_narrative_followup_not_across_accounts(chat):
    _, user = chat
    _, post = user("first")
    result = post("Giới thiệu vài nét về văn hóa Thanh Hóa")
    edit = "Chuyển nội dung này thành lời nói tại điểm, xưng hô với khách giúp tôi."
    followup = post(edit, result["context_token"])
    assert "Tứ Trụ" in followup["answer"] and "quý khách" in followup["answer"]
    _, other = user("second")
    assert "Tứ Trụ" not in other(edit, result["context_token"])["answer"]


def test_catalog_introductions_through_signed_chat(chat):
    _, user = chat
    _, post = user("national-coverage")
    for province in PROVINCES_CURRENT:
        title = province["name"]
        reply = post("Giới thiệu " + title)
        assert reply["result"]["data_status"] == "REFERENCE", title
        assert reply["result"]["subjects"][0]["name"] in reply["answer"], title
    for site in sorted(set(SITES) | set(site_cards())):
        reply = post("Giới thiệu " + site)
        assert reply["result"]["data_status"] == "REFERENCE", site
        followup = post("Viết thành bài thuyết minh trên xe", reply["context_token"])
        assert site in followup["answer"] and "quý khách" in followup["answer"], site


@pytest.mark.parametrize("question,words", [
    ("Thuyết minh về Dinh Độc Lập cho đoàn lần đầu tới Sài Gòn.", ["Ngô Viết Thụ", "đốt trúc"]),
    ("Tôi dẫn đoàn tới Huế, khách muốn thử bữa sáng dân dã, nhắc giúp vài món.", ["bún bò", "cơm hến"]),
    ("Ở Hà Nội ăn sáng món gì?", ["phở", "bánh cuốn"]),
])
def test_descriptions_and_breakfast(chat, question, words):
    _, user = chat
    _, post = user("descriptions")
    result = post(question)
    assert all(w in result["answer"] for w in words), result["answer"]


@pytest.mark.parametrize("intro, edit, words", [
    ("Giới thiệu ngắn về Văn Miếu – Quốc Tử Giám ở Hà Nội.",
     "Kể lại sao cho mấy bé tiểu học hiểu, cuối đoạn hỏi các bé một câu nhé.", ["Các em", "82", "?"]),
    ("Giới thiệu Phong Nha – Kẻ Bàng",
     "Nói lại ngắn gọn như lúc tôi đang cầm micro ấy.", ["quý khách", "Phong Nha", "đá vôi"]),
    ("Cần Thơ có những điểm tham quan nào?",
     "Chọn một điểm trong số đó, gợi ý một câu để tôi hỏi khách trên xe.", ["Cái Răng", "quý khách", "?"]),
])
def test_audience_scoped_edits(chat, intro, edit, words):
    _, user = chat
    _, post = user("audience")
    first = post(intro)
    follow = post(edit, first["context_token"])
    assert all(w in follow["answer"] for w in words), (first["answer"], follow["answer"])
    _, other = user("other")
    assert not all(w in other(edit, first["context_token"])["answer"] for w in words)


@pytest.mark.parametrize("request_text", [
    "Ở Huế ăn sáng giá bao nhiêu?", "Ở Hà Nội ăn sáng không gluten", "Giờ mở cửa Dinh Độc Lập",
    "Giá vé Văn Miếu – Quốc Tử Giám cho học sinh", "Bữa sáng ở Huế có hợp với khách dị ứng không?",
])
def test_do_not_replace_live_or_specialist_requests(request_text):
    assert reference(request_text) is None


@pytest.mark.parametrize("question,words", [
    ("Giới thiệu đôi nét về Cao Bằng cho khách lần đầu ghé chơi nhé.", ["Đông Bắc","Bản Giốc"]),
    ("Kể ngắn gọn giúp mình vì sao có tên gọi Dinh Độc Lập ở Sài Gòn.", ["Norodom","chưa nêu lý do"]),
    ("Vì sao gọi là Dinh Độc Lập?", ["Norodom", "Ngô Đình Diệm"]),
    ("Ở Cần Thơ, món bánh cống có gì bên trong, ăn kèm với gì ngon?", ["rau sống","bột gạo","tôm"]),
    ("Bánh cống Cần Thơ làm từ gì và ăn kèm với gì?", ["đậu xanh","nước mắm"]),
])
def test_local_details_for_first_visits(chat,question,words):
    _, user = chat
    _, post = user("details")
    reply = post(question)
    assert all(w in reply["answer"] for w in words), reply["answer"]
    assert all(s.startswith("https://") for s in reference(question)["guide_sources"])


def test_first_time_audience_across_provinces():
    for row in PROVINCES_CURRENT:
        assert reference(f"Giới thiệu vài nét về {row['name']} cho đoàn lần đầu ghé thăm nhé.")
    assert not reference("Bánh cống Cần Thơ có an toàn cho khách dị ứng tôm?")
    assert not reference("Giá vé Dinh Độc Lập cho đoàn lần đầu ghé thăm?")
