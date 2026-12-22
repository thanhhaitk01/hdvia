"""Deterministic, bounded table and group allocation with an explicit capacity."""
import re
import unicodedata

_N = r"([1-9][0-9]{0,3})"
_UNIT = r"(?:nhóm|tốp|bàn)"
_LIMIT = r"(?:tối đa|nhiều nhất|không quá|không vượt quá|tối đa là)"
_SEATS = r"(?:người|khách|chỗ|ghế|suất)"
_CAP = re.compile(
    rf"\b(?:{_LIMIT}\s+|(?:mỗi|một)\s+{_UNIT}\s+(?:(?:có|ngồi|chứa|xếp|được|cho|là)\s+)*(?:{_LIMIT}\s+)?"
    rf"|{_UNIT}\s+){_N}\s*{_SEATS}\b"
    rf"|\b{_N}\s*{_SEATS}\s*(?:/|mỗi|một|trên)\s*{_UNIT}\b"
)
_COUNT = re.compile(rf"\b{_N}\s*(khách|người|thành viên|hdv|hướng dẫn viên|lái xe|tài xế|phụ xe)\b")
_UNCERTAIN = re.compile(
    r"\b(?:không ăn|không dùng|không tham gia|không ngồi|không tính|không đi|không cần|không đặt|"
    r"ngoại trừ|trừ|bớt|riêng|ngồi ngoài|trong đó|bao gồm|đã gồm|đã tính|chưa tính|ăn ngoài|ăn chỗ khác|ăn sau|ăn trước|thay vì|"
    r"ít nhất mỗi|mỗi bên|xe khách|trẻ|bé|em nhỏ|người lớn|học sinh|hoặc|khoảng|từ|hơn|gần|tầm|ngoại lệ|tách đoàn|còn lại|"
    r"mưa|nguy hiểm|cấp cứu|bất tỉnh|lạc|mất tích|dị ứng|thực đơn|giá|tiền|phí|chi phí|thời gian|"
    r"ngày|giờ|khởi hành|lịch trình|mỗi đoàn)\b"
)
_ADD = re.compile(r"\+|\b(?:thêm|cộng|ngoài ra|cùng với)\b")
_STAFF = re.compile(r"\b(?:hdv|hướng dẫn viên|lái xe|tài xế|phụ xe)\b")


def capacity_reply(q, party=None):
    """Return a minimum balanced split, or decline mixed/ambiguous arithmetic."""
    if not isinstance(q, str) or len(q) > 400:
        return
    text = " ".join(unicodedata.normalize("NFC", q).casefold().split())
    kinds = set(re.findall(rf"\b{_UNIT}\b", text))
    if len(kinds) != 1 or _UNCERTAIN.search(text):
        return
    unit = kinds.pop()
    if not re.search(r"\b(?:chia|xếp|mấy|bao nhiêu|cần|đặt|tính|bố trí|phân)\b", text):
        return
    limits = list(_CAP.finditer(text))
    if len(limits) != 1:
        return
    limit = limits[0]
    cap = int(limit[1] or limit[2])
    remaining = text[:limit.start()] + " " + text[limit.end():]
    if re.search(r"\b(?:ít nhất|tối thiểu|cỡ)\s+[0-9]", remaining) or re.search(r"[−-]\s*\d", text):
        return
    counts = list(_COUNT.finditer(remaining))
    residue = _COUNT.sub(" ", remaining)
    if re.search(r"\d|\b(?:bớt|trừ|tách|vắng|nghỉ ăn|bỏ bữa|không|chưa|xe)\b", residue) or _STAFF.search(residue):
        return
    guest_types = ("khách", "người", "thành viên")
    if not counts:
        total = party.get("guests") if isinstance(party, dict) else None
        if type(total) is not int or not 1 <= total <= 9999 or _ADD.search(remaining):
            return
    else:
        if counts[0][2] not in guest_types or _ADD.search(remaining[:counts[0].start()]):
            return
        total = int(counts[0][1])
        if _ADD.search(remaining[counts[-1].end():]) and not re.search(r"\bđặt thêm\b", remaining):
            return
    participating = re.search(r"\b(?:đều ăn|cùng ăn|ăn cùng|ăn chung|cũng ăn|đều dùng bữa|đều ngồi|cùng tham gia)\b", text)
    for before, after in zip(counts, counts[1:]):
        join = remaining[before.end():after.start()].strip(" ,;.")
        staff = after[2] not in guest_types
        explicit = _ADD.search(join)
        if not explicit and not (participating and staff and counts[0][2] == "khách" and join in {"", "và"}):
            return
        total += int(after[1])
    n = (total + cap - 1) // cap
    low, extra = divmod(total, n)
    split = f"{n - extra} {unit} {low} người"
    if extra:
        split = f"{extra} {unit} {low + 1} người và " + split
    summary = f"Cần ít nhất {n} {unit} cho {total} người, tối đa {cap} người mỗi {unit}. Có thể chia thành {split}."
    if unit == "bàn":
        spare = n * cap - total
        summary += f" Còn dư {spare} chỗ." if spare else " Vừa đủ chỗ."
    return summary
