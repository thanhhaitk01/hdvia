"""Deterministic table, group and single-trip passenger allocations."""
import re
import unicodedata

_N = r"([1-9][0-9]{0,3})"
_VEHICLE = r"(?:xe điện|xe trung chuyển|xe buýt|xe du lịch|ô tô|thuyền|xuồng|ghe|ca nô|canô|cano)"
_UNIT = rf"(?:nhóm|tốp|bàn|{_VEHICLE})"
_LIMIT = r"(?:tối đa|nhiều nhất|không quá|không vượt quá|tối đa là)"
_SEATS = r"(?:người|khách|hành khách|chỗ|ghế|suất)"
_CAP = re.compile(
    rf"\b(?:{_LIMIT}\s+|(?:mỗi|một)\s+{_UNIT}\s+(?:(?:có|ngồi|chứa|chở|xếp|được|cho|là)\s+)*(?:{_LIMIT}\s+)?"
    rf"|{_UNIT}\s+){_N}\s*{_SEATS}\b"
    rf"|\b{_N}\s*{_SEATS}\s*(?:/|mỗi|một|trên)\s*{_UNIT}\b"
)
_COUNT = re.compile(rf"\b{_N}\s*(khách|hành khách|người|thành viên|hdv|hướng dẫn viên|lái xe|tài xế|phụ xe)\b")
_UNCERTAIN = re.compile(
    r"\b(?:không ăn|không dùng|không tham gia|không ngồi|không tính|không đi|không cần|không đặt|"
    r"ngoại trừ|trừ|bớt|riêng|ngồi ngoài|trong đó|bao gồm|đã gồm|đã tính|chưa tính|ăn ngoài|ăn chỗ khác|ăn sau|ăn trước|thay vì|"
    r"ít nhất mỗi|mỗi bên|xe khách|trẻ|bé|em nhỏ|người lớn|học sinh|hoặc|khoảng|từ|hơn|gần|tầm|ngoại lệ|tách đoàn|còn lại|"
    r"mưa|nguy hiểm|cấp cứu|bất tỉnh|lạc|mất tích|dị ứng|thực đơn|giá|tiền|phí|chi phí|thời gian|"
    r"áo phao|sóng lớn|cấm biển|quá tải|thuyền trưởng|người lái|lái xuồng|người chèo|thuyền viên|"
    r"ngày|giờ|khởi hành|lịch trình|mỗi đoàn)\b"
)
_ADD = re.compile(r"\+|\b(?:thêm|cộng|ngoài ra|cùng với)\b")
_STAFF = re.compile(r"\b(?:hdv|hướng dẫn viên|lái xe|tài xế|phụ xe)\b")


def _vehicle_delta(text, party, memory):
    if not isinstance(party, dict):
        return
    unit = party.get("ride_unit")
    guests, cap = party.get("ride_guests"), party.get("ride_limit")
    guides = party.get("ride_guides", 0)
    if (not isinstance(unit, str) or not re.fullmatch(_VEHICLE, unit)
            or any(type(i) is not int or not 1 <= i <= 9999 for i in (guests, cap))
            or type(guides) is not int or not 0 <= guides <= 9999):
        return
    match = re.fullmatch(
        r"(?:(?:nếu|giả sử|đoàn|bây giờ|giờ|lại|có|nhận) )*(thêm|tăng|giảm|bớt) ([1-9]\d{0,3}) "
        r"(khách|người|hành khách|hdv|hướng dẫn viên)(?: nhập đoàn| đi cùng| nữa| mới| tham gia)*[, .]*"
        r"(?:thì )?(?:(?:số |các )?(xe|xe điện|xe trung chuyển|xuồng|thuyền|ghe|ca nô|chỗ) )?"
        r"(?:vừa tính |ban đầu |lúc nãy |đó |này )?(?:còn |có |có còn |vẫn )?"
        r"(?:đủ(?: chỗ| xe)? (?:không|chưa)|sao|thế nào|cần (?:mấy|bao nhiêu) xe)", text.strip(" .!?"))
    if not match or (match[4] not in {None, "chỗ", unit} and not (match[4] == "xe" and unit.startswith("xe "))):
        return
    old = (guests + guides + cap - 1) // cap
    change = int(match[2]) * (-1 if match[1] in {"bớt", "giảm"} else 1)
    if match[3] in ("hdv", "hướng dẫn viên"):
        guides += change
    else:
        guests += change
    if not 1 <= guests <= 9999 or not 0 <= guides <= 9999:
        return
    total = guests + guides
    needed = (total + cap - 1) // cap
    spare = old * cap - total
    if memory is not None and not re.search(r"\b(?:nếu|giả sử)\b", text):
        _record_ride(memory, unit, guests, guides, cap)
    status = f"thiếu {-spare} chỗ" if spare < 0 else f"đủ chỗ, dư {spare} chỗ" if spare else "vừa đủ chỗ"
    return (f"Tổng mới là {total} người ({guests} khách và {guides} hướng dẫn viên). "
            f"{old} {unit} × {cap} = {old * cap} chỗ, {status}. Cần ít nhất {needed} {unit} cho một lượt.")


