"""Operational schedule review: source facts are distinct from suggestions."""
from datetime import date, datetime, timedelta, timezone
import re
import math

DAY = re.compile(r"(?im)^\s*(?:ngày|day)\s*(\d{1,2})\s*[:\-–]?\s*")
CLOCK = r"([01]?\d|2[0-3])[:h]([0-5]\d)"
SLOT = re.compile(r"^\s*" + CLOCK + r"(?:\s*[-–—]\s*" + CLOCK + r")?\s*(?:trở đi)?\s*(?:\([^)\n]{1,120}\))?\s*[:：]\s*", re.I)
PART = re.compile(r"^\s*(?:buổi\s+)?(sáng|trưa|chiều|tối)\s*:\s*", re.I)
MODE = {
    "AIR": r"\b(?:máy bay|chuyến bay|bay\s+(?:từ|đi|về|hà nội|đà nẵng))\b",
    "SEA": r"\b(?:cano|ca nô|tàu cao tốc|phà|tàu biển)\b",
    "CABLE": r"\bcáp treo\b",
    "RAIL": r"\b(?:tàu hỏa|tàu hoả|tàu lửa|tàu đêm|đường sắt)\b",
    "INLAND_WATER": r"\b(?:xuồng|ghe|thuyền|tàu trên sông|đò)\b",
    "ROAD": r"\b(?:xe|ô tô|đèo)\b",
}
CHOICE = re.compile(r"\b(?:hoặc|lựa chọn|tùy chọn|tuỳ chọn|chọn thêm)\b|(?:Dinh\s+I\s*/\s*Dinh\s+III)", re.I)
EXTRA = re.compile(r"\b(?:tự túc|chọn thêm|tùy chọn|tuỳ chọn)\b", re.I)
CHECKOUT = re.compile(r"\b(?:trả phòng|out phòng|check[\s-]?out)\b", re.I)
FLIGHT = re.compile(r"\b(?:sân bay|chuyến bay|bay)\b", re.I)
FLIGHT_ID = re.compile(r"\b[A-Z]{2}\s?\d{2,4}\b")
END_TRANSFER = re.compile(r"\b(?:tiễn|bay về|bay đà nẵng|sân bay|nội bài)\b", re.I)


def modes(text):
    return [k for k, pattern in MODE.items() if re.search(pattern, text or "", re.I)]


def supplied_tour(raw):
    """Avoid treating a simple historical question containing dates as a tour."""
    raw = raw or ""
    marks = list(DAY.finditer(raw))
    count = len({int(m[1]) for m in marks})
    slots = sum(bool(SLOT.match(line) or PART.match(line)) for line in raw.splitlines())
    return (count >= 1 and slots >= 2) or (count >= 3 and len(raw) > 450)


def resolve_departure(raw, today=None):
    """Only explicit date/range or explicit departure-relative wording."""
    today = today or datetime.now(timezone(timedelta(hours=7))).date()
    raw = raw or ""
    # Explicit user scenario overrides date printed in the original programme.
    m = re.search(r"(?:khởi hành|bắt đầu|ngày đi)\s*(?:từ\s*)?(?:vào\s*)?(?:ngày\s*)?(mai|hôm nay)\b", raw, re.I)
    if not m:
        m = re.search(r"\b(mai|ngày mai|hôm nay)\s+(?:khởi hành|bắt đầu)\b", raw, re.I)
    if m:
        return (today + timedelta(days=int(m[1].lower() in {"mai","ngày mai"}))).isoformat()
    m = re.search(r"(?:khởi hành|bắt đầu|ngày đi)\s*(?:ngày\s*)?(\d{1,2})[/-](\d{1,2})[/-](\d{4})", raw, re.I)
    if not m:
        first = DAY.search(raw)
        head = raw[:first.start()] if first else raw[:300]
        m = re.search(r"(\d{1,2})/(\d{1,2})\s*[-–—]\s*\d{1,2}/\d{1,2}/(\d{4})", head)
    if m:
        try:
            return date(int(m[3]),int(m[2]),int(m[1])).isoformat()
        except ValueError:
            return None
    return None


