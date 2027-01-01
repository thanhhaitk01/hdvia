"""Read-only advice for a day of a signed, user-scoped itinerary.

Only day numbers are needed for anaphora. The bilingual introductions are
paired editorial text, never a claim to translate arbitrary user content.
"""
import re
from typing import NamedTuple

from guide_dialogue import compact
from journey_operations import ORDINAL_DAY_NUMBER
from tour_briefing import day_operational_guidance
from tour_connections import delay_advice, delay_request


class Note(NamedTuple):
    indoor: str
    vi: str
    en: str
    source: str


# Evidence for places and talking points, not availability, fees or safe access.
_NOTES = {
    "Hạ Long": Note(
        "Bảo tàng Quảng Ninh",
        "Tại Hạ Long, mời quý khách khám phá hai sắc màu của Quảng Ninh, màu xanh của vịnh và màu đen của than đá.",
        "Here in Hạ Long, let’s explore two colours of Quảng Ninh, the blue of the bay and the black of coal.",
        "https://dulichso.quangninh.gov.vn/article/bao-tang-quang-ninh-bieu-tuong-than-da-giua-long-ha-long-2d1"),
    "Hải Phòng": Note(
        "Bảo tàng Hải Phòng ở 66 Điện Biên Phủ",
        "Ở Hải Phòng, mời quý khách cùng tìm hiểu những dấu ấn lịch sử của thành phố cảng qua hình ảnh và hiện vật.",
        "Here in Hải Phòng, let’s discover the history of this port city through images and artefacts.",
        "https://haiphong.gov.vn/su-kien/bao-tang-hai-phong-trung-bay-chuyen-de-hanh-trinh-di-san-viet-tu-ngay-18-11-den-08-12-2026-1009667"),
    "Hội An": Note(
        "Bảo tàng Gốm sứ Mậu dịch ở 80 Trần Phú, trong phố cổ",
        "Ở Hội An, một chiếc bát gốm cũng kể chuyện thương cảng. Quý khách thử đoán xem nó đã đi qua những bến nào để đến đây?",
        "In Hội An, even a ceramic bowl tells the story of a trading port. Which ports do you think it passed through on its way here?",
        "https://hoianheritage.net/index.php/vi/trao-doi-chuyen-nganh/chuyen-de-nghien-cuu-trao-doi/bao-tang-gom-su-mau-dich-hoi-an-883.html"),
    "Huế": Note(
        "Bảo tàng Cổ vật Cung đình Huế",
        "Bên dòng sông Hương là Huế, kinh đô xưa của triều Nguyễn. Hôm nay, mời quý khách cùng khám phá cuộc sống sau những cánh cổng hoàng cung.",
        "On the banks of the Perfume River lies Huế, the former capital of the Nguyễn dynasty. Today, let’s discover what life was like behind the palace gates.",
        "https://vietnam.travel/things-to-do/exploring-art-hue-royal-court-music/"),
    "Đà Nẵng": Note(
        "Bảo tàng Điêu khắc Chăm Đà Nẵng",
        "Ở Đà Nẵng, nghệ thuật Chăm kể chuyện bằng đá. Quý khách thử hình dung một nghệ nhân làm thế nào để tạc được cả nhịp múa vào đá sa thạch.",
        "In Đà Nẵng, Cham art tells stories in stone. Imagine how a sculptor could capture the rhythm of a dance in sandstone.",
        "https://vietnam.travel/things-to-do/vietnams-cham-legacy/"),
    "Hà Nội": Note(
        "Bảo tàng Phụ nữ Việt Nam",
        "Ở Hà Nội, những bộ trang phục và bức ảnh trong Bảo tàng Phụ nữ Việt Nam kể về cuộc sống của phụ nữ qua nhiều thế hệ.",
        "In Hà Nội, clothing and photographs in the Vietnamese Women’s Museum tell the stories of women’s lives across generations.",
        "https://vietnam.travel/things-to-do/11-must-see-attractions-ha-noi/"),
    "Cần Thơ": Note(
        "Bảo tàng Cần Thơ",
        "Hôm nay ở Cần Thơ, mời quý khách tìm hiểu câu chuyện hạt gạo qua cách người Kinh, Hoa và Khmer làm ruộng ở vùng đất này.",
        "Today in Cần Thơ, let’s explore the story of rice through the farming practices of the local Kinh, Hoa and Khmer communities.",
        "https://vietnam.travel/things-to-do/can-tho-glimpse-river-and-garden/"),
    "Ninh Bình": Note(
        "Bảo tàng tỉnh Ninh Bình",
        "Đến Ninh Bình, mời quý khách ngược dòng thời gian về kinh đô Hoa Lư. Nếu được chọn đất dựng đô, quý khách sẽ tìm những đặc điểm gì?",
        "Here in Ninh Bình, let’s travel back in time to the ancient capital of Hoa Lư. What would you look for in a site for a capital?",
        "https://baotangtinh.ninhbinh.gov.vn/trung-bay.htm"),
    "Nha Trang": Note(
        "Bảo tàng Hải dương học tại Viện Hải dương học Nha Trang",
        "Ở Nha Trang, chúng ta có thể khám phá biển ngay trên bờ. Viện Hải dương học lưu giữ cả một thế giới sinh vật biển qua các mẫu vật.",
        "In Nha Trang, we can explore the ocean from the shore. The Institute of Oceanography preserves a world of marine life through its specimens.",
        "https://csdl.vietnamtourism.gov.vn/dest/?item=295"),
    "Thanh Hóa": Note(
        "Bảo tàng tỉnh Thanh Hóa",
        "Đến Thanh Hóa, mời quý khách khám phá câu chuyện trống đồng. Quý khách hình dung tiếng trống ấy từng vang lên vào những dịp nào?",
        "Here in Thanh Hóa, let’s explore the story of bronze drums. On what occasions do you imagine those drums once sounded?",
        "https://baotang.thanhhoa.gov.vn/gioi-thieu-chung-152878/cong-tac-trung-bay-phat-huy-gia-tri-di-san-trong-dong-o-bao-tang-thanh-hoa-734838"),
    "Đà Lạt": Note(
        "Cung Nam Phương Hoàng hậu ở Đà Lạt",
        "Ở Đà Lạt có một dinh thự gắn với Nam Phương Hoàng hậu. Từ thư phòng đến phòng tiệc, mỗi gian phòng mở ra một câu chuyện về nếp sống xưa.",
        "In Đà Lạt stands a residence associated with Empress Nam Phương. From the study to the banquet hall, each room tells a story of daily life in the past.",
        "https://lamdong.gov.vn/sites/svhttdl/hoatdongdulich/danh-lam-thang-canh/SitePages/Cung-Nam-Phuong-Hoang-hau---Diem-tham-quan-doc-dao-giua-xu-hoa-Da-Lat.aspx"),
    "Thành phố Hồ Chí Minh": Note(
        "Bảo tàng Lịch sử Thành phố Hồ Chí Minh",
        "Ở Thành phố Hồ Chí Minh, câu chuyện về văn hóa Nam Bộ bắt đầu ngay từ kiến trúc Đông Dương của tòa nhà Bảo tàng Lịch sử.",
        "In Ho Chi Minh City, the story of southern Vietnamese culture begins with the Indochinese architecture of the History Museum itself.",
        "https://vietnam.travel/things-to-do/10-tourist-spots-not-be-missed-ho-chi-minh-city/"),
}
_ALIASES = {"Vịnh Hạ Long": "Hạ Long", "Phố cổ Hội An": "Hội An", "Thanh Hoá": "Thanh Hóa",
            "TP.HCM": "Thành phố Hồ Chí Minh", "TP Hồ Chí Minh": "Thành phố Hồ Chí Minh"}