def _record_ride(memory, unit, guests, guides, cap):
    for key in ("ride_unit", "ride_guests", "ride_guides", "ride_limit"):
        memory.pop(key, None)
    if 1 <= guests <= 9999 and guides <= 9999:
        memory.update(ride_unit=unit, ride_guests=guests, ride_limit=cap)
        if guides:
            memory["ride_guides"] = guides


def capacity_reply(q, party=None, *, memory=None):
    """Return a minimum balanced split, or decline mixed/ambiguous arithmetic."""
    if not isinstance(q, str) or len(q) > 400:
        return
    text = " ".join(unicodedata.normalize("NFC", q).casefold().split())
    if delta := _vehicle_delta(text, party, memory):
        return delta
    # "Đoàn từ <origin> có 28 khách" gives a definite head count.
    # Keep numeric "từ 28 khách" and "từ 28 đến 32" ambiguous.
    text = re.sub(r"\b(đoàn(?: khách)? (?:đến )?)từ (?=[^\W\d_]+(?: [^\W\d_]+){0,5},? "
                  r"(?:có|gồm) \d+ (?:khách|người|hành khách|thành viên)\b)", r"\1", text)
    kinds = set(re.findall(rf"\b{_UNIT}\b", text))
    if len(kinds) != 1:
        return
    unit = kinds.pop()
    transport = bool(re.fullmatch(_VEHICLE, unit))
    if transport:
        # An explicit exclusion of the driver leaves a passenger limit.
        text = re.sub(r"(\d+ (?:người|khách|hành khách)),? (?:chưa tính|không tính|không kể) "
                      r"(?:tài xế|lái xe|người lái)\b", r"\1", text)
        if unit.startswith("xe "):
            text = re.sub(r"\bmỗi xe (?!điện|du lịch|trung chuyển|buýt)", "mỗi " + unit + " ", text)
    if _UNCERTAIN.search(text):
        return
    if not re.search(r"\b(?:chia|xếp|mấy|bao nhiêu|cần|đặt|tính|bố trí|phân)\b", text):
        return
    limits = list(_CAP.finditer(text))
    if len(limits) != 1:
        return
    limit = limits[0]
    guides = 0
    if transport:
        mixed = re.search(r"\b\d+ (?:khách|hành khách) (?:và|cùng|cộng|\+) ([1-9]\d{0,3}) (?:hdv|hướng dẫn viên) (?:đều |cùng )?(?:đi|lên|ngồi|di chuyển|tham gia)\b", text)
        others = text
        if mixed:
            guides = int(mixed[1])
            others = text[:mixed.start()] + " " + text[mixed.end():]
        # Vehicle seat counts may include crew. Only use explicit passenger
        # capacities, with no repeated journeys or separate staff counts.
        if not re.search(r"\b(?:khách|người)\b", limit[0]) or _STAFF.search(others):
            return
        if re.search(r"\b(?:lượt|chuyến|vòng|lần|chặng|đợt|quay lại|đã thuê|có sẵn)\b",
                     re.sub(r"\b(?:một|mỗi|1) (?:lượt|chuyến|đợt)\b", "", text)):
            return
    cap = int(limit[1] or limit[2])
    remaining = text[:limit.start()] + " " + text[limit.end():]
    if transport:
        remaining = re.sub(r"\b1 (?:lượt|chuyến|đợt)\b", "", remaining)
    if re.search(r"\b(?:ít nhất|tối thiểu|cỡ)\s+[0-9]", remaining) or re.search(r"[−-]\s*\d", text):
        return
    counts = list(_COUNT.finditer(remaining))
    residue = _COUNT.sub(" ", remaining)
    if transport:
        residue = re.sub(rf"\b{_VEHICLE}\b", " ", residue)
        if unit.startswith("xe "):
            residue = re.sub(r"\b(?:mấy|bao nhiêu|số) xe\b", " ", residue)
    if re.search(r"\d|\b(?:bớt|trừ|tách|vắng|nghỉ ăn|bỏ bữa|không|chưa|xe)\b", residue) or _STAFF.search(residue):
        return
    guest_types = ("khách", "hành khách", "người", "thành viên")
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
        explicit = _ADD.search(join) or (transport and guides and staff and join in {"và", "cùng"})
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
    if transport:
        if memory is not None:
            _record_ride(memory, unit, total - guides, guides, cap)
        if guides:
            summary = f"{total - guides} khách + {guides} hướng dẫn viên = {total} người. " + summary
        summary += " Tính cho một lượt theo sức chở khách bạn nêu. Hãy xác nhận giới hạn thực tế với đơn vị vận chuyển."
    return summary
