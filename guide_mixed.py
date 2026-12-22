"""Separate the sourced subject of a talk from an unconfirmed operational decision."""
import re
import unicodedata

from guide_heritage import heritage_reference
from guide_operations import _EMERGENCY

_SPLIT = re.compile(r"\s*(?:\b(?:và|rồi|còn|sau đó)\b|[.,?!;])\s*", re.I)
_EXTRA = re.compile(
    r"\d|\b(?:mưa|bão|cấm|ngập|gió|lũ|cháy|lạc|sạt lở|sóng|mắc kẹt|thiếu|áo phao|tai nạn|"
    r"giá|vé|phí|đặt|dị ứng|nguy hiểm|lịch trình|dịch sang|tiếng anh|cảnh báo|khẩn cấp|đổi lịch)\b"
)
_FRAME = re.compile(
    r"\b(?:cho biết|cho mình biết|cho tôi biết|xem|mình|tôi|hỏi|muốn biết|xin|thì|nhé|nhỉ|được|phép|"
    r"sáng|trưa|chiều|tối|mai|nay|ngày|hôm|bây giờ|mấy giờ|lúc nào|khi nào|giờ nào|giờ|nào|"
    r"có|còn|không|chứ|chưa|khách|cả đoàn|đoàn|đi|đưa|lên|vào|ở|tại|của|cho|gì|ra sao|thế nào)\b"
)
_SAIL = re.compile(r"\b(?:tàu du lịch|tàu thủy|tàu|thuyền|du thuyền|xuất bến|rời bến|ra khơi|chạy)\b")
_SHOW = re.compile(r"\b(?:lịch biểu diễn|buổi diễn|suất diễn|suất hát|biểu diễn|lịch diễn|nhà hát|sân khấu)\b")
_BAY = "https://dulichso.quangninh.gov.vn/article/tau-ra-dao-bi-dung-vi-bao-hoac-bien-dong-phai-lam-gi-truoc-tien-66f"
_STAGE = {"Dân ca Quan họ Bắc Ninh", "Xòe Thái", "Nhã nhạc cung đình Huế",
          "Ca trù", "Đờn ca tài tử Nam Bộ", "Ví, Giặm Nghệ Tĩnh"}


def mixed_check(message):
    """Two clauses, one subject. A second place or unsupported detail blocks composition."""
    if not isinstance(message, str) or len(message) > 380:
        return
    text = " ".join(unicodedata.normalize("NFC", message).lower().split())
    if _EXTRA.search(text) or _EMERGENCY.search(text):
        return
    if not (_SHOW.search(text) or _SAIL.search(text)):
        return
    for join in _SPLIT.finditer(text):
        right = text[join.end():].strip(" ,.!?")
        if not right:
            continue
        left = heritage_reference(text[:join.start()].strip(" ,.!?"))
        if not left:
            continue
        name = left["subjects"][0]["name"]
        sources = list(left["guide_sources"])
        if (name == "Vịnh Hạ Long" and re.search(r"\b(?:tàu|thuyền)\b", right)
                and re.search(r"\b(?:rời bến|xuất bến|ra khơi)\b", right)):
            other = _SAIL.sub(" ", right)
            decision = ("Chưa xác nhận được phép xuất bến. Trước khi đưa đoàn lên tàu, hãy hỏi cảng vụ "
                        "và đơn vị vận hành về đúng bến, tuyến, giờ khởi hành và thông báo tạm dừng. "
                        "Nếu chưa rõ, giữ đoàn trên bờ.")
            sources.append(_BAY)
        elif name in _STAGE and _SHOW.search(right) and re.search(r"\b(?:diễn|suất hát)\b", right):
            # Allow a repeat of the same performance name, never a second genre.
            other = _SHOW.sub(" ", right).replace(name.lower(), " ")
            if name == "Dân ca Quan họ Bắc Ninh":
                other = other.replace("dân ca quan họ", " ").replace("quan họ", " ")
            decision = ("Mình chưa xác minh được lịch biểu diễn. Hãy liên hệ trực tiếp với "
                        + ("nhà hát" if "nhà hát" in right else "đơn vị tổ chức")
                        + " để hỏi ngày diễn, giờ bắt đầu, địa điểm và khả năng đón đoàn trước khi hẹn khách.")
        else:
            continue
        if _FRAME.sub(" ", other).strip(" ,.!?"):
            continue
        return dict(ok=True, intent="SERVICE", field_task="MIXED_CHECK", data_status="UNKNOWN",
                    answer=decision + "\n\nLời dẫn cho đoàn\n" + left["answer"],
                    guide_sources=sources, sources=sources, guide_choices=[], subjects=left["subjects"],
                    days=[], places=[], predicted_questions=[])
