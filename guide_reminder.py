"""Draft a single meeting reminder from explicit details. Never schedule or send."""
import re
import unicodedata

_REQUEST = re.compile(r"\b(?:soan|viet|tao|nhan tin|nhac (?:doan|khach|ca nha)|thong bao|write|draft|compose|remind|reminder)\b")
_MEETING = re.compile(r"\b(?:tap trung|co mat|gap (?:nhau|lai)|diem hen|gio hen|len xe|meet(?:ing)?|gather(?:ing)?|assemble|regroup)\b")
_CLOCK = re.compile(
    r"(?<![\w:/.-])(?P<h>[01]?\d|2[0-3])"
    r"(?::(?P<m>\d{2})|\s*(?:gio|h)(?:\s*(?P<vm>\d{1,2})(?:\s*phut)?)?|(?=\s*[ap]\.?m\b))"
    r"(?:\s*(?P<ampm>[ap])\.?m\.?)?(?![\w:/-])"
)
_DAYS = {
    "ngay mai": ("ngày mai", "tomorrow"), "mai": ("ngày mai", "tomorrow"),
    "hom nay": ("hôm nay", "today"), "nay": ("hôm nay", "today"),
    "ngay kia": ("ngày kia", "the day after tomorrow"),
    "tomorrow": ("ngày mai", "tomorrow"), "today": ("hôm nay", "today"),
    "the day after tomorrow": ("ngày kia", "the day after tomorrow"),
}
_PERIODS = {
    "sang": ("sáng", "morning"), "chieu": ("chiều", "afternoon"),
    "toi": ("tối", "evening"), "trua": ("trưa", "noon"),
    "morning": ("sáng", "morning"), "afternoon": ("chiều", "afternoon"),
    "evening": ("tối", "evening"), "tonight": ("tối nay", "tonight")
}
_PLACES = (
    (r"(?:sanh (?:khach san|ks)|(?:the )?hotel lobby)", "tại sảnh khách sạn", "in the hotel lobby"),
    (r"(?:sanh le tan|(?:the )?reception desk)", "tại quầy lễ tân", "at reception"),
    (r"(?:sanh|(?:the )?lobby)", "tại sảnh", "in the lobby"),
    (r"(?:bai (?:do|dau|giu) xe|(?:the )?(?:car park|parking lot))", "tại bãi đỗ xe", "in the parking lot"),
    (r"(?:tren xe|on (?:the )?(?:bus|coach))", "trên xe", "on the bus"),
    (r"(?:xe(?: du lich| buyt)?|(?:the )?(?:bus|coach))", "tại xe", "by the bus"),
    (r"(?:cong chinh|(?:the )?main gate)", "tại cổng chính", "at the main gate"),
    (r"(?:cua chinh|(?:the )?main entrance)", "tại cửa chính", "at the main entrance"),
    (r"(?:cong|gate)(?: (?:so|number))? (?P<id>[a-z]?\d{1,3}[a-z]?|[a-z])", "tại cổng {}", "at gate {}"),
    (r"(?:cong|(?:the )?gate)", "tại cổng", "at the gate"),
)
_PLACE = re.compile(r"\b(?:" + "|".join(row[0] for row in _PLACES) + r")\b")
# Strict residue check after structured fields. Unknown constraints must go to
# another handler instead of disappearing from an apparently complete draft.
_FILLER = re.compile(
    r"\b(?:vui long|hay|giup|ho|minh|toi|anh|em|ban|cho|mot|1|cau|dong|ngan gon|ngan|gon|lich su|than thien|"
    r"soan|viet|tao|loi|mau|tin nhan|tin|nhan|thong bao|nhac nho|nhac|gui|doan khach|doan|khach|ca nha|"
    r"huong dan vien|hdv|du lich|zalo|luc|vao|tai|o|hen|de|ca doan|dung gio|dung|nhe|bang|tieng|viet nam|song ngu|va|"
    r"write|draft|compose|please|a|one|short|brief|polite|friendly|line|sentence|message|notice|reminder|"
    r"remind|reminding|guests|everyone|group|tourists|tour|the|for|to|at|in|on|by|english|vietnamese|and|bilingual)\b"
)


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.lower().replace("Đ", "đ"))
                   if not unicodedata.combining(c)).replace("đ", "d")


