"""Advisory same-day handoffs from the supplied programme. No I/O or mutation."""
import math
import re

_INVALID_ORDER = {"DAY_COVERAGE_REVIEW", "DAY_ORDER_REVIEW", "DUPLICATE_DAY_REVIEW",
                  "DAY_SEQUENCE_REVIEW", "TIME_RANGE_REVIEW", "TIME_SEQUENCE_REVIEW",
                  "TIME_OVERLAP", "DECLARED_DURATION_REVIEW"}
_CLOCK = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
_ARRIVAL = re.compile(
    r"\b(?P<mode>chuyến bay|máy bay|xe|tàu cao tốc|tàu hỏa|tàu hoả|phà|ca nô|cano)"
    r"\s+(?:bị )?(?P<verb>đến|tới|hạ cánh|cập bến|về đến|khởi hành|xuất phát|rời bến)?"
    r"\s*(?:bị )?(?:trễ|chậm|muộn)\s+(?P<delay>[1-9][0-9]{0,2})\s*(?:phút|ph|p)\b")
_MODES = {"chuyến bay": "AIR", "máy bay": "AIR", "xe": "ROAD", "tàu hỏa": "RAIL", "tàu hoả": "RAIL"}
_DAY = re.compile(r"\bngày\s+(\d{1,2})\b(?!\s*[./-]\s*\d)")
_PLANNED = re.compile(r"\b(?:mốc|theo lịch|giờ đến dự kiến|dự kiến đến)\s+(?:lúc )?([01]?\d|2[0-3])[:h]([0-5]\d)\b")
_REJECT = re.compile(r"\b(?:không bị|chưa bị|không phải|khoảng|hoặc|tầm|sớm|sạt lở|khẩn cấp|lũ|"
                     r"nguy hiểm|cháy|dị ứng|bão|cảnh báo|đóng đường|hủy|huỷ|"
                     r"bỏ điểm|đặt vé|thay đổi|đổi ngày|sửa lịch|viết|soạn|dịch|bồi thường)\b")


def _minutes(clock):
    if isinstance(clock, str) and (match := _CLOCK.fullmatch(clock)):
        return int(match[1]) * 60 + int(match[2])


def _clock(total):
    return f"{total // 60 % 24:02d}:{total % 60:02d}" + (f" (+{total // 1440} ngày)" if total >= 1440 else "")


def _fixed(event):
    return (isinstance(event, dict) and not any(event.get(k) for k in ("choice", "extra", "time_ambiguous"))
            and bool(event.get("text")) and _minutes(event.get("start")) is not None)


def day_connections(result, day):
    """Only compare adjacent scheduled events. A gap is an upper bound, never time saved."""
    ops = result.get("operations") or {}
    number = day.get("day")
    if (ops.get("kind") != "SUPPLIED_TOUR" or type(number) is not int or number <= 0
            or any(i.get("code") in _INVALID_ORDER and i.get("day") in (None, number)
                   for i in ops.get("issues", []))):
        return []
    events = day.get("events") or []
    if len(events) > 256:
        return []
    rows = []
    for i, (event, following) in enumerate(zip(events, events[1:])):
        if not _fixed(event) or not _fixed(following):
            continue
        end = _minutes(event.get("end"))
        start = _minutes(following["start"])
        if end is None or end <= _minutes(event["start"]) or start < end:
            continue
        if following.get("end") and (_minutes(following["end"]) or 0) <= start:
            continue
        rows.append(dict(day=number, from_event=i, to_event=i+1, end=event["end"],
                         start=following["start"], gap_minutes=start-end))
    return rows


def _label(text):
    text = " ".join(text.split()).rstrip(".")
    return text if len(text) <= 62 else text[:59].rstrip() + "…"


def connection_message(day, row):
    target = day["events"][row["to_event"]]
    gap = row["gap_minutes"]
    if gap == 0:
        message = f"Hai mục nối ngay lúc {row['start']}, chưa có thời gian đệm"
    else:
        message = f"Từ {row['end']} đến {row['start']} có tối đa {gap} phút"
    message += f" trước mục “{_label(target['text'])}”."
    if target.get("modes"):
        message += " " + _next_check(target)
    return message


