"""Closed grammatical alternatives for single, static Vietnamese FAQ requests.

A frame identifies the requested attribute and the ordered text in each role.
It grants no identity, evidence or publication rights. The caller must separately
check uniqueness, resolved subjects and a traceable, complete ledger response.
"""
import re
import unicodedata


# Reject extra constraints before parsing. Do not strip accents, punctuation,
# dates or numbers in a captured name to make it fit another question.
_BLOCKED = re.compile(
    r"\b(?:không|chưa|chẳng|đừng|trừ|ngoại trừ|bỏ qua|thay vì|phủ nhận|sai|trái với|"
    r"và|hay|hoặc|cũng như|đồng thời|so sánh|khác nhau|"
    r"giá|mua|bán|vé|đặt chỗ|đặt phòng|mở cửa|đóng cửa|vận chuyển|"
    r"thời tiết|nguy hiểm|an toàn|cảnh báo|đường đi|lịch trình|số điện thoại|"
    r"địa chỉ|liên hệ|đặt tour|đặt vé|sức khỏe|dị ứng|thuyết minh|quảng cáo|"
    r"hôm nay|ngày mai|gần đây|hiện nay|hiện tại|mới nhất|sắp tới|bây giờ|"
    r"(?:tuần|tháng|năm|mùa) (?:sau|nay|tới))\b")
_EXTRA = re.compile(r"\b(?:sao|ai|gì|nào|mấy|bao nhiêu|đâu|bao giờ|bao lâu)\b")
_PREFIX = re.compile(r"^(?:xin hỏi|cho (?:mình|tôi|em|anh|chị) hỏi),? ")
# A trailing syllable can be part of a place name (e.g. Mường Nhé).
# Strip a particle only after a question word. Do not normalize a proper
# name to lowercase before testing for a conversational particle.
_END = re.compile(r"\b((?i:gì|nào|sao|đâu|ai|nhiêu|thế)) (?:vậy em|vậy|nhỉ|ạ|nhé)$")

# Alternatives are complete grammatical forms. Input captured as the subject
# cannot be swapped with the agent, material or location. Keep the event verb
# for year questions: inauguration and construction are different attributes.
_YEAR = r"năm (?:nào|bao nhiêu|mấy)"
_EVENT = (r"(?P<event>được (?:xây dựng|xây|khởi công|khánh thành|trùng tu|tôn tạo|"
          r"thành lập|công nhận|xếp hạng di tích quốc gia(?: đặc biệt)?))")
