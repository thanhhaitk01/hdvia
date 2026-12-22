from guide_intent import natural_reference, official_visit_check
from province_data import PROVINCES_CURRENT
from tests.test_conversation_issue59 import chat


def test_flexible_speech_across_provinces():
    for province in PROVINCES_CURRENT:
        for frame in ("Tới {}, giới thiệu cho cả đoàn trên xe nhé",
                      "Sắp đến {} rồi, mình nên giới thiệu vài nét gì về vùng đất này trên xe?"):
            reply = natural_reference(frame.format(province["name"]))
            assert reply and "quý khách" in reply["answer"].lower(), province["name"]
            assert reply["guide_sources"] and "VERIFIED" not in reply.values()


def test_topic_does_not_grant_operational_authority():
    for message in ("Sắp tới Huế có ai bị thương trên xe, nên nói gì?", "Đến Gia Lai giá vé bao nhiêu?",
                    "Ở Huế ăn gì nếu dị ứng tôm?", "Giới thiệu Đà Nẵng và Hội An trên xe",
                    "Mấy giờ sạt lở ở Hà Nội?", "Đường lên Sa Pa có an toàn không?",
                    "Mở lời trên xe về địa điểm gần Ninh Bình", "Trên xe có người cần cấp cứu"):
        assert natural_reference(message) is None
    for q in ("Thuyết minh Lăng Bác", "Lăng Bác có cảnh báo mưa khi viếng không?", "Lăng Khải Định mở cửa khi nào?"):
        assert official_visit_check(q) is None


def test_plain_speech_and_verification_channel(chat):
    _, user = chat
    _, post = user("guidespeech")
    nb = post("Sắp đến Ninh Bình rồi, mình nên giới thiệu vài nét gì về vùng đất này trên xe?")
    assert "Tràng An" in nb["answer"] and "quý khách" in nb["answer"].lower()
    for q, expected in (("Khách hỏi cầu Rồng ở Đà Nẵng có gì đặc biệt, nói sao cho dễ hình dung nhỉ?", "rồng"),
                        ("Mì Quảng có gì khác tô mì nước thông thường, nhất là phần nước dùng?", "nước"),
                        ("Cồng chiêng có vai trò gì trong đời sống buôn làng Tây Nguyên?", "nghi lễ")):
        assert expected in post(q)["answer"].lower()
    reply = post("Sáng mai Lăng Bác ở Hà Nội có mở cửa đón khách viếng không, kiểm tra ở đâu cho chắc?")
    assert "https://btllang.mod.gov.vn/" in reply["answer"] and "chưa xác nhận" in reply["answer"]
