"""Single-subject, sourced introductions and guarded heritage interpretation."""
import unicodedata

import pytest

from guide_heritage import heritage_reference, heritage_reply
from guide_reference import continue_reference
from tests.test_conversation_issue59 import chat


@pytest.mark.parametrize("question,words", [
    ("Cho mình lời giới thiệu thật ngắn về vịnh Hạ Long để nói với đoàn trên xe nhé.",
     ("quý khách", "Vịnh Hạ Long", "đá vôi", "biển")),
    ("Sap toi vinh Ha Long roi, nen mo loi the nao voi khach?", ("đá vôi", "biển")),
    ("Khách hỏi vì sao ở Bắc Ninh người ta hay nhắc đến liền anh, liền chị. Mình giải thích thế nào cho dễ hiểu?",
     ("Quan họ", "liền anh", "nam", "liền chị", "nữ", "đối đáp")),
    ("Trong dân ca Quan họ, liền chị và liền anh là ai?", ("nữ", "nam", "đối đáp")),
    ("Trước khi tới Hạ Long, mình nên kể gì cho cả đoàn tò mò về cảnh vịnh?", ("quý khách", "đá vôi", "biển")),
    ("Còn vài phút nữa là đến vịnh Hạ Long, nói gì để gợi trí tò mò cho du khách?", ("quý khách", "biển")),
    ("Sắp đến Bắc Ninh, nói cho đoàn nghe liền anh và liền chị hát với nhau thế nào?", ("quý khách", "đối đáp")),
    ("Các em học sinh hỏi về cách hát đối đáp của liền chị và liền anh vùng Kinh Bắc.", ("các em", "đối đáp", "nữ")),
    ("Nhờ giải thích liền anh, liền chị nghĩa là gì trong dân ca Quan họ.", ("nam", "nữ", "đối đáp")),
    ("Thế nào là xòe vòng của người Thái?", ("vòng", "nắm tay", "Tây Bắc")),
    ("Mời bạn kể về ca trù cho đoàn.", ("phách", "đàn đáy", "trống chầu")),
    ("Hát Ví, Giặm gắn với đời sống lao động thế nào?", ("Nghệ An", "Hà Tĩnh", "chèo thuyền")),
    ("Ngày xưa Nhã nhạc cung đình Huế thường được chơi vào những dịp nào?", ("lên ngôi", "triều đình")),
    ("Làm gốm Chăm có gì đặc biệt?", ("đi quanh", "bàn xoay")),
    ("Đờn ca tài tử Nam Bộ có gì độc đáo?", ("ứng tác", "giai điệu")),
])
def test_narration_and_documented_facets(question, words):
    reply = heritage_reference(unicodedata.normalize("NFD", question))
    assert reply and reply["answer"] == heritage_reply(question)
    assert all(word.lower() in reply["answer"].lower() for word in words)
    assert reply["guide_sources"][0].startswith("https://")
    assert "VERIFIED" not in reply.values()


@pytest.mark.parametrize("name", [
    "Vịnh Hạ Long", "Dân ca Quan họ Bắc Ninh", "Xòe Thái", "Ca trù",
    "Ví, Giặm Nghệ Tĩnh", "Nhã nhạc cung đình Huế", "Gốm Chăm", "Đờn ca tài tử Nam Bộ",
])
def test_scoped_rewrite_preserves_subject_and_sources(name):
    initial = heritage_reference("Giới thiệu " + name)
    scope = initial["reference_scope"]
    context = {"reference_scope": scope, "subjects": [scope["name"]]}
    for edit, word in (("Viết thành bài thuyết minh trên xe", "quý khách"),
                       ("Kể lại cho học sinh", "các em"), ("Câu hỏi cho khách", "?"),
                       ("Rút gọn lại", "")):
        rewritten = continue_reference(edit, context)
        result = heritage_reference(rewritten)
        assert result and result["guide_sources"] == initial["guide_sources"], rewritten
        assert word in result["answer"].lower()
        if edit == "Rút gọn lại":
            assert len(result["answer"]) < len(initial["answer"])


