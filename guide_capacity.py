"""Deterministic room, table, group and single-trip passenger allocations."""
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


_ROOM_ASK = re.compile(r"\b(?:(?:ít nhất|tối thiểu) )?(?:mấy|bao nhiêu) phòng\b")
_ROOM_NUMBERS = dict(zip("một hai ba bốn năm sáu bảy tám chín mười".split(), range(1, 11)))
_ROOM_N = r"([1-9][0-9]{0,3}|" + "|".join(_ROOM_NUMBERS) + ")"
_ROOM_ACTION = r"(?:(?:chỉ )?(?:(?:cho phép|cho|được|có thể) )?(?:ở ghép|ở|chứa|xếp|ghép|cho)(?: được)? )?"
_ROOM_PROVIDER = re.compile(
    r"\b(?:(?:bên|cơ sở|đơn vị) lưu trú|(?:bên )?(?:khách sạn|nhà nghỉ|chỗ nghỉ|lễ tân|homestay))"
    r"(?: (?:báo|nói|đề nghị|quy định|gợi ý|cho biết)(?: là)?)?\b"
)
_ONE_TYPE = re.compile(r"\b(?:chỉ )?(?:có|còn) (?:duy nhất )?(?:một|1) (?:loại|hạng) phòng\b")
_ROOM_TYPE = re.compile(rf"\bphòng (?:đôi|đơn|{_ROOM_N})\b")
_ROOM_LIMIT = re.compile(
    rf"\b(?:(?:mỗi|một) )?phòng {_ROOM_ACTION}(?:{_LIMIT} )?{_ROOM_N} (?:người|khách)\b"
    rf"|\b{_ROOM_ACTION}(?:{_LIMIT} )?{_ROOM_N} (?:người|khách)(?:\s*/\s*| (?:mỗi|một|1|trên) )phòng\b"
)
_ROOM_SINGLES = re.compile(
    rf"\b{_ROOM_N} (?:người|khách)(?: trong (?:đoàn|nhóm|số)(?: (?:ấy|đó|này|mình))?)?[, ]+"
    r"(?:(?:muốn|cần|xin|đề nghị|yêu cầu) )?"
    r"(?:(?:ở )?phòng đơn|(?:ở riêng[, ]+)?mỗi (?:người|khách) (?:ở )?(?:một|1) phòng(?: riêng)?)\b"
)
_ROOM_TOTAL = re.compile(rf"\b{_ROOM_N} (?:người|khách|thành viên)\b")
_ROOM_FILLER = re.compile(
    r"\b(?:(?:số |phần )?còn lại|(?:những |các )?(?:người|khách) (?:khác|còn lại)|"
    r"(?:vẫn )?(?:ở )?ghép|như (?:cũ|trước|ban đầu)|trong đó|bây giờ|giờ|"
    r"(?:xếp|ghép|chia) (?:cho )?gọn(?: nhất)?|(?:tính|chốt)(?: lại)?|giúp (?:mình|tôi)|"
    r"tất cả|(?:cho|là) đủ|cả đoàn|đoàn|nhóm|có|gồm|mình|tôi|em|cho|với|cần|phải|đặt|thuê|lấy|vậy|thì|"
    r"tổng(?: cộng| số)?|nếu|giả sử|nhé|nha|nhỉ|khách sạn)\b"
)


def _unknown_room_mix(text):
    """Don't infer occupancy from room labels or use a previous group's capacity."""
    if not re.search(r"\bphòng\b", text) or not re.search(r"\b(?:khách|người|đoàn)\b", text):
        return False
    if re.search(r"\b(?:giá|tiền|phí|nguy hiểm|bất tỉnh|cấp cứu|cháy|lạc|dị ứng|mất tích)\b", text):
        return False
    # A stated number of people requesting single rooms is an allocation,
    # not a second, unknown class of available rooms.
    types = {m[0] for m in _ROOM_TYPE.finditer(_ROOM_SINGLES.sub(" ", text))}
    mix = len(types) > 1 or re.search(r"\b(?:từng|mỗi) (?:loại|hạng)\b", text)
    return bool(mix and re.search(r"\b(?:đủ|chưa (?:báo|rõ|biết|nói)|không (?:rõ|biết))\b", text))


# Only model two named options for a specified room budget. Unknown labels
# and unclear totals stay as questions. Neither prices nor inventory are inferred.
_PAIR = re.compile(rf"\bphòng (đôi|{_ROOM_N})(?: (?:người|khách))?\b")
_MIX_TOTAL = re.compile(rf"\bđoàn(?: mình| tôi)?(?: có| gồm)? {_N} (?:người|khách)\b")
_MIX_BUDGET = re.compile(rf"\b(?:chốt|đặt|lấy|thuê)(?: luôn| tổng cộng)? {_N} phòng\b")
_MIX_FRAME = re.compile(
    r"\b(?:mà|có|cả|và|với|lẫn|nhưng|mình|tôi|chỉ|cho|thì|là|nếu|đủ|được|không|nhỉ|nhé|chưa|"
    r"báo|nói|rõ|biết|còn|mỗi loại|từng loại|mấy phòng|bao nhiêu phòng)\b"
)


