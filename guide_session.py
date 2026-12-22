"""Compact state for a single signed chat, independent of saved itineraries."""
import re
from guide_dialogue import compact, party_update, party_answer
from guide_capacity import capacity_reply


def group_turn(message, previous):
    """Allow standalone group declaration and capacity follow-ups before a tour."""
    if previous.get("journey_id"):
        return
    q = compact(message)
    update = party_update(re.sub(r"^đoàn (?:mới|khác) ", "đoàn ", q)) if "?" not in message else None
    party = dict(previous.get("party") or {})
    if update:
        party = {k:v for k,v in party.items() if not k.startswith(("ride_", "room_"))}
        if not party and not update.get("guests") and not update.get("older"):
            return
        cleared = bool(re.match(r"^(?:đoàn khác|đoàn mới)\b", q))
        party, answer = party_answer({**({} if cleared else party), **update}, {})
        task = "PARTY"
    elif (answer := capacity_reply(q, party, memory=party)):
        task = "GROUPS"
        # A transport or room calculation is separate from the declared group profile.
    else:
        return
    return {"ok": True, "intent": "TOURIST_PROFILE" if task == "PARTY" else "SERVICE",
            "data_status": "REFERENCE", "answer": answer, "_party": party,
            "field_task": task, "subjects": [], "places": [], "days": []}


def tour_party(message):
    """Only carry an unambiguous, designated group clause, not sums of tour stops."""
    if len(message) > 500 or '\n' in message:
        return
    q = compact(message)
    match = re.search(r"\b(?:cho )?(đoàn(?: mình| tôi)?(?: có| gồm)? [1-9]\d{0,3} (?:người|khách|thành viên)\b.*)", q)
    if not match or len(re.findall(r"\bđoàn\b", q)) > 1 or re.search(r"\b(?:không|thay vì|hoặc|khoảng|dự kiến)\b", q):
        return
    statement = re.split(r"[.!?]", match[1], maxsplit=1)[0]
    info = party_update(statement)
    if info and info.get("guests") and info.get("older", 0) <= info["guests"]:
        return info


def addition(message, journey):
    """Suggest one named stop on one day. Never apply a change or confirm availability."""
    m = re.fullmatch(r"(?:(?:cho|hãy|giúp tôi) )?(?:bổ sung|thêm|ghé thêm) (?:điểm (?:dừng|tham quan) )?([^\d,;?!./:]{2,64}?) (?:vào|trong) ngày (\d{1,2})(?:,? giữ (?:nguyên )?(?:(?:những|các) )?ngày (?:khác|còn lại))?", compact(message))
    if not m or not re.search(r"điểm dừng|điểm tham quan|giữ (?:nguyên )?|bổ sung", m[0]):
        return
    n = int(m[2])
    day = next((d for d in journey.get("days", []) if d.get("day")==n), None)
    if not day:
        return
    stops = [x for x in day.get("places",[]) if isinstance(x,str)]
    if not stops:
        return
    from knowledge_recognition import recognize
    rec = recognize(m[1])
    names = {e['name'] for e in rec.get("entities", []) if compact(e.get("name",""))==m[1]}
    from destination_catalog import DESTINATIONS
    if not names:
        names = {d["name"] for d in DESTINATIONS if compact(d["name"])==m[1]}
    if not names and not rec.get("ambiguities"):
        # Echo an unverified user stop only as a request to confirm its location.
        if not re.fullmatch(r"[^\W\d_]+(?: [^\W\d_]+){0,5}", m[1]):
            return
        names = {m[1].title()}
    if len(names) != 1 or rec.get("ambiguities"):
        return
    name = names.pop()
    route = " → ".join(stops)
    if compact(name) in {compact(s) for s in stops}:
        text = f"Ngày {n} đã có {name} trong chặng {route}. Bạn muốn kéo dài thời gian dừng hay ghé lần thứ hai?"
    else:
        text = (f"Ngày {n}, đề xuất ghé {name} cho chặng {route}. Cần xác nhận vị trí điểm dừng. Giữ nguyên các ngày khác. "
                "Trước khi chốt, kiểm tra với tài xế đường vào, điểm đỗ và thời gian phát sinh cả đi lẫn về. "
                "Nếu không còn đủ thời gian cho điểm chính, nên giữ lịch cũ. Bạn có thể dành bao lâu cho điểm dừng này?")
    return {"ok":True, "intent":"ITINERARY", "data_status":"REFERENCE", "field_task":"STOP_OPTION",
            "answer":text+" Chưa lưu thay đổi.", "places":[], "days":[], "_reuse_context_journey":True}


