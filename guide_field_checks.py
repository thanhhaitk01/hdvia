"""Verification channels for guides. No network calls or live permissions.

Reference pages checked on 2026-12-22. The site menu, price sheet and weather
pages identify who to ask. Never extract a current price or forecast here.
"""
import re
import unicodedata

from guide_operations import _EMERGENCY

_COACH = "https://xaydungchinhsach.chinhphu.vn/quy-dinh-ve-bao-dam-trat-tu-an-toan-giao-thong-duong-bo-voi-xe-o-to-khach-119241220154402691.htm"
_STOP = "https://xaydungchinhsach.chinhphu.vn/luat-trat-tu-an-toan-giao-thong-duong-bo-quy-dinh-dung-xe-do-xe-119241219154518756.htm"
_WATER = "https://congan.ninhbinh.gov.vn/mot-so-khuyen-cao-bao-dam-an-toan-khi-tham-gia-du-lich-tren-song-nuoc"
_DEPARTURE = "https://bvhttdl.gov.vn/khanh-hoa-siet-chat-dam-bao-an-toan-du-lich-tren-vinh-nha-trang-20250722090341346.htm"
_WEATHER = "https://nchmf.gov.vn/"
_MARBLE = "https://nguhanhson.org/"

# A bare "Văn Miếu" does not identify the Hanoi institution.
_TICKET_OFFICES = (
    (r"văn miếu(?:\s*[-–—]\s*| )quốc tử giám|văn miếu (?:ở |tại )?hà nội",
     "Trung tâm Hoạt động Văn hóa Khoa học Văn Miếu – Quốc Tử Giám",
     "https://vanmieu.gov.vn/vi/visitor-information"),
    (r"hoàng thành thăng long", "Trung tâm Bảo tồn Di sản Thăng Long – Hà Nội",
     "https://hoangthanhthanglong.vn/gioi-thieu/"),
    (r"dinh độc lập", "Ban quản lý Di tích lịch sử Dinh Độc Lập",
     "https://dinhdoclap.gov.vn/lien-he/"),
    (r"ngũ hành sơn|thủy sơn (?:và |với )?động âm phủ", "Ban Quản lý Di tích Danh thắng Ngũ Hành Sơn",
     _MARBLE),
)

_OTHER = re.compile(
    r"\b(?:gặp nạn|đang lái|mất tầm nhìn|cứu nạn|cứu người|sạt lở|lở đất|đá rơi|ngập|lũ|bão|"
    r"cháy|hỏa hoạn|khẩn cấp|lạc đoàn|đi lạc|khách lạc|thất lạc|mất liên lạc|đau tim|đột quỵ|"
    r"ngộ độc|dị ứng|cấm biển|lệnh cấm|quá tải|từ chối|không chịu|thiếu|không đủ|không mặc|"
    r"không có áo phao|đã rời bến|bị lật|sóng lớn|gió mạnh|vỡ|hỏng|hư hại|bị trượt|"
    r"lịch trình|soạn|thuyết minh|giới thiệu|dịch sang|tiếng anh|tin nhắn|hợp đồng|đặt vé|đổi vé|hoàn vé|"
    r"đã xác nhận|đã xác minh|đã thông báo|mức phạt|phạt bao nhiêu|điều luật|lưu trú|khách sạn|"
    r"máy bay|tàu hỏa|tàu hoả|tàu điện|vé (?:xe|tàu|phà|thuyền|cáp treo)|mấy giờ|giờ mở cửa)\b"
)
_BOAT = re.compile(r"\b(?:ca ?n[ôo]|xuồng|ghe|thuyền|tàu (?:ra đảo|đi đảo|thủy|thuỷ|du lịch|cao tốc)|phà)\b")
_TRANSFER = re.compile(r"\b(?:đón(?: trả)?|trả|thả) (?:đoàn|khách|hành khách)\b"
                       r"|\b(?:đoàn|khách|hành khách) (?:xuống(?! đèo| dốc| núi)|lên xe)\b")