def events(text):
    """Keep exact stated time and associated original multiline activity text."""
    rows=[]
    active=None
    for line in (text or "").splitlines():
        m=SLOT.match(line)
        part=PART.match(line)
        if m or part:
            if m:
                a=int(m[1])*60+int(m[2])
                b=int(m[3])*60+int(m[4]) if m[3] is not None else None
                start=f"{a//60:02d}:{a%60:02d}"
                end=f"{b//60:02d}:{b%60:02d}" if b is not None else None
                active={"start":start,"end":end,"part":None,"start_min":a,"end_min":b,"text":line[m.end():].strip()}
            else:
                active={"start":None,"end":None,"part":part[1],"start_min":None,"end_min":None,"text":line[part.end():].strip()}
            rows.append(active)
        elif active is not None and line.strip():
            # Do not include page-heading repetitions in the event description.
            if not re.match(r"^\s*Tour\s+.+\d+\s*ngày\s+\d+\s*đêm\s*$",line,re.I):
                active["text"] += "\n"+line.strip()
    for row in rows:
        row["modes"]=modes(row["text"])
        row["choice"]=bool(CHOICE.search(row["text"]))
        row["extra"]=bool(EXTRA.search(row["text"]))
    return rows



# Strict source-based transfer extraction; no guessed endpoint or automatic city
# substitution for an airport, port, hotel or station.
TRANSFER = re.compile(r"\b(?:xe|ô tô|cano|ca nô|tàu|phà|cáp treo|xuồng|ghe|thuyền|đò|máy bay|chuyến bay|bay|di chuyển|khởi hành|đưa đoàn|đón đoàn|tiễn đoàn)\b", re.I)
MODE_LABELS = {"AIR":"Máy bay","SEA":"Tàu biển/cano","CABLE":"Cáp treo",
               "RAIL":"Đường sắt","INLAND_WATER":"Đường thủy nội địa","ROAD":"Đường bộ"}


def _exact_pair(clause, places):
    names = sorted({p["name"] for p in places if isinstance(p.get("name"), str) and p["name"]},
                   key=lambda s:(-len(s),s))
    # Require two full recognized names connected directly by an explicit
    # directional separator. Do not accept a third place or an alternative.
    if len(names) < 2 or CHOICE.search(clause):
        return None
    # A bounded alternation avoids scanning every pair or matching arbitrary prose.
    alternation="|".join(re.escape(n) for n in names[:80])
    pattern = r"(?<!\w)(" + alternation + r")\s*(?:→|->|–|—|(?<!\w)đến\b|\s-\s)\s*(" + alternation + r")(?!\w)"
    matches=list(re.finditer(pattern,clause,re.I))
    if len(matches)!=1:
        return None
    m=matches[0]
    # A city embedded in a more specific facility is not a confirmed endpoint.
    # Also reject chains such as A – B – C, or a direction with a third place.
    before=clause[:m.start()].rstrip()
    after=clause[m.end():].lstrip()
    if re.search(r"\b(?:sân bay|cảng|bến|ga|khách sạn|nhà hàng|đảo)\s*$",before,re.I):
        return None
    if re.match(r"^(?:→|->|–|—|-\s|đến\b)",after,re.I):
        return None
    if re.search(r"(?:→|->|–|—|-\s*)$",before):
        return None
    lookup={p["name"].casefold():p for p in places if isinstance(p.get("name"),str)}
    a,b=lookup.get(m[1].casefold()),lookup.get(m[2].casefold())
    if not a or not b or a["name"]==b["name"]:
        return None
    return a,b


def _coord(p):
    a,b=p.get("lat"),p.get("lon")
    if not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in (a,b)):
        return None
    if not (-90<=a<=90 and -180<=b<=180):
        return None
    return f"{b},{a}"


