"""Short editorial introductions. Never resolve logistics or establish verified claims."""
import re
import unicodedata

SOURCES = {
    "port": "https://duynghia.danang.gov.vn/en/web/dng-old/w/t%E1%BB%95ng-quan-v%E1%BB%81-%C4%90%C3%A0-n%E1%BA%B5ng",
    "sea": "https://danangfantasticity.com/en/nghe-thuat/hat-ba-trao",
    "mi": "https://danangfantasticity.com/en/mi-quang",
    "province": "https://vietnamtourism.gov.vn/post/36559",
    "citadel": "https://vietnamtourism.gov.vn/post/15170",
    "lam": "https://csdl.vietnamtourism.gov.vn/dest/?item=538",
    "cake": "https://nongthon.vietnamtourism.gov.vn/banh-gai-tu-tru-mon-qua-que-cua-xu-thanh/"
}
TOPICS = {
    "HISTORY": "lịch sử", "CULTURE": "văn hóa", "FOOD": "ẩm thực",
}
CARDS = {
    "Đà Nẵng": {
        "DESTINATION": ("port sea mi", "Để giới thiệu Đà Nẵng, bạn có thể kể ba câu chuyện từ cửa biển đến bàn ăn.\n\nỞ cửa biển, kể về vai trò của cảng Đà Nẵng trong giao thương. Khi đi dọc biển, chuyển sang lễ Cầu ngư và điệu hát bả trạo. Đến bữa trưa, mời khách khám phá cách người xứ Quảng kết hợp sợi mì, rau sống và nước nhưn."),
        "HISTORY": ("port", "Vì sao cùng một cửa biển lại gắn với cả giao thương lẫn chiến sự? Tàu buôn tìm đến Đà Nẵng để trao đổi hàng hóa, còn vị trí cửa biển cũng khiến nơi đây có ý nghĩa đặc biệt về phòng thủ.\n\nNăm 1858, quân Pháp mở cuộc tấn công vào Đà Nẵng. Về sau, dưới thời Pháp thuộc, đô thị mang tên Tourane và phát triển thành một trung tâm thương mại. Khi gặp tên Tourane trên ảnh cũ, khách đang nhìn thấy một phần lịch sử Đà Nẵng."),
        "CULTURE": ("sea", "Một cách kể về văn hóa biển Đà Nẵng là mời khách hình dung một con thuyền ngay trên sân diễn. Trong hát bả trạo, người diễn vừa hát vừa mô phỏng động tác chèo thuyền theo nhịp.\n\nLoại hình này gắn với lễ Cầu ngư của cư dân ven biển. Khi thuyết minh, hãy gợi khách quan sát cách cả đội phối hợp mái chèo để hình dung công việc của bạn thuyền khi ra khơi."),
        "FOOD": ("mi", "Khi giới thiệu mì Quảng ở Đà Nẵng, hãy mời khách nhìn cách nước nhưn quyện với sợi mì và rau sống. Một tô có thể có tôm rim, thịt heo hoặc thịt gà tùy cách nấu.\n\nĐây là món ăn gắn với đời sống của người Quảng Nam và Đà Nẵng. Thử hỏi khách cảm nhận ra sao khi trộn rau vào mì, thay vì chỉ giới thiệu tên món."),
    },
    "Thanh Hóa": {
        "DESTINATION": ("province lam", "Ở Thanh Hóa, bạn có thể chọn điểm theo sở thích của đoàn.\n\n• Thích lịch sử, chọn Thành Nhà Hồ để kể chuyện xây thành bằng đá hoặc Lam Kinh để tìm hiểu nhà Lê.\n• Muốn nghỉ biển, cân nhắc Sầm Sơn.\n• Thích cảnh núi và bản làng, tìm hiểu Pù Luông.\n\nĐoàn có bao nhiêu ngày và xuất phát từ đâu để mình gợi ý cách chia chặng?"),
        "HISTORY": ("citadel lam", "Hai điểm để kể chuyện lịch sử xứ Thanh là Thành Nhà Hồ và Lam Kinh. Thành Nhà Hồ được xây dựng năm 1397. Khi đứng trước cổng thành, có thể mời khách quan sát cách những khối đá lớn tạo thành vòm.\n\nSang Lam Kinh, câu chuyện chuyển sang Lê Lợi, cuộc khởi nghĩa Lam Sơn và sự hình thành nhà Hậu Lê. Hai điểm giúp khách phân biệt hai giai đoạn lịch sử."),
        "CULTURE": ("cake", "Ở Thanh Hóa, có thể kể chuyện làng nghề qua chiếc bánh gai Tứ Trụ. Mời khách quan sát lớp vỏ nếp sẫm màu rồi khám phá phần nhân đậu xanh và dừa bên trong.\n\nNếu ghé nơi làm bánh, hãy hỏi người thợ cách xử lý lá gai để tạo màu và độ dẻo cho vỏ bánh."),
        "FOOD": ("cake", "Bánh gai Tứ Trụ là một món quà của xứ Thanh. Vỏ bánh dẻo từ nếp và lá gai, bên trong là nhân đậu xanh trộn dừa. Mật mía góp vị ngọt cho bánh.\n\nKhi mời khách nếm thử, có thể gợi họ so sánh độ dẻo của lớp vỏ với vị bùi của phần nhân."),
    },
}


def fold(text):
    text = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).strip(" .!?…").split())


def reference_reply(query, previous=None):
    q = fold(query)
    if re.fullmatch(r"(?:vay )?(?:ban|hdvia|tro ly) (?:co the )?(?:lam|giup|ho tro)(?: duoc)?(?: toi| minh| cho toi)?(?: nhung)? gi", q):
        options = [n for n in (previous or {}).get("subjects", []) if n in CARDS]
        name = options[0] if len(options) == 1 else "Đà Nẵng"
        return {
            "intent": "HELP", "subjects": [], "guide_help": True,
            "answer": "Mình có thể gợi ý điểm đến, chia hành trình theo ngày và giúp bạn chuẩn bị lời thuyết minh khi có tư liệu.\n\n"
                      f"Bạn có thể thử hỏi “Tìm hiểu lịch sử của {name}” hoặc gửi lịch trình kèm số ngày và điểm xuất phát. "
                      "Với giá vé, thời tiết và đường đi, mình sẽ nói rõ khi thiếu dữ liệu cập nhật.",
            "guide_choices": [f"Tìm hiểu {t} của {name}" for t in TOPICS.values()],
        }
    for name, card in CARDS.items():
        place = re.escape(fold(name))
        if re.fullmatch(r"(?:gioi thieu |tong quan |tim hieu )?(?:ve )?(?:" +
                        ("tinh " if name == "Thanh Hóa" else "thanh pho ") + r")?" + place, q):
            intent = "DESTINATION"
        else:
            intent = next((key for key, topic in TOPICS.items() if re.fullmatch(
                r"(?:tim hieu |gioi thieu |ke )(?:ve )?" + fold(topic) +
                r"(?: cua| ve| tai| o)? " + place + r"|" + fold(topic) +
                r"(?: cua| thi sao ve| ve| tai| o)? " + place, q)), None)
        if not intent:
            continue
        refs, text = card[intent]
        return {"intent": intent, "subjects": [{"name": name, "entity_type": "PLACE"}],
                "answer": text, "guide_sources": [SOURCES[r] for r in refs.split()],
                "guide_choices": [f"Tìm hiểu {t} của {name}" for k,t in TOPICS.items() if k != intent]}