_SOURCE = re.compile(
    r"\b(?:tra cứu|kiểm tra|tra|xem|tìm|hỏi|xác nhận|xác minh|liên hệ|gọi|đối chiếu|cập nhật)\b"
    r".{0,90}?\b(?:ai|đâu|nào|thế nào|ra sao|ở đâu)\b"
    r"|\b(?:nguồn nào|trang nào|hỏi ai|chỗ hỏi|đầu mối|liên hệ ai|làm sao (?:xác nhận|kiểm tra|tra cứu))\b"
)
_COACH_SIZE = re.compile(r"\b(?:xe|ô tô)(?: khách| du lịch)? ([1-9]\d?) ?chỗ\b")


def _ticket_check(q):
    if not re.search(r"\b(?:giá|bao nhiêu|chi phí|tiền vé|phí tham quan|phí vào cửa|mức thu|mức phí|mức vé)\b", q):
        return
    offices = [(office, url) for aliases, office, url in _TICKET_OFFICES
               if re.search(r"\b(?:" + aliases + r")\b", q)]
    if len(offices) > 1:
        return
    answer = "Mình chưa xác minh được giá vé áp dụng ngày đoàn đến. "
    sources = []
    if offices:
        office, url = offices[0]
        answer += f"Hỏi quầy vé chính thức hoặc liên hệ {office} qua {url}\n\n"
        sources.append(url)
        if url == _MARBLE:
            answer += "Nêu rõ đoàn đi Thủy Sơn, động Âm Phủ hay cả hai. Hỏi riêng phí thang máy nếu sử dụng. "
            sources.append(_MARBLE + "news/thong-tin-can-biet/gia-ve-tham-quan/")
    elif re.search(r"\b(?:tham quan|vào cửa|vào cổng|di tích|bảo tàng|danh thắng|khu du lịch)\b", q):
        answer += "Hỏi quầy vé chính thức hoặc ban quản lý điểm tham quan. "
    else:
        return
    groups = [group for group in ("người lớn", "học sinh", "sinh viên", "trẻ em", "người cao tuổi")
              if group in q]
    audience = ", ".join(groups[:-1]) + " và " + groups[-1] if len(groups) > 1 else next(iter(groups), "từng nhóm khách")
    answer += f"Nêu ngày tham quan, số khách và loại vé. Hỏi riêng mức vé cho {audience}. "
    students = [g for g in groups if g in ("học sinh", "sinh viên")]
    if students:
        cards = " hoặc ".join("thẻ " + g for g in students)
        answer += f"Xác nhận điều kiện áp dụng, có cần {cards} hay giấy tờ nào khác trước khi báo giá cho đoàn."
    else:
        answer += "Xác nhận các khoản thu riêng và giấy tờ cần có nếu xin ưu đãi trước khi báo tổng."
    return answer, sources