_DAY = re.compile(r"\bngày\s+" + ORDINAL_DAY_NUMBER, re.I)
_KEEP = re.compile(r"\bgiữ nguyên (?:lịch )?ngày " + ORDINAL_DAY_NUMBER +
                   r"(?:(?:,\s*| và | với | & )(?:ngày )?" + ORDINAL_DAY_NUMBER + r")*", re.I)
_THAT_DAY = re.compile(r"\b(?:hôm|ngày|buổi|chiều|sáng) (?:đó|ấy)\b")
_ENGLISH = re.compile(
    r"(?:(?:giữ (?:nguyên )?(?:ý|nội dung)(?: vừa rồi| trên)?|hãy|bạn|nhờ bạn)[, ]+)?"
    r"(?:dịch|chuyển|viết lại|nói lại)(?: giúp (?:tôi|mình))?"
    r"(?: (?:lời (?:mở đầu|dẫn)|đoạn(?: mở đầu)?|phần (?:này|mở đầu)|nội dung|ý|bài)(?: đó| này| vừa rồi| vừa viết| trên)?)?"
    r" (?:sang |ra |bằng |qua )?tiếng anh(?: giúp (?:tôi|mình|anh))?(?: nhé| nha| với)?"
    r"|(?:please )?translate (?:that|it|the introduction|the opening) (?:in)?to english")