def _next_check(target):
    modes = target.get("modes", [])
    if "SEA" in modes:
        return "Xác nhận hạn có mặt tại bến và lệnh xuất bến. Nếu tàu dừng, giữ đoàn trên bờ và báo điều hành."
    if "AIR" in modes or "RAIL" in modes:
        return "Hỏi đơn vị vận chuyển hạn làm thủ tục. Nếu không kịp, nhờ điều hành kiểm tra chuyến khác."
    return "Trừ thời gian tập hợp và di chuyển trước khi chốt giờ với điểm đón."


def _onward(events, rows, index, late):
    """Keep the stated duration of intervening activities, stop before a carrier.

    This is a second, explicitly conditional bound. Missing windows, overnight,
    optional activities and a break in the chain terminate propagation.
    """
    by_index = {r["from_event"]: r for r in rows}
    if late <= 0 or events[index].get("modes"):
        return ""
    while index in by_index:
        row = by_index[index]
        next_event = events[index + 1]
        margin = row["gap_minutes"] - late
        if next_event.get("modes"):
            outcome = (f"còn tối đa {margin} phút" if margin > 0 else
                       f"thiếu ít nhất {-margin} phút" if margin < 0 else "không còn thời gian đệm")
            return (f" Nếu giữ thời lượng các mục xen giữa, {outcome} trước “{_label(next_event['text'])}” "
                    f"lúc {row['start']}, chưa trừ thời gian làm thủ tục. " + _next_check(next_event))
        if margin >= 0:
            return ""
        late = -margin
        index += 1
    return ""


def road_notes(result, day):
    """An independent road estimate never substitutes for a source window or a timetable."""
    if result.get("pending_clarification"):
        return []
    events = day.get("events") or []
    notes = []
    for leg in day.get("transfer_segments") or []:
        i, km, duration = leg.get("event_index"), leg.get("distance_km"), leg.get("duration_minutes")
        if (type(i) is not int or not 0 <= i < len(events) or not _fixed(events[i])
                or leg.get("choice") or leg.get("modes") != ["ROAD"] or leg.get("time_scope") != "EVENT_WINDOW"
                or leg.get("provider_state") not in ("LIVE", "CACHE") or leg.get("status") != "ROAD_ESTIMATE_AVAILABLE"
                or type(km) not in (int, float) or not math.isfinite(km) or km <= 0
                or type(duration) is not int or not 0 < duration <= 1440
                or not leg.get("origin") or not leg.get("destination")
                or leg.get("start") != events[i]["start"] or leg.get("source_activity") != events[i]["text"]):
            continue
        arrival = _clock(_minutes(leg["start"]) + duration)
        label = f"{leg['origin']} → {leg['destination']}"
        notes.append(f"{label} · OSRM ước tính {km:g} km, {duration} phút. "
                     f"Nếu đi lúc {leg['start']} thì đến khoảng {arrival}, chưa tính dừng đỗ và ùn tắc.")
    return notes


def weather_backups(impact, day):
    """Only use leg-specific screens for the dated, identified endpoints of this exact leg."""
    legs = {(leg.get("event_index"), leg.get("segment_index")): leg
            for leg in day.get("transfer_segments") or []}
    for row in (impact.get("transfer_weather_review") or {}).get("legs", []):
        leg = legs.get((row.get("event_index"), row.get("segment_index")))
        if (not leg or leg.get("choice") or row.get("choice") or not day.get("date")
                or row.get("date") != day["date"] or row.get("screening_level") not in ("MEDIUM", "HIGH")
                or row.get("modes") != leg.get("modes") or len(row.get("endpoints", [])) != 2):
            continue
        if not all(leg.get(role + "_entity_id") and leg.get(role)
                   and end.get("entity_id") == leg[role + "_entity_id"] and end.get("name") == leg[role]
                   for role, end in zip(("origin", "destination"), row["endpoints"])):
            continue
        if leg["modes"] == ["ROAD"]:
            action = "Nhờ tài xế kiểm tra đường trước khi đi. Nếu bị gián đoạn, chờ tại điểm an toàn và xác minh tuyến khác với điều hành."
        elif leg["modes"] in (["SEA"], ["INLAND_WATER"]):
            action = "Hỏi bến về điều kiện vận hành. Nếu chuyến dừng, giữ đoàn trên bờ và thống nhất chương trình thay thế."
        else:
            continue
        yield f"{leg['origin']} → {leg['destination']} · Có chỉ báo thời tiết tại đầu chặng hoặc điểm đến. {action}"


