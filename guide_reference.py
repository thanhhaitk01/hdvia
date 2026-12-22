"""Short editorial introductions. Never resolve logistics or establish verified claims."""
import re
import unicodedata

SOURCES = {
    "port": "https://duynghia.danang.gov.vn/en/web/dng-old/w/t%E1%BB%95ng-quan-v%E1%BB%81-%C4%90%C3%A0-n%E1%BA%B5ng",
    "sea": "https://danangfantasticity.com/en/nghe-thuat/hat-ba-trao",
    "dafood": "https://danang.nssc.gov.vn/banh-trang-cuon-thit-heo-da-nang/",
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
        "FOOD": ("mi dafood", "Ba món đặc trưng ở Đà Nẵng là mì Quảng, bánh tráng cuốn thịt heo và bún chả cá. Khi giới thiệu mì Quảng, hãy mời khách nhìn cách nước nhưn quyện với sợi mì và rau sống. Một tô có thể có tôm rim, thịt heo hoặc thịt gà tùy cách nấu.\n\nĐây là món ăn gắn với đời sống của người Quảng Nam và Đà Nẵng. Thử hỏi khách cảm nhận ra sao khi trộn rau vào mì, thay vì chỉ giới thiệu tên món."),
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
    hue = _hue_reference(q)
    if hue:
        return hue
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
            composed = compose_reference(q, name, card)
            if composed:
                return composed
            continue
        refs, text = card[intent]
        return {"intent": intent, "reference_scope": {"name": name, "topics": list(TOPICS) if intent == "DESTINATION" else [intent]}, "subjects": [{"name": name, "entity_type": "PLACE"}],
                "answer": text, "guide_sources": [SOURCES[r] for r in refs.split()],
                "guide_choices": [f"Tìm hiểu {t} của {name}" for k,t in TOPICS.items() if k != intent]}


# Short spoken versions use the same reviewed facts and source IDs as CARDS.
SPOKEN = {
    "Đà Nẵng": {
        "HISTORY": ("Từ cửa biển Đà Nẵng, tàu buôn từng vào trao đổi hàng hóa. Năm 1858, quân Pháp tấn công nơi đây. Nếu nhìn thấy chữ Tourane trên ảnh xưa, quý khách đang gặp lại tên Đà Nẵng thời Pháp thuộc.", "Cửa biển Đà Nẵng từng đón tàu buôn và cũng là nơi quân Pháp tấn công năm 1858."),
        "CULTURE": ("Quý khách thử hình dung một con thuyền trên sân diễn. Người hát bả trạo vừa cất giọng vừa đưa mái chèo theo nhịp. Trong lễ Cầu ngư, những động tác ấy gợi lại cảnh bạn thuyền cùng nhau ra khơi.", "Trong lễ Cầu ngư, người hát bả trạo mô phỏng nhịp chèo của bạn thuyền."),
        "FOOD": ("Khi thưởng thức mì Quảng, quý khách thử trộn rau sống với sợi mì để cảm nhận nước nhưn bám vào từng sợi. Tùy cách nấu, tô mì có thể có tôm rim, thịt heo hoặc thịt gà.", "Ở Đà Nẵng, mời quý khách thử mì Quảng với rau sống và nước nhưn."),
    },
    "Thanh Hóa": {
        "HISTORY": ("Quý khách thử hình dung những khối đá lớn ghép thành vòm cổng Thành Nhà Hồ từ năm 1397. Còn ở Lam Kinh, câu chuyện đưa chúng ta đến với Lê Lợi, khởi nghĩa Lam Sơn và sự ra đời của nhà Hậu Lê.", "Thành Nhà Hồ được xây năm 1397, còn Lam Kinh gắn với Lê Lợi và nhà Hậu Lê."),
        "CULTURE": ("Có một cách để làm quen với nghề truyền thống xứ Thanh qua chiếc bánh gai Tứ Trụ. Màu sẫm của vỏ bánh đến từ lá gai trộn với nếp, bên trong lại là lớp nhân đậu xanh.", "Bánh gai Tứ Trụ kể câu chuyện làng nghề xứ Thanh qua lớp vỏ nếp trộn lá gai."),
        "FOOD": ("Khi nếm bánh gai Tứ Trụ, quý khách thử nhận ra vị ngọt của mật mía, vị bùi của đậu xanh và những sợi dừa trong nhân bánh.", "Bánh gai Tứ Trụ có vỏ nếp dẻo, nhân đậu xanh và dừa."),
    },
}


def continue_reference(message, context):
    """Resolve only bounded edits of a signed, previously sourced answer."""
    scope = context.get("reference_scope")
    if isinstance(scope, dict) and scope.get("vietnam_topic") and context.get("subjects") == [scope.get("name")]:
        from guide_vietnam import continue_scope
        return continue_scope(message,scope)
    if isinstance(scope, dict) and scope.get("name") in _HUE_NAMES and context.get("subjects") == [scope["name"]]:
        return _hue_followup(fold(message), scope)
    if not isinstance(scope, dict) or scope.get("name") not in CARDS or context.get("subjects") != [scope["name"]]:
        return
    q = fold(message)
    name = scope["name"]
    if re.fullmatch(r"(?:chuyen|viet|soan) (?:noi dung nay|noi dung do|doan nay|doan do) thanh loi (?:noi|dan) (tai diem|tren xe)(?:,? xung ho voi khach)?(?: giup toi| giup minh)?",q):
        q = "viet thanh bai thuyet minh " + ("tai diem" if "tai diem" in q else "tren xe")
    topic = next((t for t in TOPICS.values() if re.fullmatch(
        r"(?:con |the )?" + fold(t) + r"(?: o do| o day)?(?: thi sao| nhu the nao)?", q)), None)
    if topic:
        return f"{topic} của {name}"
    if re.fullmatch(r"(?:hay |giup toi )?(?:viet|soan|chuyen|ke)(?: lai)?(?: thanh)?(?: mot)?(?: bai| loi)? thuyet minh(?: tren xe| tai diem)?", q):
        style = "thuyết minh tại điểm" if q.endswith("tai diem") else "thuyết minh trên xe"
    elif re.fullmatch(r"(?:rut gon|ngan gon|noi ngan|viet ngan)(?: lai| hon)?(?: di)?", q):
        style = "tóm tắt"
    else:
        return
    topics = " và ".join(TOPICS[k] for k in scope["topics"])
    return f"{style} về {topics} của {name}"


def compose_reference(q, name, card):
    # Match a complete request. Never swallow a price, date, safety or route clause.
    labels = {fold(v): k for k,v in TOPICS.items()}
    topic = "(?:" + "|".join(labels) + ")"
    match = re.fullmatch(
        r"(?:(?:hay )?(?P<style>(?:viet |soan )?(?:bai |loi )?thuyet minh(?: tren xe| tai diem)?|tom tat|gioi thieu|tim hieu)(?: ve)? )?"
        r"(?P<body>.+)", q)
    if not match:
        return
    style, body = match["style"] or "", match["body"]
    place = re.escape(fold(name))
    sequence = topic + r"(?:(?:, ?| va | & )" + topic + "){0,2}"
    parts = re.fullmatch(f"({sequence})(?: cua| o| tai| ve)? {place}", body) or re.fullmatch(
        f"{place}(?:, | |: )({sequence})", body)
    if parts:
        keys = list(dict.fromkeys(labels[t] for t in re.findall(topic, parts[1])))
    elif body == fold(name) and ("thuyet minh" in style or style == "tom tat"):
        keys = list(TOPICS)
    else:
        return
    short = style == "tom tat"
    if short or "thuyet minh" in style:
        if short:
            intro = name + " — "
        elif "tai diem" in style:
            intro = f"Mời quý khách dừng chân và cùng tìm hiểu {name}. "
        else:
            intro = f"Trên đường đến {name}, xin mời quý khách cùng nghe một câu chuyện. "
        answer = intro + (" " if short else "\n\n").join(SPOKEN[name][k][int(short)] for k in keys)
    else:
        answer = "\n\n".join(card[k][1] for k in keys)
    refs = dict.fromkeys(r for k in keys for r in card[k][0].split())
    return {"intent": "GUIDE_SCRIPT" if "thuyet minh" in style else keys[0],
            "reference_scope": {"name": name, "topics": keys},
            "subjects": [{"name": name, "entity_type": "PLACE"}],
            "answer": answer, "guide_sources": [SOURCES[r] for r in refs],
            "guide_choices": [f"Tìm hiểu {t} của {name}" for k,t in TOPICS.items() if k not in keys] or
                             [f"{'Thuyết minh trên xe' if short else 'Tóm tắt'} về {name}"]}


# Huế. These pages support editorial narration and where to check a ticket.
# No numeric rate or opening status is copied into the offline fallback.
_HUE_MONUMENTS = "https://dsvh.gov.vn/di-tich-lich-su-va-kien-truc-nghe-thuat-quan-the-kien-truc-co-do-hue-2944"
_HUE_PALACE = "https://vdt.hueworldheritage.org.vn/diem-den/dai-noi"
_HUE_TICKETS = "https://eticket.hueworldheritage.org.vn/chon-ve"
_HUE_NAMES = ("Đại Nội Huế", "Ngọ Môn Huế", "Huế")
_HUE_TOMBS = ("Khải Định", "Minh Mạng", "Tự Đức", "Gia Long")
_HUE_PRICE = re.compile(
    r"(?:cho (?:toi |minh )?hoi |tra cuu |kiem tra |(?:muon )?xem )?(?:hom nay )?"
    r"(?:gia ve|ve|phi)(?: vao| tham quan| vao cua)?(?: tai| o| cua)? "
    r"(?P<site>dai noi|hoang thanh|ngo mon|lang (?:vua )?(?:khai dinh|minh mang|tu duc|gia long))"
    r"(?: (?:o )?hue)?(?: hom nay| hien nay| hien tai| moi nhat)?"
    r"(?: chinh xac)?(?: la| gia| co gia| het)?(?: bao nhieu(?: tien)?| may tien| the nao)?"
    r"(?:[?.,! ]+(?:(?:neu )?chua ro thi |thi )?(?:kiem tra |tra cuu |xem )?(?:tai |o )?dau)?"
)
_HUE_TALK = re.compile(
    r"(?:hay |giup toi |giup minh )?(?P<action>(?:(?:viet|soan|ke)(?: giup (?:toi|minh))? )?"
    r"(?:mot )?(?:loi |bai |doan )?(?:gioi thieu|thuyet minh|tom tat)(?: ngan gon| ngan)? "
    r"(?:ve )?)?(?P<site>dai noi|hoang thanh|ngo mon)(?: (?:o )?hue)?"
    r"(?:,? (?:danh )?cho (?P<kids>(?:cac em |doan )?(?:hoc sinh(?: lop (?:[1-9]|1[0-2]))?|tre em|thieu nhi)))?"
    r"(?:,? (?P<short>trong (?:2|hai) cau|ngan gon|that ngan))?"
)
_HUE_HIGHLIGHTS = re.compile(
    r"(?:hue co gi (?:hay|noi bat)|(?:gioi thieu |goi y (?:cho (?:toi|minh) )?|cho (?:toi|minh) )?"
    r"(?:2|hai) (?:diem|noi|dia diem|di tich)(?: den| tham quan| nen ghe)?(?: noi bat| tieu bieu)? (?:tai |o |cua |trong chuyen di )?hue)"
)


def _hue_followup(q, scope):
    name = scope["name"]
    if re.fullmatch(r"(?:con )?gia ve(?: hom nay)?(?: thi sao| bao nhieu)?", q):
        return "Giá vé " + name if name != "Huế" else None
    if name == "Huế":
        return
    if re.fullmatch(r"(?:viet |soan )?(?:lai )?(?:cho |danh cho )?hoc sinh(?: lop (?:[1-9]|1[0-2]))?", q):
        return f"Giới thiệu {name} cho học sinh"
    if re.fullmatch(r"(?:rut gon|tom tat|ngan gon|viet ngan)(?: lai| hon)?(?: (?:con|thanh|trong) (?:2|hai) cau)?", q):
        kids = " cho học sinh" if scope.get("children") else ""
        return f"Tóm tắt {name}{kids} trong hai câu"


def _hue_reference(q):
    if not any(word in q for word in ("dai noi", "hoang thanh", "ngo mon", "hue", "lang ")):
        return
    child_request = re.fullmatch(r"(?:co cach nao )?ke (?:chuyen )?ve (.+?) cho (?:cac be|tre em|hoc sinh)(?: de hieu)?(?: khong)?", q)
    if child_request:
        q = f"gioi thieu {child_request[1]} cho hoc sinh"
    tariff = re.fullmatch(r"(?:hom nay )?(?:vao|tham quan) (.+?) (?:mat|het) bao nhieu tien ve", q)
    if tariff:
        q = "gia ve " + tariff[1]
    price = _HUE_PRICE.fullmatch(q)
    talk = _HUE_TALK.fullmatch(q)
    kids = False
    if price:
        site = price["site"]
        name = "Ngọ Môn Huế" if site == "ngo mon" else "Đại Nội Huế"
        if site.startswith("lang "):
            name = "Lăng vua " + next(s for s in _HUE_TOMBS if site.endswith(fold(s)))
        target = "Đại Nội Huế" if site == "ngo mon" else name
        answer = (f"Mình chưa xác minh được giá vé {name} đang áp dụng. "
                  f"Bạn có thể kiểm tra trên trang bán vé của Trung tâm Bảo tồn Di tích Cố đô Huế tại {_HUE_TICKETS}\n\n"
                  f"Tìm {target}, đối chiếu ngày tham quan và nhóm khách. "
                  "Kiểm tra kỹ vé từng điểm hay vé theo tuyến trước khi báo giá cho đoàn.")
        return {"intent": "PRICE", "subjects": [{"name": name, "entity_type": "PLACE"}],
                "guide_sources": [_HUE_TICKETS], "answer": answer,
                "guide_choices": ["Gợi ý hai điểm nổi bật ở Huế"]}
    if _HUE_HIGHLIGHTS.fullmatch(q):
        name = "Huế"
        intent = "DESTINATION"
        answer = ("Mình gợi ý hai điểm ở Huế để khách thấy hai cách tổ chức không gian thời Nguyễn.\n\n"
                  "• Đại Nội Huế. Từ Ngọ Môn tới điện Thái Hòa, hãy gợi khách hình dung đường đi của một đoàn nghi lễ.\n"
                  "• Lăng Minh Mạng. Mời khách quan sát cách mặt hồ và cây xanh nằm xen giữa các công trình, rồi so sánh với không gian nghi lễ ở Đại Nội.")
    elif talk:
        gate = talk["site"] == "ngo mon"
        name = "Ngọ Môn Huế" if gate else "Đại Nội Huế"
        kids = bool(talk["kids"])
        action = talk["action"] or ""
        short = bool(talk["short"] or "ngan" in action or "tom tat" in action)
        intent = "GUIDE_SCRIPT" if action or kids else "DESTINATION"
        if gate:
            answer = ("Các em thử nhìn lên phía trên Ngọ Môn, có thấy một tòa lầu không? "
                      "Đó là lầu Ngũ Phụng." if kids else
                      "Ngọ Môn là cổng chính phía nam của Hoàng thành Huế. Phía trên cổng là lầu Ngũ Phụng.")
            if not short:
                answer += ("\n\nNgọ Môn được xây năm 1833, dưới thời vua Minh Mạng. "
                           "Từ cổng này tới điện Thái Hòa là nơi triều Nguyễn từng cử hành những nghi lễ lớn như lễ đăng quang.")
        elif kids:
            answer = ("Các em thử tưởng tượng mình đang vẽ bản đồ kinh thành Huế với ba vòng thành lồng vào nhau nhé! "
                      "Vòng ngoài là Kinh thành, ở giữa là Hoàng thành còn gọi là Đại Nội, trong cùng là Tử Cấm Thành.")
            if not short:
                answer += ("\n\nĐố các em, các hoàng tử ngày xưa học và chơi ở đâu? "
                           "Ngay trong Đại Nội có vườn Cơ Hạ và điện Khâm Văn dành cho việc ấy. "
                           "Nếu vẽ thêm một ký hiệu cho góc học tập này, các em sẽ chọn hình gì?")
        else:
            answer = ("Đại Nội Huế là Hoàng thành, nằm bên trong Kinh thành và bao quanh Tử Cấm Thành. "
                      "Từ Ngọ Môn đến điện Thái Hòa là khu vực từng diễn ra những đại lễ của triều Nguyễn.")
            if not short:
                answer += ("\n\nQuý khách thử hình dung một ngày ở chốn hoàng cung. "
                           "Trong khi triều đình cử hành nghi lễ, các hoàng tử cũng có nơi học tập và vui chơi riêng ở vườn Cơ Hạ và điện Khâm Văn.")
    else:
        return
    return {"intent": intent, "subjects": [{"name": name, "entity_type": "PLACE"}],
            "reference_scope": {"name": name, "children": kids},
            "guide_sources": [_HUE_MONUMENTS, _HUE_PALACE], "answer": answer,
            "guide_choices": ["Giới thiệu Ngọ Môn Huế cho học sinh" if name != "Ngọ Môn Huế" else "Giới thiệu Đại Nội Huế cho học sinh",
                              "Giá vé Đại Nội Huế hôm nay?"]}


# Match the attraction itself before a broader city overview. These paragraphs
# are editorial, never grounds for opening hours, route advice or a quote.
_SITE_NOTES = (
    ("Địa đạo Củ Chi", "TP. Hồ Chí Minh",
     "Địa đạo Củ Chi ở TP. Hồ Chí Minh là hệ thống đường hầm từng được sử dụng trong chiến tranh. "
     "Ngoài những lối đi, dưới lòng đất còn có nơi hội họp và chăm sóc thương binh. "
     "Khi giới thiệu, hãy mời khách hình dung cách người ở dưới hầm di chuyển giữa các khu chức năng.",
     "https://dsvh.gov.vn/di-tich-lich-su-dia-dao-cu-chi-1490"),
    ("Bến Ninh Kiều", "Cần Thơ",
     "Bến Ninh Kiều ở Cần Thơ, nơi sông Cần Thơ gặp sông Hậu. "
     "Khi đưa khách ra bến, hãy mời cả đoàn nhìn về phía hai dòng sông để hình dung vì sao thuyền bè có thể từ đây đi sâu vào các nhánh sông nhỏ. "
     "Từ cảnh trước mắt, bạn có thể kể tiếp về vai trò của ghe thuyền trong sinh hoạt và buôn bán ở miền Tây.",
     "https://csdl.vietnamtourism.gov.vn/dest/?item=431"),
    ("Viện Hải dương học", "Nha Trang",
     "Viện Hải dương học ở Nha Trang lưu giữ các mẫu vật thu được trong quá trình nghiên cứu biển. "
     "Khi dẫn đoàn, có thể bắt đầu bằng câu hỏi về môi trường sống của một mẫu vật rồi kể cách các nhà khoa học tìm hiểu tài nguyên biển đảo.",
     "https://vast.gov.vn/tin-chi-tiet/-/chi-tiet/vien-hai-duong-hoc-khai-truong-phong-trung-bay-tai-nguyen-bien-%C4%91ao-hoang-sa-truong-sa-2534-428.html"),
)


def site_note(message):
    q = fold(message)
    if len(q) > 155 or re.search(r"\d|\b(?:hom nay|gio|gia|ve vao|phi|dat|thoi tiet|le hoi|duong di|khoang cach|bao xa|o dau an|bao nhieu|mo cua|dong cua|luu y|an toan|khi nao|nam nao|co nen|xe|tu dau|di den|tieng|lu|bao|nguy hiem|thang|ngay|quy dinh|so sanh)\b",q):
        return
    hits = [row for row in _SITE_NOTES if fold(row[0]) in q]
    if len(hits) != 1:
        return
    name, city, paragraph, source = hits[0]
    clean = q.replace(fold(name), " ").replace(fold(city), " ")
    if name == "Địa đạo Củ Chi":
        clean = re.sub(r"\b(?:tp\.?\s*hcm|sai gon|thanh pho ho chi minh)\b", "", clean)
    clean = re.sub(r"\b(?:ke|ve|gioi thieu|thuyet minh|viet|soan|hay|cho|khach|lan dau|toi|den|ngan gon|ngan|tom tat|mot|cau chuyen|o|dau|tinh thanh nao|nam|thuoc|thanh pho nao|va|co|nen|net|gi|noi bat|lich su|la|diem|tham quan|du khach|noi|doan|moi|tai|tim hieu)\b", "", clean)
    if clean.strip(" ,.–-"):
        return
    return {"intent":"DESTINATION","subjects":[{"entity_type":"PLACE","name":name}],
            "answer":paragraph,"guide_sources":[source],"guide_choices":[],"field_task":"SITE_REFERENCE"}