_NEXT = re.compile(r"\b(?:ngày|hôm) (?:sau|kế tiếp|tiếp theo)\b(?! (?:nữa|đó|khi|lễ|tết|cuối tuần|ngày))")
_BOAT_STOP = re.compile(
    r"\b(?:(?:tàu|thuyền|ca nô|cano|phà|đò)(?: du lịch| tham quan| ra đảo| đi vịnh)? "
    r"(?:không (?:được )?(?:chạy|đi|khởi hành|rời bến|xuất bến)|(?:tạm )?(?:dừng|ngừng) (?:chạy|hoạt động|khai thác)|bị (?:hủy|huỷ))"
    r"|(?:không|chưa) (?:được )?(?:đi tàu|ra đảo|đi thuyền)|cấm biển)\b")
_ASHORE = re.compile(r"\b(?:trên bờ|ở bờ|đất liền|phương án (?:b|khác|thay thế)|thay bằng gì|đi đâu thay)\b")
_INDOOR = re.compile(r"\b(?:mái che|trong nhà|tránh mưa|trú mưa|không ngoài trời|có mái)\b")
_PACE = re.compile(r"\b(?:nhẹ (?:nhàng )?hơn|đi ít hơn|đi bộ ít hơn|giảm quãng đi bộ|đỡ mệt|giảm (?:nhịp|tốc|tải|đi bộ)|thong thả|chậm (?:hơn|lại)|nghỉ nhiều|đi chậm|ít đi bộ|hạn chế đi bộ|bớt đi bộ|đi bộ ít|nhẹ nhàng|ít phải đi bộ)\b")
_INTRO = re.compile(r"\b(?:mở (?:đầu|bài|màn)|lời (?:chào|dẫn|giới thiệu)|đoạn giới thiệu|giới thiệu ngắn|thuyết minh ngắn)\b")
_HOURS = re.compile(r"\bchỉ (?:còn|có|rảnh|được) (?:khoảng )?([1-9]) (?:giờ|tiếng)\b(?! (?:sáng|chiều|tối|đêm|\d))")
_LIMIT = re.compile(r"\b(?:chỉ (?:rảnh|có|còn|đi|được|trống|sắp xếp)|rảnh|nửa ngày|một buổi|ưu tiên|quá gấp|kịp không|đi đâu trước)\b")


def focus_query(message):
    """Drop only a protected-day list when a distinct target day remains."""
    kept = {n for m in _KEEP.finditer(message) for n in _DAY.findall(m[0])}
    focus = _KEEP.sub(" ", message).strip(" ,.")
    target = set(_DAY.findall(focus))
    return focus if kept and len(target) == 1 and not target & kept else message