def timed_reminder(message: str) -> str | None:
    if not isinstance(message, str) or not message or len(message) > 500:
        return None
    raw = " ".join(unicodedata.normalize("NFC", message).split())
    q = _fold(raw)
    if not _REQUEST.search(q) or not _MEETING.search(q):
        return None
    english = bool(re.search(r"\b(?:tieng anh|english)\b", q) or
                   re.search(r"\b(?:write|compose|draft|reminder|remind)\b", q) and "vietnamese" not in q)
    both = bool(re.search(r"\b(?:song ngu|bilingual|viet[- /]+anh|anh[- /]+viet|tieng viet va tieng anh)\b", q))
    limit = re.search(r"\b(khong qua|toi da|duoi|at most|no more than|under) (\d{1,3}) (?:tu|words?)\b", q)
    if limit:
        q = q[:limit.start()] + " " * len(limit[0]) + q[limit.end():]
    if re.search(r"\b(?:truoc|sau|doi|hoan|khong|muon|cham nhat|before|after|until|instead|by \d|not|cancel)\b", q.replace("the day after tomorrow", "")):
        return None
    clocks = list(_CLOCK.finditer(q))
    if len(clocks) > 1:
        return None
    if "tôi" in raw.lower():
        # Preserve all other field positions while distinguishing tôi / tối.
        for match in re.finditer(r"\btôi\b", raw, re.I):
            q = q[:match.start()] + "   " + q[match.end():]
    rest = _CLOCK.sub(" ", q)
    days = re.findall(r"\b(?:" + "|".join(_DAYS) + r")\b", rest)
    periods = re.findall(r"\b(?:" + "|".join(_PERIODS) + r")\b", rest)
    if len(days) > 1 or len(periods) > 1:
        return None
    day, period = days[0] if days else "", periods[0] if periods else ""
    if day and period == "tonight":
        return None
    for term in (day, period):
        if term:
            rest = re.sub(r"\b" + term + r"\b", " ", rest)
    places = list(_PLACE.finditer(rest))
    if len(places) > 1:
        return None
    # Do not accidentally infer a bus location from the action "lên xe".
    if re.search(r"\blen xe\b", rest):
        return None
    residue = _FILLER.sub(" ", _MEETING.sub(" ", _PLACE.sub(" ", rest)))
    if re.search(r"[^\s.,!?:;\-–/]", residue):
        return None
    if not clocks:
        return "What time should the group meet?" if english else "Đoàn mình tập trung lúc mấy giờ?"
    clock = clocks[0]
    hour, minute = int(clock["h"]), int(clock["m"] or clock["vm"] or 0)
    if minute > 59 or (clock["ampm"] and not 1 <= hour <= 12):
        return None
    if clock["ampm"]:
        hour = hour % 12 + (12 if clock["ampm"] == "p" else 0)
    if period in ("chieu", "toi", "afternoon", "evening", "tonight", "trua", "noon"):
        if clock["ampm"] == "a" or hour == 0:
            return None
        if hour < 12:
            hour += 12
    if period in ("sang", "morning") and hour >= 12:
        return None
    if not places:
        return "Where should the group meet?" if english else "Đoàn mình tập trung ở đâu?"
    match = places[0]
    _, vi, en = next(row for row in _PLACES if re.fullmatch(row[0], match[0]))
    label = (match["id"] or "").upper()
    stamp = f"{hour:02d}:{minute:02d}"
    vi_day, en_day = _DAYS.get(day, ("", ""))
    if period == "tonight":
        vi_day, en_day = _PERIODS[period]
    viet = f"Kính mời quý khách tập trung {vi.format(label)} lúc {stamp} {vi_day}".rstrip() + "."
    eng = f"Please meet {en.format(label)} at {stamp} {en_day}".rstrip() + "."
    answer = viet + "\n" + eng if both else eng if english else viet
    if limit:
        max_words = int(limit[2]) - int(limit[1] in {"duoi", "under"})
        if len(answer.split()) > max_words:
            return None
    return answer