@pytest.mark.parametrize("message", [
    None, False, [], "n" * 500, "Giới thiệu Hạ Long", "Cho mình hỏi chuyện liền anh?",
    "Thuyết minh vịnh Hạ Long, hôm nay có bão không?", "Vịnh Hạ Long giá vé bao nhiêu?",
    "Trên xe có khách bị ngất khi đến vịnh Hạ Long, nói gì?", "Đường tới vịnh Hạ Long?",
    "Giới thiệu về vịnh Hạ Long và Đà Nẵng.", "Giới thiệu hát ca trù và quan họ cho đoàn",
    "Vì sao vịnh Hạ Long có tên gọi như vậy?", "Vịnh Hạ Long có bao nhiêu đảo?",
    "Còn vài phút nữa mới đến Hạ Long, nên nói gì cho đoàn?", "Giới thiệu Hạ Long và cảnh vịnh Lan Hạ.",
    "Trước khi đến Hạ Long, nói cho đoàn biết thời tiết trên mặt vịnh.", "Liền anh hát với ai tối nay?",
    "Vịnh Hạ Long có gì đặc biệt về lịch sử?", "Liền anh liền chị hát bài nào?",
    "Liền anh và liền chị có cưới nhau được không?", "Giới thiệu đờn ca tài tử bằng tiếng Anh",
    "Gốm Chăm bán ở đâu?", "Lịch diễn ca trù", "Nhã nhạc mấy giờ biểu diễn?",
    "Giới thiệu vé Nhã nhạc Huế", "Cho hỏi vé vịnh Hạ Long", "Giới thiệu Quan họ ở Huế",
    "Giới thiệu Xòe Thái và giúp tôi tìm khách sạn", "Đờn ca tài tử chính thức được ghi danh năm nào?",
])
def test_uncovered_facets_and_current_or_mixed_questions_fall_through(message):
    assert heritage_reply(message) is None


def test_signed_chat_keeps_only_the_selected_heritage_then_routes_live_requests(chat):
    _, user = chat
    _, post = user("heritage-rewrite")
    first = post("Cho mình lời giới thiệu thật ngắn về vịnh Hạ Long để nói với đoàn trên xe nhé.")
    assert "quý khách" in first["answer"] and "đá vôi" in first["answer"] and "biển" in first["answer"]
    second = post("Khách hỏi vì sao ở Bắc Ninh người ta hay nhắc đến liền anh, liền chị. Mình giải thích thế nào cho dễ hiểu?",
                  first["context_token"])
    assert "Quan họ" in second["answer"] and "đối đáp" in second["answer"]
    spoken = post("Viết thành bài thuyết minh trên xe", second["context_token"])
    assert spoken["result"]["data_status"] == "REFERENCE"
    assert "quý khách" in spoken["answer"] and "liền chị" in spoken["answer"]
    assert "Hạ Long" not in spoken["answer"]
    _, other = user("heritage-isolation")
    assert "Quan họ" not in other("Rút gọn lại", spoken["context_token"])["answer"]
    for request, intent in (("Cho mình hỏi giá vé vịnh Hạ Long hôm nay?", "PRICE"),
                            ("Vịnh Hạ Long có bão hôm nay không?", "WEATHER")):
        reply = post(request, first["context_token"])
        assert reply["result"]["intent"] == intent
        assert "đá vôi" not in reply["answer"]


