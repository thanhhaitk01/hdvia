"""Check the actual 34-province catalogue, not a count of loaded files."""
import pytest
from guide_region import STORIES, regional_reference
from guide_reference import continue_reference
from guide_vietnam import reference
from province_data import PROVINCES_CURRENT
from tests.test_conversation_issue59 import chat


def test_province_coverage_and_independent_sources():
    assert len(PROVINCES_CURRENT) == len(STORIES) == 34
    assert len({row.source for row in STORIES.values()}) == len(STORIES)
    for note in STORIES.values():
        assert note.source.startswith("https://") and note.source.split("/")[2].endswith(".gov.vn")
        assert note.anchor.lower() in note.story.lower()
        assert len(note.story) > 75 and note.prompt


@pytest.mark.parametrize("province", PROVINCES_CURRENT, ids=lambda p: p["code"])
def test_region_paths(province):
    area = province["name"]
    assert reference("Văn hóa của " + area)
    for template in ("Kể một câu chuyện văn hóa ở {} cho đoàn trên xe nhé.",
                     "Tới {}, có nét văn hóa nào thú vị để kể cho khách?",
                     "Văn hoá {} có gì đặc sắc?"):
        data = regional_reference(template.format(area))
        assert data, area
        name = data["reference_scope"]["name"]
        note = STORIES[name]
        assert note.source in data["guide_sources"] and note.anchor.lower() in data["answer"].lower()
        assert name in data["answer"] and "VERIFIED" not in data.values()
        context = {"subjects":[name], "reference_scope":data["reference_scope"]}
        for msg in ("Câu hỏi cho khách", "Rút gọn lại", "Kể lại cho học sinh"):
            edit = continue_reference(msg, context)
            edited = reference(edit)
            assert edited and note.source in edited["guide_sources"], edit
            if msg.startswith("Câu"):
                assert note.prompt in edited["answer"]
            elif msg.startswith("Rút"):
                assert len(edited["answer"]) < len(data["answer"])
            else:
                assert "Các em" in edited["answer"]


@pytest.mark.parametrize("question", [
    "Có vé văn hóa ở Huế không?", "Giới thiệu nét văn hóa Lào Cai và Lai Châu",
    "Chi phí cho đoàn thăm khu văn hóa Lạng Sơn", "Giới thiệu văn hóa Gia Lai bằng tiếng Anh",
    "Đường tới làng văn hóa Điện Biên có sạt lở không?", "Văn hóa của Ninh Bình và lịch sử Cố đô Hoa Lư",
    "Văn hóa người Chăm ở Tây Ninh", "Xin giá vé tham quan văn hóa ở Lâm Đồng",
    "Lịch hội ở Quảng Trị cuối tuần này", "Văn hóa ẩm thực của Bắc Ninh", "Hồ Chí Minh là ai?",
    "Kể chuyện văn hoá mừng năm mới ở Hà Nội", "Hãy so sánh văn hóa Huế với Sài Gòn.",
    "Câu chuyện văn hóa ở một nơi gần Huế", "Kể chuyện ở Bắc Ninh về một liền anh", None, 123,
])
def test_preserve_specific_subject_and_live_questions(question):
    assert not regional_reference(question)


def test_signed_cultural_edit_and_no_cross_account_carryover(chat):
    _, user = chat
    _, post = user("regional")
    lead = post("Kể một câu chuyện văn hóa ở Đồng Tháp cho khách trên xe.")
    assert "Sa Đéc" in lead["answer"] and not lead["replace_workspace"]
    assert "quý khách" in lead["answer"]
    edit = "Kể lại cho học sinh"
    revised = post(edit, lead["context_token"])
    assert "Sa Đéc" in revised["answer"] and "Các em" in revised["answer"]
    _, other = user("regional-other")
    assert "Sa Đéc" not in other(edit, lead["context_token"])["answer"]
    assert "Sa Đéc" not in post("Giá vé Đại Nội hôm nay?", lead["context_token"])["answer"]