def transfer_segments(rows, places, route_provider=None, budget=None, cache=None):
    """Extract source-backed legs, with bounded road routing when endpoints are explicit."""
    budget=budget if budget is not None else [4]
    cache=cache if cache is not None else {}
    segments=[]
    for ev in rows:
        clauses=[c.strip() for c in re.split(r"(?<=[.!?])\s+|\n+|;\s*",ev["text"]) if c.strip()]
        for clause in clauses:
            mm=modes(clause)
            if not TRANSFER.search(clause) or not mm:
                continue
            # The stated time belongs to the complete event, not individual legs.
            # Preserve it as a window, never as a measured travel duration.
            row={"source_text":clause,"start":ev["start"],"end":ev["end"],"part":ev["part"],
                 "modes":mm,"mode_label":" / ".join(MODE_LABELS[k] for k in mm),
                 "choice":bool(ev["choice"] or ev["extra"]),"origin":None,"destination":None,
                 "distance_km":None,"duration_minutes":None,"status":"ENDPOINTS_REQUIRED"}
            pair=_exact_pair(clause,places)
            if pair:
                a,b=pair
                row.update(origin=a["name"],destination=b["name"],status="MODE_OR_SERVICE_CONFIRM")
                if mm==["ROAD"] and not row["choice"]:
                    ac,bc=_coord(a),_coord(b)
                    if ac and bc:
                        key=ac+";"+bc
                        row["status"]="ROAD_DATA_UNAVAILABLE"
                        if key not in cache and route_provider and budget[0]>0:
                            budget[0]-=1
                            try:
                                payload=route_provider(key)
                                routes=(payload.get("data") or {}).get("routes") or []
                                rr=routes[0] if payload.get("ok") and routes else {}
                                meters,seconds=rr.get("distance"),rr.get("duration")
                                state=str((payload.get("freshness") or {}).get("state") or "UNKNOWN").upper()
                                if all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>0 for v in (meters,seconds)):
                                    cache[key]={"distance_km":round(meters/1000,1),
                                                "duration_minutes":max(1,round(seconds/60)),
                                                "status":"ROAD_ESTIMATE_AVAILABLE",
                                                "provider_state":state}
                                else:
                                    cache[key]={}
                            except Exception:
                                cache[key]={}
                        row.update(cache.get(key,{}))
                    else:
                        row["status"]="COORDINATES_REQUIRED"
            if row["choice"] or len(mm)>1:
                row["status"]="CHOICE_OR_MODE_REQUIRED"
            segments.append(row)
    return segments