_FORMS = {
    "name": (
        r"(?!(?:ngọn )?(?:đồi|núi) (?:đặt|có) |hai (?:dòng|con) sông bao lấy vùng đất xây )"
        r"{x} (?:có tên|tên|được gọi|gọi)(?: là)? gì",
        r"tên (?:gọi )?của {x} là gì",
    ),
    "meaning": (
        r"{x} (?:có|mang) ý nghĩa gì",
        r"ý nghĩa của {x} là gì",
    ),
    "definition": (
        r"{x} (?<!ý )(?:có )?nghĩa (?:là )?gì",
    ),
    "cause": (
        r"(?:vì sao|tại sao|do đâu mà|vì lý do gì) {x}",
        r"{x} là (?:do đâu|vì sao|tại sao)",
    ),
    "description": (
        r"{x} (?:như thế nào|ra sao|thế nào)",
    ),
    "method": (
        r"{x} bằng cách nào",
        r"(?:làm sao|làm thế nào|bằng cách nào) để {x}",
    ),
    "purpose": (
        r"{x} (?:nhằm mục đích gì|để làm gì)",
    ),
    "material": (
        r"{x} (?:được )?làm (?:bằng|từ) (?:(?:vật liệu|chất liệu) )?(?:gì|nào)",
        r"(?:vật liệu|chất liệu) (?:dùng )?để làm {x} là gì",
    ),
    "person": (
        r"(?:ai là người|ai|người nào) (?!được (?:phụng )?thờ ){x}",
        r"người {x} là ai",
    ),
    "attribution": (
        r"{x} (?:do|được) ai (?P<action>thiết kế|xây dựng|sáng tác|sáng lập|sáng tạo|chế tác)",
        r"{x} được (?P<action>thiết kế|xây dựng|sáng tác|sáng lập|sáng tạo|chế tác) bởi ai",
    ),
    "worship": (
        r"{x} (?:phụng )?thờ (?:ai|vị nào)",
        r"(?:ai|vị nào) được (?:phụng )?thờ (?:ở|tại) {x}",
    ),
    "main_worship": (
        r"{x} (?:phụng )?thờ (?:ai|vị nào) là chính",
        r"(?:ai|vị nào) được thờ chính (?:ở|tại) {x}",
    ),
    "location": (
        r"{x} (?:nằm |tọa lạc )?ở (?:đâu|chỗ nào)",
    ),
    "landform": (
        r"{x} nằm trên (?:ngọn )?(?P<land>đồi|núi) nào",
        r"(?:ngọn )?(?P<land>đồi|núi) (?:đặt|có) {x} (?:tên|gọi) (?:là )?gì",
    ),
    "rivers": (
        r"{x} nằm giữa hai (?:dòng|con) sông nào",
        r"hai (?:dòng|con) sông bao lấy vùng đất xây {x} tên (?:là )?gì",
    ),
    "event": (
        r"{x} (?P<link>gắn với|ghi dấu) sự kiện (?:nào|gì)",
    ),
    "named_place": (
        r"{x} (?:nằm |tọa lạc )?(?:ở|tại) (?P<level>tỉnh|thành phố|xã|phường|huyện|quận) nào",
        r"{x} thuộc (?P<level>tỉnh|thành phố|xã|phường|huyện|quận) nào",
    ),
    "count": (
        r"{x} (?:có|gồm|bao gồm) (?:tất cả )?(?:mấy|bao nhiêu) {y}",
        r"số lượng {y} (?:ở|tại) {x} là bao nhiêu",
    ),
    "year": (
        "{x} " + _EVENT + " (?:vào )?" + _YEAR,
        "(?:vào )?" + _YEAR + " {x} " + _EVENT,
    ),
    "highlight": (
        r"{x} có (?:nét |điểm )?gì nổi bật",
    ),
    "inscription": (
        r"{x} được unesco ghi danh (?:là |vào danh sách )?di sản thế giới (?:vào )?" + _YEAR,
        r"unesco ghi danh {x} (?:là |vào danh sách )di sản thế giới (?:vào )?" + _YEAR,
        "(?:vào )?" + _YEAR + r" {x} được unesco ghi danh (?:là |vào danh sách )?di sản thế giới",
        "(?:vào )?" + _YEAR + r" unesco ghi danh {x} (?:là |vào danh sách )di sản thế giới",
    ),
    "historic_names": (
        r"{x} có những tên gọi nào qua các thời (?:kỳ|kì)",
        r"{x} (?:ngày trước|trước đây) gọi là gì, về sau đổi tên thế nào",
        r"qua các thời (?:kỳ|kì),? {x} (?:từng )?(?:có những tên nào|được gọi bằng những tên nào)",
    ),
    "proposal": (
        r"{x} (?:đã|từng) gợi ý gì cho (?P<feature>kiến trúc|trang trí|thiết kế) {y}",
        r"{x} (?:đã|từng) góp ý đưa nét (?P<feature>kiến trúc|trang trí|thiết kế) nào vào {y}",
    ),
    "craft": (
        r"(?:ở|tại) {x}, (?:người|bà con) {y} (?:còn )?(?:gìn giữ|lưu truyền) "
        r"(?:nghề thủ công nào|nghề gì làm bằng tay)",
    ),
    "species": (
        r"ngư dân {x} (?:kính )?gọi loài vật nào là {y}",
        r"(?:bà con đi biển|ngư dân) {x} nhắc đến {y} là đang nói con gì",
    ),
    "parts": (
        r"{x} (?:có|gồm|bao gồm) những (?:bộ phận|thành phần) nào",
    ),
    "historic_use": (
        r"trước khi (?:trở thành|là) {x}, {y} (?:từng )?dùng (?:vào việc gì|để làm gì|làm gì)",
        r"{y} (?:từng )?dùng (?:vào việc gì|để làm gì|làm gì) trước khi (?:trở thành|là) {x}",
    ),
}


def _compile(pattern):
    # Slots have explicit separators and a finite number of words. A comma
    # between roles may be consumed only where the grammar supplies one.
    slot = r"(?P<%s>[^\W_]+(?:[ -][^\W_]+){0,23}?)"
    return re.compile(pattern.format(x=slot % "x", y=slot % "y"))


_RULES = tuple((tag, _compile(pattern)) for tag, options in _FORMS.items() for pattern in options)


def _frame(value):
    if (not isinstance(value, str) or not 8 <= len(value) <= 240
            or any(unicodedata.category(c).startswith("C") for c in value)):
        return None
    text = " ".join(unicodedata.normalize("NFC", value).split()).removesuffix("?").strip()
    text = _END.sub(r"\1", text).lower()
    if _BLOCKED.search(text):
        return None
    text = _PREFIX.sub("", text)
    found = None
    for tag, pattern in _RULES:
        match = pattern.fullmatch(text)
        if match:
            slots = match.groupdict()
            if any(_EXTRA.search(s) for s in slots.values()):
                continue
            # Keep the explicit action when switching between an active
            # authorship question and a passive attribution question.
            if tag == "attribution":
                tag, slots = "person", {"x": slots["action"] + " " + slots["x"]}
            key = (tag, tuple(sorted(slots.items())))
            if found is not None and key != found:
                return None
            found = key
    return found


def equivalent(query, canonical):
    """Both wordings must parse uniquely and retain the same content slots."""
    candidate = _frame(query)
    return candidate is not None and candidate == _frame(canonical)