def time_window_check(message):
    """Audit explicit time intervals in an undated, single-day schedule, without saving it."""
    from journey_operations import events, DAY_MARKER, calendar_headers
    if (len(message) > 3200 or "\n" not in message or DAY_MARKER.search(message)
            or calendar_headers(message) or re.search(
                r"\b(?:ngày mai|ngày sau|hôm sau|hôm trước|hôm qua|thứ (?:hai|ba|tư|năm|sáu|bảy)|chủ nhật|"
                r"hoặc|lựa chọn|thay thế|phương án|múi giờ|đoàn [ab]|nhóm [ab]|dịch sang|tiếng anh|"
                r"khẩn cấp|bão|sạt lở|mất tích|cấp cứu)\b|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", message,re.I)):
        return
    rows = events(message)
    intervals = sorted((r["start_min"],r["end_min"]) for r in rows
                       if type(r.get("start_min")) is int and type(r.get("end_min")) is int)
    if not 2 <= len(intervals) <= 50 or any(a>=b for a,b in intervals):
        return
    def clock(total):
        return f"{total//60:02d}:{total%60:02d}"
    end = -1
    clashes = []
    for start, stop in intervals:
        if start < end:
            until = min(end,stop)
            clashes.append(f"{clock(start)}–{clock(until)} trùng {until-start} phút")
        end = max(end,stop)
    if not clashes:
        return
    summary = ". ".join(clashes[:4])
    return {"ok":True, "intent":"ITINERARY", "data_status":"REFERENCE", "field_task":"TIME_OVERLAP",
            "answer":f"Nếu các hoạt động dành cho cùng đoàn trong cùng ngày thì lịch bị chồng giờ. {summary}. "
                     "Giữ mốc đã đặt trước, lùi mục linh hoạt hoặc rút ngắn mục trước. Cộng thêm thời gian đi bộ, tập trung đoàn và di chuyển giữa hai điểm.",
            "subjects":[], "places":[], "days":[]}


def transfer_window(message):
    """Do not fabricate nearby POIs or travel times without a confirmed return window."""
    q = compact(message)
    if len(q)>300 or not re.search(r"\b(?:nên|có thể|kịp|gợi ý|tranh thủ)\b",q):
        return
    hub = re.search(r"\b(?:gần|quanh|cạnh|sát) (?:nhà )?(ga|bến tàu|bến xe|sân bay)\b",q)
    time = re.search(r"\b(?:chỉ |tranh thủ )?(?:còn|có|rảnh|trống) (?:khoảng )?(một|hai|ba|[1-9]\d?) (tiếng|giờ|phút)( rưỡi)?\b",q)
    if not hub or not time or re.search(r"\b(?:dị ứng|tai nạn|cấp cứu|chấn thương|lũ|bão|ngập|nguy hiểm|giá vé|thời tiết|dự báo|sạt lở|đóng cửa|lạc đoàn|giờ sáng|giờ chiều|ngày)\b",q):
        return
    n = int(time[1]) if time[1].isdigit() else {"một":1,"hai":2,"ba":3}[time[1]]
    if time[2]=="phút" and time[3]:
        return
    minutes = n if time[2]=="phút" else 60*n+(30 if time[3] else 0)
    if not 10<=minutes<=240:
        return
    answer = (f"Với {minutes} phút gần {hub[1]}, nên chốt giờ quay lại trước khi chọn điểm. "
              "Lấy thời gian rảnh trừ thời gian đi và về, tập trung đoàn cùng khoảng dự phòng. "
              "Nếu chưa xác nhận được đường về thì nên ở lại khu vực chờ. "
              f"Đoàn bắt đầu từ cổng nào của {hub[1]} và phải quay lại lúc mấy giờ?")
    return {"ok":True, "intent":"ROUTE", "data_status":"REFERENCE", "field_task":"TRANSFER_WINDOW",
            "answer":answer,"places":[],"days":[],"subjects":[]}