def _mix_explanation(text):
    labels = list(_PAIR.finditer(text))
    if len(labels) != 2:
        return ""
    rest = _PAIR.sub(" ", text)
    total, budget = _MIX_TOTAL.findall(rest), _MIX_BUDGET.findall(rest)
    if len(total) != 1 or len(budget) != 1:
        return ""
    rest = _ROOM_PROVIDER.sub(" ", _MIX_BUDGET.sub(" ", _MIX_TOTAL.sub(" ", rest)))
    if _MIX_FRAME.sub(" ", rest).strip(" ,.;:!?"):
        return ""
    guests, count = int(total[0]), int(budget[0])
    sizes = [m[1] for m in labels]
    low, high = sorted(int(n) if n.isdigit() else (2 if n == "đôi" else _ROOM_NUMBERS[n]) for n in sizes)
    if high == low or high > 20 or count > guests:
        return ""
    # State the assumed limits explicitly, especially for the label “đôi”.
    start = f"Nếu cơ sở xác nhận hai mức tối đa là {low} và {high} khách mỗi phòng, "
    if count * high < guests:
        return start + f"ngay cả {count} phòng loại lớn cũng chỉ có {count * high} chỗ, thiếu {guests - count * high}."
    if count * low >= guests:
        return start + f"ngay cả {count} phòng loại nhỏ cũng có {count * low} chỗ cho {guests} khách."
    need = (guests - count * low + high - low - 1) // (high - low)
    short = f"Chỉ có {need - 1} phòng loại lớn" if need > 1 else "Nếu chỉ dùng phòng loại nhỏ"
    return (start + f"trong {count} phòng phải có từ {need} phòng loại {high} khách trở lên "
            f"mới đủ chỗ cho {guests} người. {short} thì tổng sức chứa "
            f"là {count * low + (need - 1) * (high - low)} người.")


def _room_reply(text, party, memory):
    """Count only explicit occupancy and single-use rooms, never infer from bed types."""
    party = party if isinstance(party, dict) else {}
    rest = text
    ask = _ROOM_ASK.search(text)
    if ask:
        # "mấy phòng 3 người" specifies the room type, "mấy phòng cho
        # 3 người" gives the guest count instead.
        unit = ask.end() - len("phòng")
        per_room = _ROOM_LIMIT.match(text, unit) and not text.startswith("phòng cho ", unit)
        rest = text[:ask.start()] + " " + text[unit if per_room else ask.end():]
    values = {}
    for key, pattern in (("limit", _ROOM_LIMIT), ("singles", _ROOM_SINGLES), ("guests", _ROOM_TOTAL)):
        match = pattern.search(rest)
        if match:
            number = next(n for n in match.groups() if n)
            values[key] = int(number) if number.isdigit() else _ROOM_NUMBERS[number]
            rest = rest[:match.start()] + " " + rest[match.end():]
    # Unparsed constraints, e.g. children, dates, mixed rooms, extras or prices,
    # invalidate the simple division. Avoid reusing state for an unrelated request.
    if "limit" in values:
        rest = _ROOM_PROVIDER.sub(" ", rest, count=1)
        rest = _ONE_TYPE.sub(" ", rest, count=1)
    if not values or _ROOM_FILLER.sub(" ", rest).strip(" ,.;:!?"):
        return
    # A fresh head count starts a separate allocation. A change to the private
    # subset alone never changes the head count or adds guests to the group.
    prior = {} if "guests" in values else party
    total = values.get("guests", prior.get("room_guests", prior.get("guests")))
    limit = values.get("limit", prior.get("room_limit"))
    singles = values.get("singles", prior.get("room_singles", 0))
    if (any(n is not None and (type(n) is not int or not 1 <= n <= 9999) for n in (total, limit))
            or type(singles) is not int or not 0 <= singles <= 9999):
        return
    if total is None:
        if limit:
            return f"Với tối đa {limit} người mỗi phòng, đoàn cần xếp chỗ cho bao nhiêu khách?"
        return "Đoàn có tổng cộng bao nhiêu khách và mỗi phòng ở ghép được tối đa mấy người?"
    if singles > total:
        return f"Bạn nêu {singles} khách ở riêng nhưng đoàn chỉ có {total} khách. Có bao nhiêu khách cần phòng riêng?"
    hypothetical = re.search(r"\b(?:nếu|giả sử)\b", text)
    if memory is not None and not hypothetical:
        memory["room_guests"] = total
        memory.pop("room_limit", None)
        if limit:
            memory["room_limit"] = limit
        memory.pop("room_singles", None)
        if singles:
            memory["room_singles"] = singles
    shared = total - singles
    if shared and limit is None:
        return f"Với {total} khách, mỗi phòng ở ghép được tối đa bao nhiêu người?"
    rooms = (shared + limit - 1) // limit if shared else 0
    answer = f"Cần ít nhất {singles + rooms} phòng cho {total} khách."
    if singles:
        answer += f" Dành {singles} phòng riêng, mỗi khách một phòng."
    if shared:
        if rooms > 1 and shared % limit:
            label = "phòng ghép" if singles else "phòng"
            answer += (f" Nếu chỉ dùng {rooms - 1} {label} thì có {(rooms - 1) * limit} chỗ, "
                       f"thiếu {shared - (rooms - 1) * limit} chỗ.")
        low, extra = divmod(shared, rooms)
        if extra:
            answer += (f" Chia {shared} khách vào {rooms} phòng, gồm {extra} phòng {low + 1} người "
                       f"và {rooms - extra} phòng {low} người.")
        else:
            answer += f" Chia đều {shared} khách vào {rooms} phòng, mỗi phòng {low} người."
    return answer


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
    if _unknown_room_mix(text):
        return ("Chưa thể chốt số phòng khi chưa biết cơ cấu phòng còn trống. "
                "Cơ sở lưu trú còn bao nhiêu phòng trống từng loại và mỗi loại nhận tối đa bao nhiêu người? "
                + (_mix_explanation(text) or
                   "Nhân số phòng dự kiến đặt của từng loại với sức chứa tương ứng rồi cộng lại để so với số khách."))
    if _ROOM_ASK.search(text) or (isinstance(party, dict) and "room_guests" in party
                                  and "room_limit" not in party and _ROOM_LIMIT.fullmatch(text.strip(" .?!"))):
        return _room_reply(text, party, memory)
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