def _check(q):
    if _EMERGENCY.search(q) or _OTHER.search(q):
        return
    # The transfer question may include one vehicle size. All other quantities
    # (fares, dates, deadlines, passengers, route numbers) need a specialist.
    sizes = _COACH_SIZE.findall(q)
    if len(sizes) > 1 or re.search(r"\d", _COACH_SIZE.sub("", q)):
        return
    fog = "sương mù" in q
    transfer = bool(_TRANSFER.search(q) and re.search(r"\b(?:xe|ô tô)\b", q))
    boat = bool(_BOAT.search(q))
    marble = "ngũ hành sơn" in q or ("thủy sơn" in q and "động âm phủ" in q)
    ticket = bool(re.search(r"\b(?:vé|phí tham quan|phí vào cửa)\b", q) or (marble and "chi phí" in q))
    if sum((fog, transfer, boat, ticket)) != 1 or (sizes and not transfer):
        return
    if transfer and re.search(r"\b(?:được|cho phép|có nên|đâu|điểm nào|chỗ nào|hợp lệ|có thể)\b", q):
        vehicle = f"xe {sizes[0]} chỗ" if sizes else "xe của đoàn"
        return (
            f"Mình chưa xác minh được {vehicle} có được dừng tại đó hay không. Trước khi hẹn đoàn, "
            "nhờ tài xế kiểm tra biển báo, khung giờ, giới hạn loại xe và chỉ dẫn của người điều tiết. "
            "Hỏi ban quản lý nơi đến về điểm đón trả hợp lệ cho loại xe này. "
            "Nếu chưa rõ, tránh dừng ngay cổng. Chọn điểm đã xác nhận rồi báo khách mốc hẹn và lối đi bộ an toàn.",
            [_COACH, _STOP],
        )
    if (boat and re.search(r"\b(?:trước khi|trước lúc|chuẩn bị|sắp)\b", q)
            and re.search(r"\b(?:rà soát|kiểm tra|chuẩn bị|lưu ý|chú ý|checklist|làm những gì|làm gì)\b", q)
            and not re.search(r"\b(?:giấy tờ|hành lý|dịch vụ|giá|thuốc|tính|thuê|đặt|mua|lịch chạy)\b", q)):
        vessel = "ca nô" if re.search(r"\bca ?n[ôo]\b", q) else "tàu, thuyền"
        return (
            f"Trước khi cho đoàn lên {vessel}, hãy làm ba việc.\n\n"
            "1. Kiểm tra cảnh báo thời tiết. Xác nhận với bến hoặc cảng vụ xem chuyến đi có được phép rời bến theo tuyến và giờ dự kiến không.\n"
            "2. Điểm danh theo danh sách. Cùng thuyền trưởng đối chiếu tổng số người với sức chở được phép.\n"
            "3. Nhờ thuyền viên hướng dẫn an toàn. Kiểm tra từng khách mặc áo phao vừa cỡ, cài đủ khóa và giữ áo suốt chuyến.\n\n"
            "Nếu còn điều kiện chưa bảo đảm, giữ đoàn trên bờ, báo điều hành và hoãn chuyến.",
            [_WATER, _DEPARTURE],
        )
    if not _SOURCE.search(q):
        return
    if fog:
        caveat = ("Ảnh hoặc video trên mạng không cho biết tầm nhìn vào giờ đoàn đi. "
                  if re.search(r"\b(?:ảnh|video|hình chụp|clip)\b", q) else "")
        return (
            caveat + "Mình chưa xác minh được mức độ sương mù trên tuyến vào lúc bạn hỏi. "
            f"Tra mục Thời tiết đất liền 24h của Trung tâm Dự báo khí tượng thủy văn quốc gia tại {_WEATHER}\n\n"
            "Đối chiếu địa bàn, thời điểm phát tin và giờ dự báo. "
            "Trước khi khởi hành, nhờ điều hành và tài xế kiểm tra tầm nhìn thực tế cùng thông báo của đơn vị quản lý đường. "
            "Nếu chưa bảo đảm an toàn, hoãn khởi hành.",
            [_WEATHER],
        )
    if ticket:
        return _ticket_check(q)


def field_check(q: str) -> dict | None:
    """Use the existing low-priority service fallback behind live evidence."""
    if not isinstance(q, str) or not 0 < len(q) <= 380:
        return None
    match = _check(" ".join(unicodedata.normalize("NFC", q).casefold().split()))
    if not match:
        return None
    answer, sources = match
    return dict(ok=True, field_task="SERVICE_CHECK", intent="SERVICE", data_status="UNKNOWN",
                answer=answer, guide_sources=sources, sources=sources, subjects=[], days=[],
                places=[], predicted_questions=[], guide_choices=[])


def field_reply(q: str) -> str | None:
    check = field_check(q)
    return check["answer"] if check else None