def needs_followup(message, context):
    q = compact(message)
    if len(q) > 380 or not context.get("journey_id"):
        return False
    if delay_request(q):
        return True
    if _BOAT_STOP.search(q) and _ASHORE.search(q):
        if _NEXT.search(q) or (context.get("_followup_day") and _THAT_DAY.search(q)):
            return True
    return bool((context.get("_spoken_day") and _ENGLISH.fullmatch(q)) or
                (context.get("_followup_day") and _THAT_DAY.search(q)
                 and (_INDOOR.search(q) or _PACE.search(q) or _LIMIT.search(q) or _INTRO.search(q))))


def _first_stop(day, sites):
    for visit in day.get("proposed_visits") or []:
        if isinstance(visit, dict) and visit.get("name") and visit.get("anchor", sites[0]) in sites:
            return visit["name"]
    from destination_catalog import BY_NAME
    options = (BY_NAME.get(sites[0].lower()) or {}).get("highlights") or []
    return next((x for x in options if isinstance(x, str) and x.strip()), sites[0])


def followup(message, journey, party=None):
    """Return a scoped reference only. Caller checks named entities against the tour."""
    if not journey or not message or len(message) > 380:
        return
    q = compact(message)
    ops = journey.get("operations") or {}
    supplied = ops.get("kind") == "SUPPLIED_TOUR"
    if supplied and (delay := delay_advice(q, journey)):
        return delay
    rows = (ops.get("days") if supplied else journey.get("days")) or []
    days = {d["day"]: d for d in rows if isinstance(d, dict) and type(d.get("day")) is int}
    if not days:
        return
    q = re.sub(r"\bngày cuối(?: cùng)?\b(?! (?:tuần|tháng|năm))", f"ngày {max(days)}", q)
    target = focus_query(q)
    refs = {int(n) for n in _DAY.findall(target)}
    translate = bool(_ENGLISH.fullmatch(q))
    ashore = bool(_BOAT_STOP.search(q) and _ASHORE.search(q))
    if translate:
        number = journey.get("_spoken_day")
    elif ashore and _NEXT.search(q) and not refs:
        previous = journey.get("_followup_day")
        if type(previous) is int and previous in days:
            number = previous + 1
        elif previous is None and set(days) == {1, 2}:
            number = 2
        else:
            return
    elif len(refs) == 1:
        number = refs.pop()
    elif not refs and _THAT_DAY.search(q):
        number = journey.get("_followup_day")
    else:
        return
    if type(number) is not int or number not in days:
        return
    day = days[number]
    sites = [p for p in day.get("places") or [] if isinstance(p, str) and p.strip()]
    if not sites:
        return
    # Don't consume actual changes, live status requests or urgent incidents.
    action = re.sub(r"^đổi sang ngày \d+\b|\bgợi ý thêm\b", "", target)
    # A conditional alternative is not a command to edit the itinerary.
    if ashore:
        action = re.sub(r"\b(?:thay (?:bằng gì|thế)|bị (?:hủy|huỷ))\b", "", action)
    if _INDOOR.search(q) and re.search(r"\b(?:nếu|giả sử|lỡ|phòng khi)\b", q) and "mưa" in q:
        action = re.sub(r"\bthay (?:việc |phần |hoạt động )?(?:đi bộ|dạo bộ|tham quan)(?: ngoài trời)? bằng (?=(?:hoạt động|điểm|nơi|gì|chỗ))", "", action)
    if not translate and re.search(
            r"\b(?:thêm|bỏ|bớt điểm|xóa|xoá|đổi|chuyển|thay|dời|lùi|hủy|huỷ|đặt vé|giá vé|giờ mở|"
            r"cảnh báo|bão|ngập|lũ|sạt lở|dự báo|chìm|cứu hộ|đang trên tàu|đuối nước|cấp cứu|bị thương|khẩn cấp|mất tích|mắc kẹt|"
            r"dịch vụ|tư liệu|khởi hành lúc|tiếng (?!anh\b)\w+)\b", action):
        return
    labels = [_ALIASES.get(p, p) for p in sites]
    end = labels[-1]
    note = _NOTES.get(end)
    title = f"Ngày {number} · {' → '.join(sites[:5])}"
    result = {"ok": True, "data_status": "REFERENCE", "places": [], "days": [],
              "_reuse_context_journey": True, "_followup_day": number}

    if translate or _INTRO.search(q):
        if not translate and re.search(r"\b(?:mưa|giá|lịch sử|kiến trúc|ẩm thực|văn hóa|tôn giáo)\b", q):
            return
        english = translate or "tiếng anh" in q
        if english:
            text = note.en if note else f"Today’s destination is {end}. What is the first thing you notice as we arrive?"
            answer = f"Day {number} · {end}\n\nWelcome, everyone! {text}"
        else:
            text = note.vi if note else f"Điểm đến hôm nay là {end}. Khi đến nơi, điều gì sẽ thu hút sự chú ý của quý khách đầu tiên?"
            answer = f"{title}\n\nXin chào quý khách! {text}"
            result["_spoken_day"] = number
        if note:
            result.update(sources=[note.source], guide_sources=[note.source])
        return dict(result, intent="GUIDE_SCRIPT", answer=answer)

    periods = set(re.findall(r"\b(?:sáng|chiều)\b", q))
    hours = _HOURS.search(q)
    short = hours or (_LIMIT.search(q) and (len(periods) == 1 or "nửa ngày" in q or "một buổi" in q))
    pace = _PACE.search(q)
    indoor = ashore or _INDOOR.search(q) or ("mưa" in q and q != target and "nếu" in q)
    if not (short or pace or indoor) or ("mưa" in q and not indoor):
        return
    if re.search(r"\b(?:lịch sử|giá|tình hình|đang mưa|có mưa không|tin nhắn|thuyết minh)\b", q):
        return
    if "xuất bến" in q and not ashore:
        return
    info = day_operational_guidance(journey, day)
    if info["official"] or info["risky"] or any(
            x.get("day") == number and x.get("official_alerts") for x in journey.get("plan_b", []) if isinstance(x, dict)):
        return
    lines = [title]
    remaining = None
    if short:
        period = "buổi " + next(iter(periods)) if len(periods) == 1 else "nửa ngày"
        if hours:
            period = hours[1] + " tiếng"
        if len(sites) > 1:
            lines.append(f"Chỉ có {period} thì lịch dễ bị gấp nếu vừa di chuyển vừa ghé đủ các điểm. Ưu tiên đến {sites[-1]} đúng hẹn, chỉ chọn một điểm tham quan nếu còn đủ giờ.")
        else:
            lines.append(f"Với {period}, nên tập trung vào một điểm chính.")
        minutes = day.get("estimated_drive_minutes")
        buffer = day.get("recommended_buffer_minutes")
        if type(minutes) is int and minutes > 0:
            margin = f" và dự phòng {buffer} phút" if type(buffer) is int and buffer > 0 else ""
            lines.append(f"Hồ sơ ước tính khoảng {minutes} phút di chuyển{margin}. Cần kiểm tra lại với nhà xe.")
            if hours and type(buffer) is int and buffer >= 0:
                remaining = 60 * int(hours[1]) - minutes - buffer
                if remaining > 0:
                    lines.append(f"Nếu tính cả chặng xe trong {period}, chỉ còn khoảng {remaining} phút cho việc đón trả khách, nghỉ và tham quan.")
                else:
                    lines.append("Nếu tính cả chặng xe thì đã hết quỹ thời gian. Chưa nên xếp tham quan trước khi điều hành xác nhận lại.")
    if indoor:
        candidates = [p for p in labels if compact(p) in q]
        if "phố cổ" in q and "Hội An" in labels and "Hà Nội" not in labels:
            candidates = ["Hội An"]
        if ashore and len(set(labels)) > 1 and len(candidates) != 1:
            lines.append("Nếu tàu ngừng chạy, giữ đoàn trên bờ ở nơi an toàn và xác nhận với bến cùng điều hành. Đoàn đang ở điểm nào để mình chọn nơi thay thế không cần đi tàu?")
            return dict(result, intent="PLAN_B", answer="\n\n".join(lines))
        point = candidates[0] if len(candidates) == 1 else end
        note = _NOTES.get(point)
        if ashore:
            lines.append("Nếu tàu thuyền không chạy, giữ đoàn ở nơi an toàn trên bờ. Xác nhận tình trạng chuyến với bến và đơn vị vận hành, báo điều hành trước khi đổi chương trình. Chưa có xác nhận tàu ngừng chạy.")
        else:
            lines.append("Nếu trời mưa, ưu tiên nơi trú an toàn. Đây là tình huống giả định." if "mưa" in q else "Phương án trong nhà cho đoàn.")
        if note:
            lines.append(f"Ở {point}, cân nhắc phần tham quan trong nhà của {note.indoor}. Chỉ di chuyển khi đã kiểm tra cảnh báo, đường đến an toàn và nơi đó xác nhận giờ mở cửa cùng khả năng đón đoàn.")
            if point == "Hạ Long":
                lines.append("Mời khách tìm một hình ảnh về vịnh và một hiện vật về nghề khai thác than rồi kể lại hai góc nhìn về Quảng Ninh.")
            elif point == "Hội An":
                lines.append("Mời mỗi nhóm chọn một món đồ gốm, xem chú thích về xuất xứ rồi cùng kể hành trình món đồ đến thương cảng Hội An.")
            result.update(sources=[note.source], guide_sources=[note.source])
        else:
            lines.append(f"Khi chưa xác nhận được nơi có mái che tại {point}, có thể xin dùng phòng sinh hoạt ở nơi lưu trú để kể chuyện về điểm đến qua ảnh.")
        if any(set(e.get("modes") or []) & {"SEA", "INLAND_WATER"} for e in day.get("events", []) if isinstance(e, dict)):
            lines.append("Tạm hoãn chặng tàu thuyền nếu đơn vị vận hành chưa xác nhận đủ điều kiện an toàn.")
    elif pace and not short and len(sites) > 1:
        lines.append(f"Ưu tiên giữ giờ đến {sites[-1]}, dành thời gian nghỉ ở {sites[0]} trước khi lên xe. Hỏi điều hành điểm nào có thể rút ngắn mà vẫn giữ giờ hẹn của đoàn.")
    elif len(sites) == 1 and (remaining is None or remaining > 0):
        stop = sites[0] if supplied else _first_stop(day, sites)
        lines.append(f"Ưu tiên {stop} trước. Chốt giờ đón và giờ kết thúc với điều hành trước khi tính thêm điểm khác.")
    if pace or (party or {}).get("older") or (party or {}).get("short_walk"):
        lines.append("Để giảm đi bộ, hỏi trước vị trí trả khách, lối không bậc và chỗ nghỉ có ghế. Chia đường đi thành đoạn ngắn, dừng kể chuyện ở chỗ ngồi và hẹn xe đón gần lối ra nếu được phép.")
    if short and len(sites) > 1:
        lines.append(f"Đoàn rời {sites[0]} lúc nào và cần đến {sites[-1]} trước mấy giờ?")
    if supplied or q != target:
        lines.append("Đây là gợi ý để trao đổi với điều hành. Lịch gốc vẫn giữ nguyên.")
    return dict(result, intent="PLAN_B" if indoor else "ITINERARY", answer="\n\n".join(lines))