def delay_request(query):
    if not isinstance(query, str) or len(query) > 380:
        return
    q = " ".join(query.casefold().split())
    match = _ARRIVAL.search(q)
    if not match or _REJECT.search(q) or int(match["delay"]) > 180:
        return
    from guide_operations import _EMERGENCY
    if _EMERGENCY.search(q):
        return
    # Reject extra quantities, dates, flight IDs and competing assumptions.
    days, planned = _DAY.findall(q), _PLANNED.findall(q)
    residue = _PLANNED.sub("", _DAY.sub("", q[:match.start()] + " " + q[match.end():]))
    if len(days) > 1 or len(planned) > 1 or re.search(r"\d", residue):
        return
    expected = f"{int(planned[0][0]):02d}:{planned[0][1]}" if planned else None
    return match, int(days[0]) if days else None, expected


def delay_advice(query, result):
    """Compare one reported arrival delay to the next fixed start. Never move bookings."""
    parsed = delay_request(query)
    ops = result.get("operations") or {}
    if not parsed or ops.get("kind") != "SUPPLIED_TOUR":
        return
    match, number, expected = parsed
    days = ops.get("days") or []

    def reply(text, **extra):
        return dict(ok=True, intent="PLAN_B", data_status="REFERENCE", answer=text,
                    _reuse_context_journey=True, **extra)

    if number is None and len(days) == 1:
        number = days[0].get("day")
    selected = [day for day in days if day.get("day") == number]
    if number is None or len(selected) != 1:
        return reply("Bạn cho biết ngày thứ mấy trong tour và giờ đến theo chương trình để đối chiếu chặng tiếp theo.")
    day = selected[0]
    from tour_briefing import day_operational_guidance
    advice = day_operational_guidance(result, day)
    if advice["official"]:
        return reply("\n".join(["Cảnh báo trong hồ sơ ngày tour, cần kiểm tra lại trước khi đi.",
                                *advice["official"], *advice["backups"]]), sources=advice["official_sources"])
    mode = _MODES.get(match["mode"], "SEA")
    if match["verb"] in (None, "khởi hành", "xuất phát", "rời bến"):
        return reply("Bạn xác nhận giờ đến dự kiến mới hoặc số phút trễ lúc đến nhé. "
                     "Trễ lúc khởi hành chưa cho biết lúc đến trễ bao lâu.")
    if ((match["verb"] == "hạ cánh" and mode != "AIR")
            or (match["verb"] == "cập bến" and mode != "SEA")):
        return
    events = day.get("events") or []
    candidates = [i for i, event in enumerate(events) if mode in event.get("modes", [])
                  and (expected is None or event.get("end") == expected)]
    if len(candidates) != 1:
        return reply(f"Ngày {number} chưa xác định được một chặng duy nhất. "
                     "Bạn ghi thêm mốc đến theo lịch, ví dụ “theo lịch 09:00”.")
    index = candidates[0]
    rows = day_connections(result, day)
    row = next((r for r in rows if r["from_event"] == index), None)
    legs = [leg for leg in day.get("transfer_segments", []) if leg.get("event_index") == index]
    if (not row or events[index]["modes"] != [mode] or len(legs) != 1
            or legs[0].get("time_scope") != "EVENT_WINDOW"):
        return reply(f"Ngày {number} chưa đủ hai mốc giờ liên tiếp rõ ràng. "
                     "Bạn xác nhận giờ đến và giờ cần có mặt ở điểm tiếp theo.")
    delay = int(match["delay"])
    arrival = _clock(_minutes(row["end"]) + delay)
    remaining = row["gap_minutes"] - delay
    target = events[index+1]
    outcome = (f"muộn ít nhất {-remaining} phút" if remaining < 0 else
               f"còn tối đa {remaining} phút" if remaining else "không còn thời gian đệm")
    answer = (f"Ngày {number} · Nếu đến trễ {delay} phút so với mốc {row['end']}, đoàn sẽ đến lúc {arrival}. "
              f"So với “{_label(target['text'])}” lúc {row['start']}, đoàn {outcome}, chưa tính trung chuyển và thủ tục. "
              + _next_check(target))
    if remaining <= 0:
        answer += " Báo điều hành và liên hệ điểm tiếp theo để xác nhận khả năng dời giờ."
    answer += _onward(events, rows, index+1, -remaining)
    if advice["risky"]:
        answer += " Kiểm tra lại thời tiết theo giờ đến mới trước khi di chuyển."
    return reply(answer, late_minutes=max(0, -remaining), _followup_day=number)