def review_schedule(raw, days, start_date=None, route_provider=None):
    if not supplied_tour(raw):
        return {}
    parsed=[]
    issues=[]
    route_budget=[4]
    route_cache={}
    def issue(day, code, message, severity="MEDIUM"):
        issues.append({"day":day,"code":code,"message":message,"severity":severity})
    for d in days:
        n=d["day"]
        rows=events(d["text"])
        day_date=None
        if start_date:
            try: day_date=(date.fromisoformat(str(start_date))+timedelta(days=n-1)).isoformat()
            except (ValueError,TypeError): pass
        for i,a in enumerate(rows):
            a0,a1=a["start_min"],a["end_min"]
            if a0 is not None and a1 is not None:
                if a1<=a0:
                    issue(n,"TIME_RANGE_REVIEW",f"Khung {a['start']}–{a['end']} cần xác nhận ngày/giờ kết thúc.","HIGH")
                else:
                    for b in rows[i+1:]:
                        b0,b1=b["start_min"],b["end_min"]
                        if b0 is None or b1 is None or b1<=b0: continue
                        overlap=min(a1,b1)-max(a0,b0)
                        if overlap>0:
                            issue(n,"TIME_OVERLAP",f"{a['start']}–{a['end']} và {b['start']}–{b['end']} trùng {overlap} phút. Xác nhận nếu đây là các lựa chọn thay thế.","HIGH")
            if a["choice"]:
                issue(n,"CHOICE_CONFIRM",f"Khung {a['start'] or a['part']}: có lựa chọn; không gộp thành các điểm bắt buộc.")
            if a["extra"]:
                issue(n,"EXTRA_SERVICE",f"Khung {a['start'] or a['part']}: có dịch vụ tự túc/tùy chọn; xác nhận phạm vi đã đặt.")
        mm=modes(d["text"])
        if "SEA" in mm:
            issue(n,"MARINE_CONFIRM","Có chặng tàu/cano: xác nhận khí tượng biển, vé và thông báo vận hành. Dự báo không thay thế quyết định xuất bến.")
        if "INLAND_WATER" in mm:
            issue(n,"INLAND_WATER_CONFIRM","Có hoạt động đường thủy nội địa: xác nhận bến, giờ vận hành và điều kiện thời tiết với đơn vị phục vụ.")
        if "RAIL" in mm:
            issue(n,"RAIL_CONFIRM","Xác nhận ga đi/đến, giờ tàu, vé và thời gian đón/tiễn.")
        if "AIR" in mm:
            issue(n,"AIR_CONFIRM","Xác nhận chuyến bay, sân bay, giờ làm thủ tục và thời gian nối chuyến.")
        if "CABLE" in mm:
            issue(n,"CABLE_CONFIRM","Xác nhận giờ vận hành cáp treo, loại vé và tình trạng hoạt động.")
        if re.search(r"\bđèo\b",d["text"],re.I):
            issue(n,"PASS_CONFIRM","Kiểm tra tình trạng lưu thông, thời tiết và thời gian dự phòng trên chặng qua đèo.")
        if re.search(r"\b(?:nhận phòng|check[\s-]?in khách sạn)\b",d["text"],re.I) and n>1 and not CHECKOUT.search(d["text"]):
            issue(n,"CHECKOUT_CONFIRM","Ngày có nhận phòng mới nhưng chưa thấy giờ trả phòng trước đó trong ngày; xác nhận việc bàn giao hành lý.")
        if len(rows)>0 and n==days[-1]["day"] and END_TRANSFER.search(d["text"]) and not FLIGHT_ID.search(d["text"]):
            issue(n,"RETURN_CONFIRM","Xác nhận điểm tiễn đoàn và giờ chuyến bay nếu tiễn sân bay; chưa được suy ra giờ bay từ giờ xe khởi hành.")
        if not rows:
            issue(n,"SCHEDULE_DETAIL","Chưa tách được khung giờ; cần đối chiếu chương trình gốc.")
        legs=transfer_segments(rows,d.get("places",[]),route_provider,route_budget,route_cache)
        for leg in legs:
            if (leg.get("duration_minutes") is not None and leg.get("start") and leg.get("end")):
                a,b=(int(x[:2])*60+int(x[3:]) for x in (leg["start"],leg["end"]))
                if b>a and leg["duration_minutes"]>b-a:
                    issue(n,"ROAD_WINDOW_REVIEW",f"{leg['origin']} – {leg['destination']}: thời lượng đường bộ ước tính vượt cả khung giờ {leg['start']}–{leg['end']}; cần đối chiếu với điều hành.","HIGH")
        parsed.append({"day":n,"date":day_date,"source_text":d["text"],"events":rows,"modes":mm,"transfer_segments":legs,
                       "route_status":"SEGMENTS_REQUIRED","places":[p["name"] for p in d.get("places",[])],
                       "route_topics":["Địa lý, hành chính, lịch sử, văn hóa và kinh tế theo tuyến đã xác nhận"],
                       "site_topics":[p["name"] for p in d.get("places",[])],
                       "service_status":"NEEDS_CONFIRMATION"})
    source_day_numbers = [int(m[1]) for m in DAY.finditer(raw)]
    processed_day_numbers = [d["day"] for d in days]
    if sorted(source_day_numbers) != sorted(processed_day_numbers):
        issue(None,"DAY_COVERAGE_REVIEW","Chưa xử lý đủ các ngày trong chương trình gốc; không coi hồ sơ này là đầy đủ.","HIGH")
    if source_day_numbers and sorted(set(source_day_numbers)) != list(range(1,max(source_day_numbers)+1)):
        issue(None,"DAY_SEQUENCE_REVIEW","Thiếu ngày hoặc số thứ tự ngày không liên tục; đối chiếu chương trình gốc.","HIGH")
    if not start_date:
        issue(None,"DEPARTURE_REQUIRED","Chưa xác định ngày khởi hành; không gán dự báo theo ngày tour.")
    return {"kind":"SUPPLIED_TOUR","start_date":start_date,"days":parsed,"issues":issues,
            "source_preserved":True,"status":"REVIEW_REQUIRED",
            "note":"Khung giờ là dữ kiện từ lữ hành, không phải giờ hoạt động đã kiểm chứng. Tuyến đường, phương tiện, dịch vụ và dự báo còn thiếu phải được xác nhận.",
            "tasks":["Xác nhận ngày đi, giờ đón/tiễn và danh sách đoàn","Xác nhận khách sạn, nhà hàng, vé và dịch vụ đã đặt",
                     "Đối chiếu giờ hoạt động, thời gian từng chặng và phương án thay thế",
                     "Chuẩn bị thuyết minh trên tuyến và tại từng điểm đã nhận diện"]}