# Keep only a canonical area and structured constraints in signed visit context.
_BRIEF_TIME = re.compile(r"\b(?:chỉ |vỏn vẹn |tranh thủ )?(?:có|còn|rảnh|trống|được) (?:khoảng )?(một|hai|ba|bốn|[1-9]\d{0,2}) (tiếng|giờ|phút)( rưỡi)?\b(?! (?:sáng|chiều|tối|đêm|\d))")
_WALK = re.compile(r"\b(?:ông bà|người già|cao tuổi|lớn tuổi|đi bộ chậm|ngồi nghỉ|ngại đi bộ|nghỉ chân)\b")
_RAIN_ALT = re.compile(r"\b(?:lỡ|nếu|giả sử|phòng khi|nhỡ)\b.*\bmưa\b")
_VISIT_SKIP = re.compile(r"\b(?:bão|giông|dông|ngập|lũ|sạt lở|cảnh báo|mưa lớn|nguy hiểm|cấp cứu|bệnh|tai nạn|dị ứng|đau|té|ngã|xe lăn|giá|vé|giờ mở|mở cửa|đóng cửa|dự báo|thời tiết|an toàn|thuyền|tàu|sân bay|ga|bến xe|ngày|mấy giờ|đặt chỗ|chuyến bay|xe điện|lạc đoàn|ăn|nhà hàng|khách sạn|lịch sử|thuyết minh)\b")
_LAKE = "https://lamdong.gov.vn/sites/dulich/danh-lam-thang-canh/SitePages/Ho-Xuan-Huong.aspx"
_HP_CENTRE = "https://giavien.haiphong.gov.vn/tin-hoat-dong/khai-mac-pho-di-bo-phat-trien-kinh-te-dem-tai-trung-tam-thanh-pho-hai-phong-956437"
_MEAL_DEADLINE = re.compile(r"\btrước (?:giờ |khi |lúc )?(?:ăn|dùng bữa|bữa) (sáng|trưa|tối)\b")
_SHELTER = re.compile(r"\b(?:tránh nắng|trú nắng|tránh nóng|trốn nắng)\b")
_NEARBY = re.compile(r"\b(?:gần|quanh|ở) (?:đây|đấy|đó|chỗ đó|khu này)\b")