@pytest.mark.parametrize("request_text,expected", [
    ("Vì sao những đảo đá vôi ở vịnh Hạ Long nhô lên giữa biển?", ("biển", "núi", "mặt nước")),
    ("Vịnh Hạ Long, giải thích ngắn gọn vì sao chân đảo bị lõm vào?", ("sóng", "bào mòn")),
    ("Liền anh và liền chị Quan họ đối đáp ra sao, câu hát có khác lời không?", ("giai điệu", "đổi lời")),
    ("Qua Sơn La, giới thiệu với khách điệu xòe vòng có ý nghĩa gì với cộng đồng?", ("quý khách", "nắm tay", "thuận hòa")),
    ("Đến Điện Biên, kể với đoàn về vòng xòe của người Thái nhé.", ("quý khách", "vòng", "nắm tay")),
    ("Ở Lai Châu, mình muốn giới thiệu về xòe Thái cho du khách mới đến lần đầu.", ("quý khách", "nắm tay")),
    ("Trong ca trù người gõ phách là ai?", ("đào nương", "phách")),
    ("Nghe ca trù, ai vừa hát vừa gõ phách?", ("đào nương", "phách")),
    ("Lần đầu nghe ca trù, ngoài tiếng hát còn có những nhạc cụ gì đi kèm?", ("phách", "đàn đáy", "trống chầu")),
    ("Dân ca Ví Giặm ở Hà Tĩnh thường được hát khi làm những công việc gì?", ("chèo thuyền", "làm nón")),
    ("Giải thích cho các em hát Ví và Giặm có cần nhạc cụ đệm không?", ("các em", "chẳng cần nhạc cụ đệm")),
    ("Nhã nhạc Huế thời Nguyễn được tấu lên trong những lễ nào?", ("lên ngôi", "triều đình")),
    ("Nhã nhạc xưa kia hay được dùng vào dịp gì trong cung đình?", ("lên ngôi", "triều đình")),
    ("Người Chăm nặn gốm bằng cách nào mà không cần bàn xoay?", ("đi quanh", "tay", "bàn xoay")),
    ("Kể cho khách nghe cách tạo dáng bình gốm Chăm bằng tay.", ("nắn", "đi quanh")),
    ("Đờn ca tài tử, vì sao cùng một bản mà hai người chơi lại nhấn nhá khác nhau?", ("ứng tác", "giai điệu")),
    ("Thuyết minh ngắn cho khách về cách ứng tác trong đờn ca tài tử ở miền Tây.", ("ứng tác", "nhịp điệu")),
])
def test_conversation_about_specific_features(request_text, expected):
    answer = heritage_reply(request_text)
    assert answer and all(word in answer.lower() for word in expected)


@pytest.mark.parametrize("request_text", [
    "Kể những bài hát dân ca Quan họ Bắc Ninh.", "Đờn ca tài tử, kể những bản đờn cho cả đoàn.",
    "Thế nào là nhà nhạc?", "Giải thích vì giảm nhạc đệm.",
    "Ở Sơn La có mưa không, còn đi xem xòe Thái được chứ?", "Ở Huế, xòe Thái có gì hay?",
    "Ai biểu diễn trong đêm ca trù tại đây?", "Ca trù ai sáng tác?",
    "Mình có cần mua vé nghe ca trù không?", "Người Chăm nặn gốm ở làng nào?",
    "Vì sao gọi là vịnh Hạ Long?", "Ai phát hiện ra những đảo đá vôi ở vịnh Hạ Long?",
    "Bình gốm Chăm dùng đựng nước được không?", "Liền anh liền chị có phải là người nhà không?",
    "Giải thích cách đặt lịch nghe Nhã nhạc.", "Xem Xòe Thái ở Sơn La lúc nào?",
    "Đờn ca tài tử cùng với ca trù có gì khác nhau?", "Có phải cứ đến Nghệ An là có người hát Ví Giặm không?",
])
def test_facet_terms_do_not_grant_new_authority(request_text):
    assert heritage_reference(request_text) is None


@pytest.mark.parametrize("topic,detail", [
    ("vịnh Hạ Long", "đá vôi"), ("dân ca Quan họ", "đối đáp"),
    ("điệu xòe vòng", "nắm tay"), ("ca trù", "đàn đáy"),
    ("Ví Giặm", "chèo thuyền"), ("Nhã nhạc Huế", "triều đình"),
    ("gốm Chăm", "bàn xoay"), ("đờn ca tài tử", "ứng tác"),
])
def test_guest_language_does_not_drop_other_clauses(topic,detail):
    lead = f"Nếu khách mới nghe đến {topic} lần đầu, mình nên mô tả ra sao cho họ dễ hiểu"
    assert detail in heritage_reply(lead + " nhé?")
    assert heritage_reply(lead + " và tối nay đi xem mấy giờ?") is None


def test_dance_gestures_and_distinct_music_roles():
    dance = heritage_reply("Khách lần đầu nghe đến xòe vòng, tả ngắn gọn động tác và ý nghĩa cho họ thế nào?")
    assert "nắm tay" in dance and "bước" in dance and "thuận hòa" in dance
    music = heritage_reply("Buổi hát ca trù, bảo khách chú ý ai gõ phách và ai đệm đàn đáy?")
    assert "đào nương vừa hát vừa gõ phách" in music and "Kép đàn" in music and "đệm" in music
    assert "trống chầu" in music
    assert heritage_reply("Trong một buổi ca trù, khách hỏi tiền thuê người đệm đàn đáy?") is None