def test_named_local_topics_are_reusable_without_a_province_prefix():
    from guide_region import TITLES
    assert set(TITLES) == set(STORIES)
    for name, title in TITLES.items():
        response = regional_reference(f"Kể ngắn cho đoàn về {title}")
        assert response and STORIES[name].source in response["guide_sources"], title
        assert not regional_reference(f"Giá vé {title} hôm nay là bao nhiêu?")
        assert not regional_reference(f"Lịch tổ chức {title} năm nay ra sao?")
    assert not regional_reference("Kể chuyện làng hoa Sa Đéc ở Cà Mau")
    assert not regional_reference("Xe 45 chỗ vào làng rèn Phúc Sen được không?")
    assert not regional_reference("Kể chuyện đúc đồng Trà Đông và làng hoa Sa Đéc")


def test_named_topic_on_the_road(chat):
    _, make = chat
    _, post = make("specific-region")
    for title, word in [("nghề gác kèo ong", "tràm"), ("làng rèn Phúc Sen", "Nùng An"),
                        ("tranh Đông Hồ", "ván gỗ"), ("làng hoa Sa Đéc", "mặt nước")]:
        first = post(f"Kể về {title} cho đoàn trên xe nhé")
        assert first["result"]["data_status"] == "REFERENCE", first["answer"]
        assert word in first["answer"], first["answer"]
        assert word in post("Kể lại cho học sinh", first["context_token"])["answer"]


@pytest.mark.parametrize("frame", [
    "Xe mình sắp vào {}. Gợi cho mình một đoạn ngắn kể với khách về một nét văn hóa ở đây nhé.",
    "Còn ít phút trước khi đón đoàn ở {0}, giúp mình giới thiệu ngắn một nét văn hóa {0} cho khách nghe với.",
    "Mình muốn mở đầu buổi tham quan {} bằng vài câu về văn hóa địa phương. Chọn một nét rồi kể cho cả đoàn nghe được không?",
    "Gợi ý một nét văn hóa dễ kể cho khách lần đầu đến {}. Nói gọn thôi nhé!",
])
def test_road_context_keeps_single_province_focus(frame):
    for name in STORIES:
        r = regional_reference(frame.format(name))
        assert r and r["reference_scope"]["name"] == name, name
        assert "quý khách" in r["answer"]


def test_broader_region_does_not_replace_or_contradict_province():
    phrase = "Ở {} có nét văn hoá nào dễ kể cho đoàn lần đầu lên Tây Bắc không? Nói gọn thôi nha."
    assert "Hết Chá" in regional_reference(phrase.format("Sơn La"))["answer"]
    assert not regional_reference(phrase.format("Cần Thơ"))
    assert not regional_reference("Lúc đón đoàn ở Huế, giới thiệu một nét văn hóa Đà Nẵng.")


def test_exact_story_titles_without_a_request_verb():
    from guide_region import TITLES
    for name, title in TITLES.items():
        for phrase in (title, title + " là gì?"):
            data = regional_reference(phrase)
            assert data and data["subjects"][0]["name"] == name, phrase
            assert data["guide_sources"] == [STORIES[name].source]


@pytest.mark.parametrize("phrase", [
    "Hát Xoan Phú Thọ", "Hat Xoan Phu Tho", "Hát Xoan là gì?", "Hát Xoan ở Phú Thọ",
])
def test_short_xoan_question_uses_local_story_without_claiming_verification(chat, phrase):
    _, user = chat
    _, post = user("short-xoan")
    result = post(phrase)
    assert "hát cửa đình" in result["answer"]
    assert result["answer_basis"]["data_status"] == "REFERENCE"
    assert not result["answer_basis"].get("verified_sources")


@pytest.mark.parametrize("phrase", [
    "Hát Xoan ở Huế", "Hát Xoan Phú Thọ năm nay diễn ngày nào?",
    "Hát Xoan Phú Thọ và tranh Đông Hồ", "Hát Xoan có mấy chặng?",
    "Hát Xoan Phú Thọ có bao nhiêu phường Xoan?", "Giá vé hát Xoan Phú Thọ",
])
def test_short_story_never_replaces_a_specific_or_conflicting_request(phrase):
    assert regional_reference(phrase) is None