def short_visit(message, context, locations):
    """Select one existing site and adapt pacing, without inferring live conditions."""
    if not message or len(message)>280 or context.get("journey_id"):
        return
    q = compact(message)
    # A meal deadline is a scheduling constraint, not a restaurant request.
    deadline = _MEAL_DEADLINE.search(q)
    if _VISIT_SKIP.search(_MEAL_DEADLINE.sub(" ", q)):
        return
    rain = bool(_RAIN_ALT.search(q))
    indoor = bool(rain or _INDOOR.search(q) or _SHELTER.search(q))
    if "mưa" in q and not rain and not re.search(r"\b(?:tránh|trú) mưa\b", q):
        return
    pace = bool(_WALK.search(q) or _PACE.search(q))
    time = _BRIEF_TIME.search(q)
    previous = context.get("reference_scope") or {}
    if not previous.get("short_visit"):
        previous = {}
    areas = {n for n in _NOTES if re.search(r"\b"+re.escape(n.lower())+r"\b",q)}
    explicit = {_ALIASES.get(p.get("name"),p.get("name")) for p in locations if isinstance(p,dict) and p.get("name")}
    if len(areas)>1 or len(explicit)>1 or not (pace or indoor or time):
        return
    if areas:
        area = next(iter(areas))
        if explicit and area not in explicit:
            return
        if not re.search(r"\b(?:đi đâu|đi thế nào|gợi ý|tham quan|ghé|đi bộ|điểm nào|xem gì|ngắm|dạo|đi sao|nghỉ chân|chọn điểm|nên đi|đi chơi|chỗ nào|nơi nào|tìm chỗ|phương án b)\b",q):
            return
        previous = {}
    else:
        area = previous.get("name")
        continuing = _NEARBY.search(q) or re.search(
            r"\b(?:lúc đó|khi đó|trong số đó|chỗ nào|giữ lại|đổi sang|nếu chỉ còn|nếu mưa|lỡ mưa|khi trời mưa|phương án b|phương án dự phòng)\b", q)
        if not area or explicit or not continuing:
            return
    if area not in _NOTES:
        return
    minutes = previous.get("minutes")
    if time:
        n = int(time[1]) if time[1].isdigit() else {"một":1,"hai":2,"ba":3,"bốn":4}[time[1]]
        minutes = n if time[2]=="phút" else 60*n+(30 if time[3] else 0)
        if not 15<=minutes<=240 or (time[2]=="phút" and time[3]):
            return
    gentle = pace or previous.get("gentle",False)
    theatre = area == "Hải Phòng" and bool(
        previous.get("theatre") or re.search(r"\b(?:nhà hát|trung tâm|quảng trường|dải vườn hoa)\b", q))
    walk = theatre and minutes and not indoor
    meal = deadline[1] if deadline else previous.get("meal")
    limit = f" trước giờ ăn {meal}" if meal else ""
    note = _NOTES[area]
    source = note.source
    lines = []
    if indoor:
        if rain:
            lines.append(f"Nếu trời mưa ở {area}, cho đoàn trú ở nơi khô ráo và an toàn gần nhất trước.")
        budget = f"Với {minutes} phút{limit} ở {area}" if minutes else f"Ở {area}"
        origin = "Quảng trường Nhà hát" if theatre else "điểm hẹn"
        lines.append(f"{budget}, chỉ nên ghé một điểm trong nhà là {note.indoor}.")
        lines.append(f"Kiểm tra đường đi từ {origin} và gọi xác nhận giờ mở cửa, chỗ ngồi và khả năng đón đoàn trước khi đi.")
    elif walk:
        source = _HP_CENTRE
        lines.append(f"Với {minutes} phút{limit} ở Hải Phòng, hẹn cả đoàn tại Quảng trường Nhà hát thành phố. "
                     "Ngắm mặt tiền Nhà hát và chụp ảnh từ quảng trường.")
        if minutes >= 60 and not gentle:
            lines.append("Nếu còn đủ giờ, đi bộ một đoạn theo dải vườn hoa trung tâm rồi quay lại quảng trường. "
                         "Chỉ đi theo lối dành cho người đi bộ và theo biển báo tại chỗ.")
            lines.append("Trừ thời gian đến điểm hẹn tiếp theo và khoảng dự phòng. Dùng tối đa một nửa quỹ giờ còn lại cho lượt đi.")
        else:
            lines.append("Ở ngay quảng trường để còn thời gian tập hợp đoàn và đến điểm hẹn tiếp theo.")
    else:
        place = _first_stop({},[area])
        if area == "Đà Lạt":
            place, source = "Hồ Xuân Hương",_LAKE
        if minutes:
            lines.append(f"Với {minutes} phút ở {area}, chỉ giữ một điểm là {place} nếu ở gần, tránh mất giờ chuyển điểm.")
        else:
            lines.append(f"Ở {area}, nên dành buổi tham quan cho một điểm là {place}.")
        if area == "Đà Lạt":
            lines.append("Chọn một đoạn ven hồ ngay trung tâm để ngắm cảnh và chụp ảnh, quay lại cùng đường thay vì đi hết vòng hồ.")
        elif area == "Hội An":
            lines.append("Chọn một đoạn ngắn trong phố cổ gần lối vào đoàn đang đứng. Hẹn gặp lại tại chính lối đó.")
    if gentle:
        lines.append("Cho người đi chậm chọn nhịp, bố trí người đi cùng và chỗ ngồi nghỉ gần lối vào. Xác nhận trước với điểm đón về bậc thềm và ghế nghỉ.")
    if minutes and not walk:
        lines.append("Trừ thời gian đi và về cùng khoảng dự phòng trước khi rời điểm đón. Nếu thời gian còn lại không đủ, hãy ở gần điểm hẹn.")
    return {"ok":True,"intent":"DESTINATION","data_status":"REFERENCE","field_task":"SHORT_VISIT",
            "places":[],"days":[],"subjects":[{"entity_type":"PLACE","name":area}],
            "guide_sources":[source],"answer":" ".join(lines),
            "reference_scope":{"name":area,"short_visit":True,"minutes":minutes,"gentle":gentle,
                               "theatre":theatre,"meal":meal}}
