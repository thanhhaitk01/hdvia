"""Operational schedule review: source facts are distinct from suggestions."""
from datetime import date, datetime, timedelta, timezone
import re
import math
import json
import unicodedata
from functools import lru_cache
from itertools import groupby
from pathlib import Path

# OCR may remove Vietnamese accents and retain list bullets. Share the
# exact day-heading grammar across detection, parsing and coverage checks.
# Preserve the original body text and never treat calendar dates as ordinals.
ORDINAL_DAY_NUMBER = r"(0?[1-9]|[1-9]\d{1,2})(?!\w|[ \t]*(?:[./-][ \t]*\d|(?:tháng|thang)\b))"
DAY_PREFIX = r"[ \t]*(?:[•●▪◦][ \t]*)?(?:ngày|ngay|day)[ \t]*"
DAY_SUFFIX = r"[ \t]*[:：\-–—]?[ \t]*"
DAY = re.compile(r"(?im)^" + DAY_PREFIX + ORDINAL_DAY_NUMBER + DAY_SUFFIX)
DAY_MARKER = re.compile(r"(?i)(?:^|[\n;|,:])" + DAY_PREFIX + ORDINAL_DAY_NUMBER + DAY_SUFFIX)
DURATION = re.compile(r"\b(?P<days>\d{1,3})[ \t]*(?:ngày\b(?:[ \t]*\d{1,3}[ \t]*đêm\b)?|days?\b(?:[ \t]*\d{1,3}[ \t]*nights?\b)?|n[ \t]*\d{1,3}[ \t]*đ\b)", re.I)
TOUR_REQUEST = re.compile(r"^(?:(?:hãy|vui lòng|xin)\s+)?(?:(?:lập|tạo|gợi ý|thiết kế|lên|xây dựng)\s+|cho\s+(?:anh|chị|tôi|em|mình|bạn)\s+)(?:lịch trình|hành trình|tour)\b", re.I)
TOUR_REVIEW = re.compile(
    r"^(?:(?:hãy|vui lòng|xin|tôi muốn|mình muốn)\s+)?(?:(?:cho|giúp)\s+(?:anh|chị|tôi|em|mình|bạn)\s+)?"
    r"(?:phân tích|đánh giá|kiểm tra)\s+(?:(?:giúp|cho)\s+(?:anh|chị|tôi|em|mình|bạn)\s+)?"
    r"(?:về\s+)?(?:lịch trình|hành trình|tour)\b", re.I)
_TOUR_LABEL = re.compile(r"^(?:tour|lịch trình|hành trình)\b", re.I)
_DEPARTURE_ACTION = r"(?:khởi hành|xuất phát|bắt đầu|ngày đi)"
_DEPARTURE_SEPARATOR = r"(?:\s*[:：]\s*|\s+)"
_DEPARTURE_TAIL = re.compile(
    r"\b" + _DEPARTURE_ACTION + _DEPARTURE_SEPARATOR + r"(?:(?:từ|vào)\s+)?"
    r"(?:ngày mai|mai|hôm nay|(?:ngày\s+)?(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2}))"
    r"(?:\s+(?:nhé|nha|giúp tôi|ạ))?[.!?]*\s*$", re.I)


def route_prefix(line):
    """Return the match on the original text so stop positions remain exact."""
    return TOUR_REQUEST.match(line) or TOUR_REVIEW.match(line) or _TOUR_LABEL.match(line)


def route_end(line):
    """Keep a trailing departure separate from stops, including duration-first briefs."""
    tail = _DEPARTURE_TAIL.search(line)
    return len(line[:tail.start()].rstrip(" ,;")) if tail else len(line)


ROUTE_SEPARATOR = re.compile(r"\s*(?:→|->|>)\s*|[ \t]+[-–—][ \t]+")
CLOCK = r"([01]?\d|2[0-3])[:h]([0-5]\d)"
_TIME_TO = r"(?:[-–—]|\bto\b)"
SLOT = re.compile(r"^\s*" + CLOCK + r"(?:\s*" + _TIME_TO + r"\s*" + CLOCK + r")?\s*(?:trở đi)?\s*(?:\([^)\n]{1,120}\))?\s*[:：]\s*", re.I)
PART = re.compile(r"^\s*(?:buổi\s+)?((?:sáng|trưa|chiều|tối|morning|noon|afternoon|evening)(?:\s*/\s*(?:sáng|trưa|chiều|tối))?)(?:\s*:\s*|\s+(?=về\b|đi\b|ra\b|ăn\b|nghỉ\b|tham quan\b))", re.I)
MODE = {
    "AIR": r"\b(?:máy bay|chuyến bay|bay\s+(?:từ|đến|đi|về|hà nội|đà nẵng)|flight|bay\s+(?:VN|VJ|QH|BL|VU)\s*\d{2,4})\b",
    "SEA": r"\b(?:cano|ca nô|tàu cao tốc|phà|tàu biển|ferry)\b",
    "CABLE": r"\b(?:cáp treo|cable car)\b",
    "RAIL": r"\b(?:tàu hỏa|tàu hoả|tàu lửa|tàu đêm|đường sắt|train|tàu\s+(?:SE|TN|SP|LP|HP|SNT|SQN|NA)\s*\d{1,4})\b",
    "INLAND_WATER": r"\b(?:xuồng|ghe|thuyền|tàu trên sông|đò)\b",
    "ROAD": r"\b(?:xe(?!\s+(?:lăn|đạp|đẩy|cũi)\b)|ô tô|qua\s+đèo|vượt\s+đèo|bus|taxi|(?<!cable )car|coach(?=\s+(?:transfer|from|to|ride)\b)|road transfer)\b",
}
CHOICE = re.compile(r"\b(?:hoặc|lựa chọn|tùy chọn|tuỳ chọn|chọn thêm|or|optional)\b|(?:Dinh\s+I\s*/\s*Dinh\s+III)", re.I)
EXTRA = re.compile(r"\b(?:tự túc|chọn thêm|tùy chọn|tuỳ chọn|optional|at (?:your )?own expense)\b", re.I)
CHECKOUT = re.compile(r"\b(?:trả phòng|out phòng|check[\s-]?out)\b", re.I)
FLIGHT = re.compile(r"\b(?:sân bay|chuyến bay|bay)\b", re.I)
FLIGHT_ID = re.compile(r"\b[A-Z]{2}\s?\d{2,4}\b")
END_TRANSFER = re.compile(r"\b(?:tiễn|bay về|bay đà nẵng|sân bay|nội bài)\b", re.I)


def modes(text):
    """Detect explicit mode mentions; not bookings or confirmed movement legs."""
    # A facility name is not evidence of riding its associated vehicle.
    # Mask only the facility descriptor, preserving independent mode mentions.
    activity = re.sub(
        r"\bsân\s+bay\b"
        r"|\b(?:ga|nhà ga)\s+(?:đường sắt|tàu hỏa|tàu hoả|tàu lửa)\b"
        r"|\bbến\s+(?:tàu cao tốc|tàu biển|phà|cano|ca nô|thuyền|đò|xe)\b"
        r"|\b(?:ga|trạm)\s+cáp treo\b"
        r"|\b(?:(?:bus|taxi|coach|train|ferry|cable car)\s+(?:station|terminal|stop|stand|port)|car park)\b",
        " ", text or "", flags=re.I)
    return [k for k, pattern in MODE.items() if re.search(pattern, activity, re.I)]


# A calendar-style poster can have no ordinal "Ngày 1" headings at all.
# Match only full date heading lines, never dates in narrative/history prose.
CALENDAR_HEADING = re.compile(r"(?im)^[ \t]*(?:ngày[ \t]+)?(\d{1,2})[ \t]*[./-][ \t]*(\d{1,2})(?:[ \t]*[./-][ \t]*(\d{4}))?[ \t]*(?:\((thứ[ \t]+(?:hai|ba|tư|năm|sáu|bảy)|chủ[ \t]+nhật)\))?[ \t]*([:|–—-])?[ \t]*([^\n]*)$")
PRINTED_DATE = re.compile(r"(?<![\d/])\d{1,2}[ \t]*[./-][ \t]*\d{1,2}(?:[ \t]*[./-][ \t]*\d{4})?(?![\d/])")
WEEKDAYS = {"thứ hai":0,"thứ ba":1,"thứ tư":2,"thứ năm":3,"thứ sáu":4,"thứ bảy":5,"chủ nhật":6}

def calendar_headers(raw):
    out=[]
    for m in CALENDAR_HEADING.finditer(raw or ""):
        # A bare day/month is a local heading; arbitrary following prose is not.
        if not (m[3] or m[4] or m[5]) and m[6].strip():
            continue
        if re.match(r"^(?:/|\d|\s*\d{1,2}/)", m[6]):
            continue
        try:
            date(int(m[3] or 2000),int(m[2]),int(m[1]))
        except ValueError:
            continue
        out.append(m)
    return out

_CONFIRMED_STOPS = re.compile(
    r"(?:nhóm(?: tôi| mình)?|đoàn(?: tôi| mình)?|chúng tôi) đã chốt "
    r"ngày đầu(?: tiên)? (?:ở|tại) (?P<first>[^,.;?!]{1,80}), "
    r"ngày (?:kế|tiếp theo|hôm sau|thứ hai) (?:ở|tại) (?P<second>[^,.;?!]{1,80}?) "
    r"và ngày cuối(?: cùng)? (?:ở|tại) (?P<last>[^,.;?!]{1,80})[.!]?",
    re.I,
)


def confirmed_stop_list(text):
    """Recognize a short, explicitly confirmed three-day sequence."""
    if not isinstance(text, str) or len(text) > 320 or "\n" in text:
        return ()
    match = _CONFIRMED_STOPS.fullmatch(text.strip())
    if match:
        return tuple(match[key].strip() for key in ("first", "second", "last"))
    return ()


def normalize_tour_layout(raw):
    """Preserve text; convert supported calendar headings to ordinal day markers.
    Unknown year remains unknown. Original text is retained separately by caller.
    """
    raw=(raw or "").replace("\r\n","\n").replace("\r","\n")
    stops = confirmed_stop_list(raw)
    if stops:
        return "\n".join(f"Ngày {n}: {place}" for n, place in enumerate(stops, 1))
    # Only split explicit ordinal headings within a day-by-day programme.
    if DAY.search(raw):
        raw = re.sub(r"(?i)\.[ \t]+(?=(?:ngày|ngay|day)[ \t]*" + ORDINAL_DAY_NUMBER + r"[ \t]*[:：])", ".\n", raw)
    marks=calendar_headers(raw)
    if len(marks)>=2 and not DAY.search(raw):
        for i,m in reversed(list(enumerate(marks,1))):
            # Keep date and weekday as literal source text, not a guessed year.
            raw=raw[:m.start()]+f"Ngày {i}: {m.group(0).strip()}"+raw[m.end():]
    return raw

def supplied_tour(raw):
    """Avoid treating a simple historical question containing dates as a tour."""
    if confirmed_stop_list(raw):
        return True
    calendar_count = len(calendar_headers(raw))
    raw = normalize_tour_layout(raw)
    marks = list(DAY_MARKER.finditer(raw))
    count = len({int(m[1]) for m in marks})
    if TOUR_REVIEW.match(raw.strip()) and count == 1 and ROUTE_SEPARATOR.search(raw[marks[0].end():]):
        return True
    slots = sum(bool(event_start(line)) for line in raw.splitlines())
    if (count >= 1 and slots >= 2) or (count >= 3 and len(raw) > 450) or calendar_count >= 2:
        return True
    # A supplied programme can omit clock times entirely. Require actual
    # activity statements in at least two distinct day blocks, rather than
    # interpreting a bare list of destination headings as a supplied tour.
    activity_days = set()
    for i, mark in enumerate(marks):
        end = marks[i+1].start() if i+1 < len(marks) else len(raw)
        if any(event_start(line) or UNTIMED_ACTIVITY.match(BULLET.sub("", line).strip())
               for line in raw[mark.end():end].splitlines()):
            activity_days.add(int(mark[1]))
    return len(activity_days) >= 2


def explicit_tour_request(text):
    """Recognize direct creation and self-contained layouts before chat follow-up."""
    text = (text or "").strip()
    if TOUR_REQUEST.match(text):
        return True
    end = route_end(text)
    prefix = route_prefix(text)
    route = text[prefix.end() if prefix else 0:end].strip(" :")
    duration = DURATION.search(route)
    compact_route = False
    if duration and int(duration["days"]) > 0:
        before = route[:duration.start()].strip(" ,:")
        after = route[duration.end():].strip(" .!?,:")
        # Do not treat a forecast window, cost or a follow-up as a new itinerary.
        stops = before if not after else (after if prefix and not before else "")
        non_tour = re.search(r"\b(?:thời tiết|thoi tiet|dự báo|du bao|so sánh|so sanh|khoảng cách|khoang cach|"
                             r"(?:tour|lịch trình|hành trình|lịch)\s+(?:này|cũ|trên|đã lưu)|giá vé|(?<!đánh )giá tour|"
                             r"(?:xem|tham khảo|hỏi|báo) giá|chi phí|bao nhiêu|bao xa|có nên|đổi ngày|đã đặt|"
                             r"ảnh|hình ảnh|bản tin|lịch sử|thuyết minh|cảnh báo|rủi ro|dự tính tiền)\b", text, re.I)
        if stops and not non_tour and "\n" not in stops and not re.match(r"^(?:giá|vé|mưa|bão|ảnh|tin tức)\b", text, re.I):
            parts = ROUTE_SEPARATOR.split(stops) if ROUTE_SEPARATOR.search(stops) else stops.split(",")
            compact_route = len(parts) > 1 and all(re.search(r"[^\W\d_]", part) for part in parts)
            if not compact_route and len(parts) == 1 and prefix and end < len(text):
                # A one-stop review needs a concrete departure and a named destination.
                from coverage_registry import RECOGNIZED_PLACES, _norm
                compact_route = _norm(stops) in RECOGNIZED_PLACES
    return bool(
        len({int(m[1]) for m in DAY_MARKER.finditer(normalize_tour_layout(text))}) >= 2
        or compact_route
    )


def requested_weather_date(text):
    """Distinguish one absolute calendar date from a relative forecast window."""
    dates = re.findall(
        r"(?<![\w/])(\d{1,2})(?:\s*[./-]\s*|\s+tháng\s+)(\d{1,2})"
        r"(?:(?:\s*[./-]\s*|\s+năm\s+)(\d{4}))?(?![\w/])",
        text or "", re.I)
    if not dates:
        return False, None
    if len(dates) != 1 or not dates[0][2]:
        return True, None
    day, month, year = map(int, dates[0])
    try:
        return True, date(year, month, day).isoformat()
    except ValueError:
        return True, None


_EN_DEPARTURE = re.compile(
    r"^[ \t]*(?:tour[ \t]+)?(?:departure(?: date)?|start date|depart(?:s|ing)?|starts?)"
    r"(?:[ \t]*[:：][ \t]*|[ \t]+)(?:on[ \t]+)?([^\r\n]{1,48})[ \t]*$", re.I | re.M)
_MONTHS = ("january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december")


def _english_date(value, today):
    """Require an explicit departure label and an unambiguous date order."""
    text = " ".join(value.lower().rstrip(". \t").split())
    if text in ("today", "tomorrow"):
        return (today + timedelta(days=int(text == "tomorrow"))).isoformat()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
        match = re.fullmatch(r"(?:(\d{1,2}) ([a-z]+)|([a-z]+) (\d{1,2}),?) (\d{4})", text)
        if match:
            month = match[2] or match[3]
            number = next(i for i, name in enumerate(_MONTHS, 1) if month in (name, name[:3]))
            return date(int(match[5]), number, int(match[1] or match[4])).isoformat()
    except (ValueError, StopIteration):
        pass
    return None


def requested_departure(query, today=None):
    """Explicit scenario only, independent of any date printed in a tour."""
    today = today or datetime.now(timezone(timedelta(hours=7))).date()
    raw = str(query or "").replace("\r\n", "\n").replace("\r", "\n")
    labels = _EN_DEPARTURE.findall(raw)
    if labels:
        choices = {_english_date(label, today) for label in labels}
        if re.search(_DEPARTURE_ACTION, raw, re.I):
            choices.add(_vietnamese_departure(raw, today))
        return choices.pop() if len(choices) == 1 else None
    return _vietnamese_departure(raw, today)


def _vietnamese_departure(raw, today):
    text = " ".join(raw.split())
    action = _DEPARTURE_ACTION
    separator = _DEPARTURE_SEPARATOR
    relative = r"(ngày mai|hôm nay|mai)"
    m = re.search(action + separator + r"(?:từ\s+|vào\s+)?"+relative+r"\b", text, re.I)
    if not m:
        m = re.search(r"\b"+relative+r"\s+"+action+r"\b", text, re.I)
    if m:
        return (today + timedelta(days=int(m[1].casefold() != "hôm nay"))).isoformat()
    m = re.search(action+separator+r"(?:vào\s+|từ\s+)?(?:ngày\s+)?(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})\b", text, re.I)
    if m:
        try:
            return date(int(m[3]),int(m[2]),int(m[1])).isoformat()
        except ValueError:
            return None
    m = re.search(action+separator+r"(?:vào\s+|từ\s+)?(?:ngày\s+)?(\d{4}-\d{2}-\d{2})\b", text, re.I)
    if m:
        try:
            return date.fromisoformat(m[1]).isoformat()
        except ValueError:
            return None
    return None


def resolve_departure(raw, today=None):
    """Only explicit date/range or explicit departure-relative wording."""
    today = today or datetime.now(timezone(timedelta(hours=7))).date()
    raw = raw or ""
    headers = calendar_headers(raw)
    heading = DAY_MARKER.search(raw)
    headings = [m.start() for m in [heading, *headers[:1]] if m]
    head = raw[:min(headings)] if headings else raw
    # A separate hypothetical line can override the source schedule.
    scenario = next((line for line in reversed(raw.splitlines()) if re.match(r"^\s*nếu\b", line, re.I)), "")
    explicit = requested_departure(scenario, today) or requested_departure(head, today)
    if explicit:
        return explicit
    review = TOUR_REVIEW.match(head.strip()) if heading else None
    if review:
        date_phrase = head.strip()[review.end():].strip()
        if re.fullmatch(r"(?:(?:vào|cho)\s+)?(?:ngày\s+)?\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{4}", date_phrase, re.I):
            return requested_departure("khởi hành " + re.sub(r"^cho\s+", "", date_phrase, flags=re.I), today)
    m = re.search(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\s*[-–—]\s*(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])", head)
    if m:
        try:
            last = date(int(m[6]), int(m[5]), int(m[4]))
            first_month_day = int(m[2]), int(m[1])
            first_year = int(m[3]) if m[3] else last.year - (first_month_day > (last.month, last.day))
            first = date(first_year, *first_month_day)
            return first.isoformat() if first <= last else None
        except ValueError:
            return None
    anchor = next(((i, h) for i, h in enumerate(headers) if h[3]), None)
    if len(headers) >= 2 and anchor:
        try:
            i, h = anchor
            first = date(int(h[3]), int(h[2]), int(h[1])) - timedelta(days=i)
            for i,h in enumerate(headers):
                expected=first+timedelta(days=i)
                if (expected.day,expected.month)!=(int(h[1]),int(h[2])) or (h[3] and int(h[3])!=expected.year):
                    return None
                if h[4] and WEEKDAYS.get(" ".join(h[4].lower().split()))!=expected.weekday():
                    return None
            return first.isoformat()
        except ValueError:
            pass
    return None


# A poster may use "14:30 Quốc Học" rather than "14:30: Quốc Học".
LOOSE_SLOT = re.compile(r"^[ \t]*" + CLOCK + r"(?:[ \t]*" + _TIME_TO + r"[ \t]*" + CLOCK + r")?[ \t]+(?=\S)", re.I)
_TWELVE_HOUR = r"(\d{1,2})(?::(\d{2}))?[ \t]*([ap]\.?m\.?)?"
_EN_SLOT = re.compile(
    r"^[ \t]*" + _TWELVE_HOUR + r"(?:[ \t]*" + _TIME_TO + r"[ \t]*" + _TWELVE_HOUR + r")?"
    r"(?:[ \t]*\([^)\n]{1,120}\))?(?:[ \t]*[:：][ \t]*|[ \t]+(?=\S))", re.I)


def _time_slot(line):
    match = _EN_SLOT.match(line)
    if match and (match[3] or match[6]):
        return match
    return SLOT.match(line) or LOOSE_SLOT.match(line)


def _slot_times(match):
    if match.re is not _EN_SLOT:
        return (int(match[1])*60 + int(match[2]),
                int(match[3])*60 + int(match[4]) if match[3] is not None else None)
    # Do not guess a missing AM or PM or treat 1 PM as 01:00.
    def minutes(hour, minute, suffix):
        return (int(hour) % 12 + (12 if suffix.lower().startswith("p") else 0))*60 + int(minute or 0)
    pairs = [match.groups()[:3]]
    if match[4] is not None:
        pairs.append(match.groups()[3:])
    if any(not suffix or not 1 <= int(h) <= 12 or int(m or 0) > 59 for h, m, suffix in pairs):
        return None, None
    return minutes(*pairs[0]), minutes(*pairs[1]) if len(pairs) == 2 else None

BULLET = re.compile(r"^[ \t]*[•●▪◦][ \t]*")
# Explicit activity leads can start an untimed event, even after a timed one.
# Indented continuation lines remain attached to their preceding event.
UNTIMED_ACTIVITY = re.compile(r"^(?:đón|tiễn|di chuyển|khởi hành|nhận phòng|trả phòng|out phòng|bay|đi\s+(?:xe|tàu|phà)|tàu\s+(?:hỏa|hoả|cao tốc)|ăn\s+(?:sáng|trưa|tối)|dùng\s+bữa|tham quan|tự do|nghỉ ngơi|mua sắm|visit|breakfast|lunch|dinner|check[- ](?:in|out)|(?:transfer|bus|coach|taxi|flight|train|ferry) from)\b", re.I)
def event_start(line):
    line=BULLET.sub("",line)
    return _time_slot(line) or PART.match(line)

def events(text):
    """Keep exact stated time and associated original multiline activity text."""
    rows=[]
    active=None
    for line in (text or "").splitlines():
        bullet=bool(BULLET.match(line))
        line=BULLET.sub("",line)
        m=_time_slot(line)
        part=PART.match(line)
        if m or part:
            if m:
                a,b=_slot_times(m)
                start=f"{a//60:02d}:{a%60:02d}" if a is not None else None
                end=f"{b//60:02d}:{b%60:02d}" if b is not None else None
                active={"start":start,"end":end,"part":None,"start_min":a,"end_min":b,"text":line[m.end():].strip()}
                if a is None:
                    active.update(time_ambiguous=True, text=line.strip())
                # SLOT consumes annotations such as "(Tùy chọn)" before the colon.
                # Keep the verbatim activity separate from its routing constraints.
                active["choice"] = bool(CHOICE.search(m[0]))
                active["extra"] = bool(EXTRA.search(m[0]))
            else:
                active={"start":None,"end":None,"part":part[1],"start_min":None,"end_min":None,"text":line[part.end():].strip()}
            rows.append(active)
        elif bullet and line.strip():
            active={"start":None,"end":None,"part":None,"start_min":None,"end_min":None,"text":line.strip()}
            rows.append(active)
        elif UNTIMED_ACTIVITY.match(line) or (active is None and UNTIMED_ACTIVITY.match(line.lstrip())):
            active={"start":None,"end":None,"part":None,"start_min":None,"end_min":None,"text":line.strip()}
            rows.append(active)
        elif active is not None and line.strip():
            # Do not include page-heading repetitions in the event description.
            if not re.match(r"^\s*Tour\s+.+\d+\s*ngày\s+\d+\s*đêm\s*$",line,re.I):
                active["text"] += "\n"+line.strip()
    for row in rows:
        row["modes"]=modes(row["text"])
        row["choice"]=bool(row.get("choice") or CHOICE.search(row["text"]))
        row["extra"]=bool(row.get("extra") or EXTRA.search(row["text"]))
        start, end = row["start_min"], row["end_min"]
        row["duration_minutes"] = end - start if start is not None and end is not None and end > start else None
        row["duration_basis"] = "PROGRAMME_WINDOW" if row["duration_minutes"] is not None else "REQUIRES_CONFIRMATION"
    return rows



# Strict source-based transfer extraction; no guessed endpoint or automatic city
# substitution for an airport, port, hotel or station.
TRANSFER = re.compile(r"\b(?:xe|ô tô|cano|ca nô|tàu|phà|cáp treo|xuồng|ghe|thuyền|đò|máy bay|chuyến bay|bay|di chuyển|khởi hành|đưa đoàn|đón đoàn|tiễn đoàn|bus|taxi|car|flight|ferry|train|coach|transfer)\b", re.I)
_UNSPECIFIED_TRANSFER = re.compile(r"\btransfer\s+from\s+.{1,256}?\s+to\s+\S", re.I)
MODE_LABELS = {"AIR":"Máy bay","SEA":"Tàu biển/cano","CABLE":"Cáp treo",
               "RAIL":"Đường sắt","INLAND_WATER":"Đường thủy nội địa","ROAD":"Đường bộ"}


def _exact_pair(clause, places):
    # Match an English source's unaccented spelling only against already
    # recognized endpoints. Keep punctuation, reject collisions and never
    # turn an alias into a new entity, coordinate or provider lookup.
    english = re.search(r"\bfrom\s+.{1,256}?\s+to\s+", clause, re.I)
    by_label = {}
    for place in places:
        name = place.get("name")
        if not isinstance(name, str) or not name:
            continue
        labels = {name.casefold()}
        if english:
            folded = "".join(c for c in unicodedata.normalize("NFD", name.casefold())
                             if unicodedata.category(c) != "Mn").replace("đ", "d")
            if folded and folded.isascii():
                labels.add(folded)
        for label in labels:
            by_label.setdefault(label, []).append(place)
    names = sorted(by_label, key=lambda s:(-len(s),s))
    # Require two full recognized names connected directly by an explicit
    # directional separator. Do not accept a third place or an alternative.
    if len(names) < 2 or CHOICE.search(clause):
        return None
    # A bounded alternation avoids scanning every pair or matching arbitrary prose.
    alternation="|".join(re.escape(n) for n in names[:80])
    pattern = r"(?<!\w)(" + alternation + r")\s*(?:→|->|–|—|(?<!\w)(?:đến|to)\b|\s-\s)\s*(" + alternation + r")(?!\w)"
    matches=list(re.finditer(pattern,clause,re.I))
    if len(matches)!=1:
        return None
    m=matches[0]
    # A city embedded in a more specific facility is not a confirmed endpoint.
    # Also reject chains such as A – B – C, or a direction with a third place.
    before=clause[:m.start()].rstrip()
    after=clause[m.end():].lstrip()
    # A direct estimate cannot stand in for a multi-stop journey, even
    # when the intermediate waypoint itself has not been resolved.
    outside = before + " " + after
    if re.search(r"\b(?:qua|ghé|via|through|stop at)\b", outside, re.I):
        return None
    if re.search(r"(?<!\w)(?:" + alternation + r")(?!\w)", outside, re.I):
        return None
    if re.search(r"\b(?:sân bay(?:\s+quốc tế)?|cảng(?:\s+biển)?|bến(?:\s+tàu|\s+xe|\s+phà)?|ga(?:\s+tàu|\s+đường sắt)?|nhà ga|khách sạn|nhà hàng|đảo|airport|station|terminal|hotel|port)\s*$",before,re.I):
        return None
    if re.match(r"^(?:→|->|–|—|-\s|/|đến\b|to\b|(?:international )?airport\b|(?:train |bus |railway |cable car )?station\b|(?:bus |ferry )?terminal\b|hotel\b|port\b)",after,re.I):
        return None
    if re.search(r"(?:→|->|–|—|-\s*|/)$",before):
        return None
    # Reject duplicate labels unless there is exactly one matching record.
    # A same-name facility must not inherit the last row's coordinates.
    candidates = [by_label.get(label.casefold(), []) for label in (m[1], m[2])]
    if any(len(group) != 1 for group in candidates):
        return None
    a, b = (group[0] for group in candidates)
    if any(p.get("resolution_status") == "AMBIGUOUS" for p in (a, b)):
        return None
    if not a or not b or a["name"]==b["name"]:
        return None
    return a,b


def _coord(p):
    if p.get("display_only") or p.get("coordinate_scope")=="AREA_ONLY":
        return None
    # A recognized label is not necessarily a routable point.
    if p.get("route_ready") is False or p.get("resolution_status") in {
        "UNRESOLVED", "AMBIGUOUS", "COORDINATES_REQUIRED"
    }:
        return None
    a,b=p.get("lat"),p.get("lon")
    if not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in (a,b)):
        return None
    if not (-90<=a<=90 and -180<=b<=180):
        return None
    return f"{b},{a}"


def valid_leg_geometry(geometry):
    """Shared validation at the tour/workspace boundary."""
    from geo_temporal_intelligence import validated_route_geometry
    return validated_route_geometry(geometry)


def ordered_transfer_clauses(activity):
    """Split explicit consecutive mode statements, never alternative choices."""
    clauses = [c.strip() for c in re.split(r"(?<=[.!?])\s+|\n+|;\s*", activity) if c.strip()]
    if CHOICE.search(activity) or EXTRA.search(activity):
        return clauses
    out = []
    for clause in clauses:
        parts = [p.strip(" ,") for p in re.split(r"\s*,?\s+(?:sau đó|tiếp đó|rồi|then)\s+", clause, flags=re.I)]
        if len(parts) > 1 and all(len(modes(p)) == 1 and TRANSFER.search(p) for p in parts):
            out.extend(parts)
        else:
            out.append(clause)
    return out


def _road_estimate(payload, origin, destination):
    """Admit the same fresh, positive receipt for metrics, warnings and the map."""
    from geo_temporal_intelligence import geometry_matches_endpoints, route_payload

    if payload.get("disabled"):
        return {"provider_state": "NOT_REQUESTED"}
    rejected = {"provider_state": "ERROR"}
    if payload.get("ok") is not True or payload.get("provider", "osrm") != "osrm":
        return rejected
    freshness = payload.get("freshness") or {}
    state = str(freshness.get("state")).upper()
    if state not in {"LIVE", "CACHE"}:
        return rejected
    if state == "CACHE" and ("age_seconds" in freshness or "ttl_seconds" in freshness):
        age, ttl = freshness.get("age_seconds"), freshness.get("ttl_seconds")
        if not (all(type(v) in (int, float) and math.isfinite(v) for v in (age, ttl))
                and 0 <= age < ttl):
            return rejected

    # Simple injected providers can return normalized data without HTTP fields.
    data = payload.get("data") or {}
    if "status_code" in payload or "code" in data:
        data = route_payload(payload)
    routes = data.get("routes")
    if not isinstance(routes, list) or not routes or not isinstance(routes[0], dict):
        return rejected
    route = routes[0]
    meters, seconds = route.get("distance"), route.get("duration")
    if not all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in (meters, seconds)):
        return rejected
    estimate = {"distance_km": round(meters / 1000, 1), "duration_minutes": max(1, round(seconds / 60)),
                "status": "ROAD_ESTIMATE_AVAILABLE", "provider_state": state}
    if route.get("geometry") is not None:
        geometry = valid_leg_geometry(route["geometry"])
        if not geometry or not geometry_matches_endpoints(geometry, origin, destination):
            return rejected
        if payload.get("provider") == "osrm":
            estimate.update(route_geometry=geometry, route_geometry_status="OSRM_" + state + "_GEOMETRY")
    return estimate


def transfer_segments(rows, places, route_provider=None, budget=None, cache=None):
    """Extract source-backed legs, with bounded road routing when endpoints are explicit."""
    budget=budget if budget is not None else [4]
    cache=cache if cache is not None else {}
    segments=[]
    for event_index, ev in enumerate(rows):
        clauses = ordered_transfer_clauses(ev["text"])
        transfer_clauses = [clause for clause in clauses if (modes(clause) and TRANSFER.search(clause))
                            or _UNSPECIFIED_TRANSFER.search(clause)]
        for clause_index, clause in enumerate(transfer_clauses):
            mm=modes(clause)
            # The stated time belongs to the complete event, not individual legs.
            # Preserve it as a window, never as a measured travel duration.
            row={"source_text":clause,"source_activity":ev["text"],"event_index":event_index,
                 "segment_index":clause_index,"time_scope":"SHARED_EVENT_WINDOW" if len(transfer_clauses)>1 else "EVENT_WINDOW",
                 "start":ev["start"],"end":ev["end"],"part":ev["part"],
                 "modes":mm,"mode_label":" / ".join(MODE_LABELS[k] for k in mm) or "Chưa rõ phương tiện",
                 "choice":bool(ev["choice"] or ev["extra"]),"origin":None,"destination":None,
                 "distance_km":None,"duration_minutes":None,"status":"ENDPOINTS_REQUIRED"}
            pair=_exact_pair(clause,places)
            if pair:
                a,b=pair
                unresolved = any(p.get("resolution_status") in {"UNRESOLVED", "AMBIGUOUS"} for p in pair)
                row.update(origin=a["name"],destination=b["name"],
                           origin_entity_id=a.get("entity_id"), destination_entity_id=b.get("entity_id"),
                           status="ENDPOINTS_REQUIRED" if unresolved else "MODE_OR_SERVICE_CONFIRM")
                if unresolved:
                    segments.append(row)
                    continue
                if mm==["ROAD"] and not row["choice"]:
                    ac,bc=_coord(a),_coord(b)
                    if ac and bc:
                        key=ac+";"+bc
                        row["status"]="ROAD_DATA_UNAVAILABLE"
                        if key not in cache and route_provider and budget[0]>0:
                            budget[0]-=1
                            try:
                                cache[key] = _road_estimate(route_provider(key), a, b)
                            except Exception:
                                cache[key] = {"provider_state": "ERROR"}
                        row.update(cache.get(key,{}))
                    else:
                        row["status"]="COORDINATES_REQUIRED"
            if row["choice"] or len(mm)>1:
                row["status"]="CHOICE_OR_MODE_REQUIRED"
            segments.append(row)
    return segments



def transfer_continuity(segments):
    """Review consecutive extracted legs, not a proof of a complete route.

    Never bridge over an unresolved or optional leg. Different endpoint labels
    may represent facilities in the same area, so request review rather than
    asserting that a transfer is definitely missing.
    """
    result = []
    for i, (previous, following) in enumerate(zip(segments, segments[1:])):
        origin = previous.get("destination")
        destination = following.get("origin")
        row = {"from_segment": i, "to_segment": i + 1,
               "previous_destination": origin, "next_origin": destination,
               "connection_mode": None, "distance_km": None, "duration_minutes": None}
        if any(leg.get("choice") or len(leg.get("modes", [])) != 1
               or leg.get("status") == "CHOICE_OR_MODE_REQUIRED" for leg in (previous, following)):
            row["status"] = "CHOICE_REVIEW"
        elif (not origin or not destination or any(leg.get("status") == "ENDPOINTS_REQUIRED"
                                                    for leg in (previous, following))):
            row["status"] = "ENDPOINTS_REVIEW"
        elif (previous.get("destination_entity_id") and following.get("origin_entity_id")
              and previous["destination_entity_id"] != following["origin_entity_id"]):
            row["status"] = "CONNECTION_REVIEW"
        elif origin.casefold() == destination.casefold():
            row["status"] = "ENDPOINT_LABEL_MATCH"
        else:
            row["status"] = "CONNECTION_REVIEW"
        result.append(row)
    return result


def _scheduled_gap_use(activities, previous_end, next_start):
    """Subtract required windows and break contiguous gaps at stated appointments."""
    windows = []
    appointments = []
    for event_index, event in activities:
        start, end = event["start_min"], event["end_min"]
        if event["choice"] or event["extra"] or start is None:
            continue
        if end is None:
            if previous_end < start < next_start:
                # A stated meeting time is a commitment with unknown duration.
                appointments.append((start, start, event_index))
        elif end > start and end > previous_end and start < next_start:
            windows.append((max(previous_end, start), min(next_start, end), event_index))
    if not windows and not appointments:
        return {}
    occupied = 0
    longest = 0
    covered_until = previous_end
    for start, end, _ in sorted(windows + appointments):
        longest = max(longest, start - covered_until)
        occupied += max(0, end - max(start, covered_until))
        covered_until = max(covered_until, end)
    return {"scheduled_activity_indices": sorted(i for _, _, i in windows),
            **({"scheduled_appointment_indices": sorted(i for _, _, i in appointments)} if appointments else {}),
            "scheduled_activity_minutes": occupied,
            "remaining_window_upper_bound_minutes": next_start - previous_end - occupied,
            "longest_unoccupied_window_minutes": max(longest, next_start - covered_until)}


def source_schedule_budget(rows):
    required = [row for row in rows if not (row["choice"] or row["extra"])]
    durations = [row["duration_minutes"] for row in required if row["duration_minutes"] is not None]
    schedule = _scheduled_gap_use(enumerate(rows), 0, 24 * 60)
    occupied = schedule["scheduled_activity_minutes"] if schedule.get("scheduled_activity_indices") else None
    return {"fixed_window_minutes": occupied, "unbounded_required_items": len(required) - len(durations),
            "choice_or_optional_items": len(rows) - len(required),
            "overlapping_fixed_windows": occupied is not None and occupied < sum(durations),
            "total_confirmed_minutes": None}


def _road_window_warnings(rows, segments):
    """Compare estimates with the source window without assigning times to legs."""
    for index, group in groupby(segments, key=lambda leg: leg["event_index"]):
        event = rows[index]
        start, end = event["start_min"], event["end_min"]
        if start is None or event["choice"] or event["extra"]:
            continue
        deadline = event["end"]
        if end is None:
            # An open departure can still conflict with the next required
            # appointment. Never skip an untimed stop or cross a date boundary.
            following = next((rows[j] for j in range(index + 1, len(rows))
                              if not (rows[j]["choice"] or rows[j]["extra"])), None)
            if following is None or following["start_min"] is None:
                continue
            end, deadline = following["start_min"], following["start"]
            if following["end_min"] is not None and following["end_min"] <= end:
                continue
        if end <= start:
            continue
        available = end - start
        legs = list(group)
        estimated = [leg for leg in legs if leg["status"] == "ROAD_ESTIMATE_AVAILABLE"
                     and leg["modes"] == ["ROAD"] and not leg["choice"]]
        # Sum only a complete sequence of consecutive, identified road legs.
        # Otherwise each valid estimate can still exceed the entire window.
        connected = (len(legs) > 1 and len(estimated) == len(legs)
                     and all(isinstance(leg.get(k), str) and leg[k].strip()
                             for leg in legs for k in ("origin_entity_id", "destination_entity_id"))
                     and all(a["destination_entity_id"] == b["origin_entity_id"]
                             for a, b in zip(legs, legs[1:])))
        for chain in ([legs] if connected else ([leg] for leg in estimated)):
            minutes = sum(leg["duration_minutes"] for leg in chain)
            if minutes > available:
                span = f"{chain[0]['origin']} – {chain[-1]['destination']}"
                count = f" ({len(chain)} chặng)" if len(chain) > 1 else ""
                yield (f"{span}{count} cần khoảng {minutes} phút đi đường bộ. "
                       f"Từ {event['start']} đến {deadline} có {available} phút, "
                       f"ước tính thiếu {minutes - available} phút. Cần đối chiếu với điều hành.")


def transfer_time_review(segments, *, schedule=()):
    """Consider only source windows, with no inferred arrival, boarding or transit time."""
    def minute(value):
        if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            return None
        return int(value[:2]) * 60 + int(value[3:])
    output = []
    for i, (previous, following) in enumerate(zip(segments, segments[1:])):
        row = {"from_segment": i, "to_segment": i + 1,
               "previous_end": previous.get("end"), "next_start": following.get("start"),
               "window_gap_minutes": None, "required_transfer_minutes": None,
               "check_in_deadline": None, "feasibility": "UNCONFIRMED"}
        if any(leg.get("choice") or len(leg.get("modes", [])) != 1 for leg in (previous, following)):
            row["status"] = "CHOICE_REVIEW"
        elif (any(type(leg.get("event_index")) is not int for leg in (previous, following))
              or not 0 <= previous["event_index"] < following["event_index"]
              or any(leg.get("time_scope") != "EVENT_WINDOW" for leg in (previous, following))):
            row["status"] = "SHARED_OR_UNCLEAR_WINDOW"
        else:
            a, b, c, d = (minute(leg.get(key)) for leg, key in
                          ((previous, "start"), (previous, "end"), (following, "start"), (following, "end")))
            first = previous["event_index"] + 1
            middle = list(enumerate(schedule[first:following["event_index"]], first))
            overnight_ambiguous = any(
                not (event["choice"] or event["extra"])
                and event["start_min"] is not None and event["end_min"] is not None
                and event["end_min"] <= event["start_min"] for _, event in middle)
            if b is None or c is None:
                row["status"] = "TIME_REQUIRED"
            elif overnight_ambiguous or (a is not None and b <= a) or (d is not None and d <= c):
                row["status"] = "DATE_OR_TIME_RANGE_REVIEW"
            else:
                gap = c - b
                row["window_gap_minutes"] = gap
                row["status"] = "OVERLAPPING_WINDOWS" if gap < 0 else "NO_WINDOW_GAP" if gap == 0 else "WINDOW_GAP_ONLY"
                if gap > 0:
                    row.update(_scheduled_gap_use(middle, b, c))
                    if row.get("remaining_window_upper_bound_minutes") == 0:
                        row["status"] = "WINDOW_OCCUPIED"
        output.append(row)
    return output



def transfer_delay_scenarios(segments, delays=(0, 15, 30)):
    """Offline sensitivity analysis of explicit, independent road event windows.

    Delay values are hypothetical minutes, never forecasts. A nonnegative
    margin is not proof of feasibility (boarding, traffic, rest and other
    activities remain unconfirmed). No schedule or source is changed.
    """
    if (not isinstance(segments, (list, tuple)) or len(segments) > 256
            or not isinstance(delays, (list, tuple)) or not 1 <= len(delays) <= 8
            or any(type(v) is not int or not 0 <= v <= 180 for v in delays)
            or len(set(delays)) != len(delays)):
        raise ValueError("Invalid simulation scope")
    def minute(value):
        if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            return None
        return int(value[:2]) * 60 + int(value[3:])
    result = []
    for i, leg in enumerate(segments):
        if not isinstance(leg, dict):
            raise ValueError("Invalid segment")
        start, end = minute(leg.get("start")), minute(leg.get("end"))
        duration = leg.get("duration_minutes")
        valid = (leg.get("modes") == ["ROAD"] and not leg.get("choice")
                 and leg.get("time_scope") == "EVENT_WINDOW"
                 and leg.get("status") == "ROAD_ESTIMATE_AVAILABLE"
                 and start is not None and end is not None and end > start
                 and type(duration) in (int, float) and math.isfinite(duration)
                 and 0 < duration <= 1440)
        cases = []
        if valid:
            for delay in sorted(delays):
                margin = end - start - duration - delay
                cases.append({"hypothetical_delay_minutes": delay,
                              "window_margin_minutes": margin,
                              "state": "WINDOW_EXCEEDED" if margin < 0 else "WITHIN_WINDOW_ONLY"})
        result.append({"segment_index": i, "state": "SCENARIO_ESTIMATE_ONLY" if valid else "INSUFFICIENT_INPUT",
                       "cases": cases, "feasibility_verified": False})
    return {"segments": result, "hypothetical": True, "schedule_changed": False,
            "provider_calls": 0, "execution_authorized": False,
            "publication_authorized": False}


def connected_delay_review(segments, delays=(0, 15, 30)):
    """Hypothetical first-leg delay propagation within explicit road chains.

    A chain needs consecutive source events, non-overlapping same-day
    windows, exact matching endpoint IDs and positive independent estimates.
    Unallocated gaps are assumed available only in this simulation; no
    check-in, service duration, traffic or feasibility is certified.
    """
    checked = transfer_delay_scenarios(segments, delays)
    def minute(value):
        return int(value[:2])*60+int(value[3:])
    chains=[]
    active=[]
    for i, leg in enumerate(segments):
        valid=(checked["segments"][i]["state"]=="SCENARIO_ESTIMATE_ONLY"
               and type(leg.get("event_index")) is int and leg["event_index"]>=0
               and all(isinstance(leg.get(k),str) and leg[k].strip()
                       for k in ("origin_entity_id","destination_entity_id")))
        if not valid:
            if len(active)>1: chains.append(active)
            active=[]
            continue
        if active:
            prev=segments[active[-1]]
            connected=(leg["event_index"]==prev["event_index"]+1
                       and prev["destination_entity_id"]==leg["origin_entity_id"]
                       and minute(prev["end"])<=minute(leg["start"]))
            if not connected:
                if len(active)>1: chains.append(active)
                active=[]
        active.append(i)
    if len(active)>1: chains.append(active)
    out=[]
    for chain in chains:
        cases=[]
        for delay in sorted(delays):
            arrival=None
            impacts=[]
            for pos,i in enumerate(chain):
                leg=segments[i]
                start,end=minute(leg["start"]),minute(leg["end"])
                actual_start=max(start,arrival) if arrival is not None else start
                arrival=actual_start+leg["duration_minutes"]+(delay if pos==0 else 0)
                impacts.append({"segment_index":i,
                    "start_delay_minutes":actual_start-start,
                    "window_overrun_minutes":max(0,arrival-end)})
            cases.append({"hypothetical_first_leg_delay_minutes":delay,
                          "segments":impacts,
                          "downstream_start_delay":any(r["start_delay_minutes"]>0 for r in impacts[1:])})
        out.append({"segment_indices":chain,"cases":cases})
    return {"chains":out,"hypothetical":True,"unallocated_gap_assumed_available":True,
            "feasibility_verified":False,"schedule_changed":False,"provider_calls":0,
            "execution_authorized":False,"publication_authorized":False}


# Operational intelligence: classify explicit activity evidence, not inferred
# booking status or destination facts. No external calls or route-specific rules.
_SERVICE_CHECKS = (
    ("Lưu trú", r"\b(?:khách sạn|resort|nhận phòng|trả phòng|out phòng|homestay)\b",
     "Xác nhận tên cơ sở, giờ nhận/trả phòng, danh sách phòng và hành lý."),
    ("Ăn uống", r"\b(?:ăn sáng|ăn trưa|ăn tối|nhà hàng|buffet|dùng bữa)\b",
     "Xác nhận số suất, giờ phục vụ, dị ứng và nhu cầu ăn uống của đoàn."),
    ("Tham quan", r"\b(?:tham quan|vé|bảo tàng|di tích|công viên|chùa|đền)\b",
     "Xác nhận giờ mở cửa, vé, quy định tham quan và khả năng tiếp cận."),
    ("Mua sắm", r"\b(?:mua sắm|cơ sở đặc sản|cửa hàng|shopping)\b",
     "Xác nhận thời gian dừng và phạm vi dịch vụ; khách tự quyết định mua sắm."),
    ("Sự kiện", r"\b(?:hội nghị|hội thảo|gala|giao lưu|team building)\b",
     "Xác nhận địa điểm, giờ tập trung, chương trình và đầu mối tổ chức."),
    ("Nghỉ dưỡng", r"\b(?:spa|tắm khoáng|nghỉ dưỡng)\b",
     "Xác nhận phạm vi đã đặt, thời gian phục vụ và điều kiện sử dụng."),
)
_MODE_CHECKS = {
    "AIR": ("Xác nhận chuyến bay, sân bay và thời gian làm thủ tục.",
            "Nếu chuyến bay thay đổi, phối hợp điều hành cập nhật giờ đón và các dịch vụ nối tiếp.",
            "Nếu không thể thực hiện, thống nhất lịch mới và phương án lưu trú với điều hành."),
    "SEA": ("Xác nhận vé, bến, lịch tàu và thông báo của đơn vị vận chuyển.",
            "Nếu chuyến tàu bị hoãn, xem xét hoạt động trên bờ đã xác minh.",
            "Nếu không có chuyến phù hợp được phép hoạt động, điều hành xác nhận đổi lịch hoặc lưu trú."),
    "INLAND_WATER": ("Xác nhận bến, đơn vị phục vụ và thông báo vận hành.",
            "Nếu hoạt động đường thủy không thực hiện được, xem xét trải nghiệm trên bờ phù hợp.",
            "Điều hành xác nhận thay hoặc bỏ hoạt động nếu không có dịch vụ phù hợp."),
    "CABLE": ("Xác nhận giờ hoạt động, vé và thông báo của đơn vị vận hành.",
              "Nếu cáp treo ngừng hoạt động, xem xét điểm cùng nhóm trải nghiệm đã kiểm chứng.",
              "Điều hành xác nhận đổi hoặc bỏ điểm nếu không có phương án phù hợp."),
    "RAIL": ("Xác nhận ga, số hiệu tàu, vé và thời gian đón/tiễn.",
             "Nếu tàu đổi giờ, cập nhật dịch vụ nối tiếp và thời gian tập trung.",
             "Nếu chuyến bị hủy, điều hành xác nhận phương án thay thế phù hợp."),
    "ROAD": ("Xác nhận điểm đón/trả, thời gian chặng và tình trạng lưu thông.",
             "Nếu thời gian thực tế không đủ, ưu tiên giữ dịch vụ cố định và rà lại điểm linh hoạt.",
             "Nếu tuyến không thể thực hiện, điều hành xác nhận tuyến hoặc lịch thay thế."),
}


def operational_day_profile(day, issues):
    """Evidence-linked tasks and conditional alternatives for a parsed day."""
    checks = []
    for ev in day["events"]:
        activity = ev["text"]
        for label, pattern, task in _SERVICE_CHECKS:
            if re.search(pattern, activity, re.I):
                checks.append({"category": label, "time": ev["start"] or ev["part"],
                               "status": "NEEDS_CONFIRMATION",
                               "optional": bool(ev["choice"] or ev["extra"]),
                               "source_activity": activity,
                               "task": task})
        for mode in ev["modes"]:
            if mode in _MODE_CHECKS:
                checks.append({"category": MODE_LABELS[mode], "time": ev["start"] or ev["part"],
                               "status": "NEEDS_CONFIRMATION",
                               "optional": bool(ev["choice"] or ev["extra"]),
                               "source_activity": activity,
                               "task": _MODE_CHECKS[mode][0]})
    alternatives = [
        {"trigger": MODE_LABELS[m] + ": nếu dịch vụ hoặc điều kiện thực tế thay đổi",
         "plan_b": _MODE_CHECKS[m][1], "plan_c": _MODE_CHECKS[m][2],
         "status": "CONDITIONAL_NOT_CONFIRMED"}
        for m in day["modes"] if m in _MODE_CHECKS
    ]
    if any(i["code"] in {"TIME_OVERLAP", "ROAD_WINDOW_REVIEW", "TIME_RANGE_REVIEW",
                         "TIME_SEQUENCE_REVIEW", "TRANSFER_GAP_OCCUPIED", "CONNECTED_DELAY_REVIEW"}
           for i in issues):
        alternatives.append({"trigger": "Nếu điều hành xác nhận khung giờ không khả thi",
                             "plan_b": "Rà lại thứ tự điểm và thời lượng; giữ các dịch vụ có giờ cố định.",
                             "plan_c": "Thống nhất bỏ hoặc chuyển hoạt động linh hoạt; không tự sửa chương trình gốc.",
                             "status": "CONDITIONAL_NOT_CONFIRMED"})
    if any(i["code"] == "PASS_CONFIRM" for i in issues):
        alternatives.append({"trigger": "Nếu chặng qua đèo bị gián đoạn theo thông báo chính thức",
                             "plan_b": "Điều hành xác nhận khả năng đổi tuyến và cập nhật các dịch vụ nối tiếp.",
                             "plan_c": "Điều hành xác nhận đổi lịch hoặc lưu trú nếu không thể tiếp tục.",
                             "status": "CONDITIONAL_NOT_CONFIRMED"})
    missing = []
    if not day["date"]:
        missing.append("Ngày khởi hành để đối chiếu dữ liệu thời tiết.")
    if not day["places"]:
        missing.append("Địa điểm chính xác để chuẩn bị thuyết minh tại điểm.")
    if not day["events"]:
        missing.append("Khung giờ và hoạt động theo chương trình.")
    if any(not leg["origin"] or not leg["destination"] for leg in day["transfer_segments"]):
        missing.append("Điểm đầu/cuối cụ thể của các chặng chưa xác định.")
    if checks:
        missing.append("Tình trạng đặt chỗ, giờ vận hành và đầu mối dịch vụ chưa kiểm chứng.")
    return {"services": checks, "alternatives": alternatives, "missing": missing,
            "before": ["Đối chiếu các mục cần xác nhận với điều hành trước ngày tour."],
            "during": ["Cập nhật giờ thực tế, tình trạng dịch vụ và thay đổi đã được thống nhất."],
            "after": ["Ghi nhận dịch vụ đã thực hiện và vấn đề phát sinh để rút kinh nghiệm."]}

# Exact labels observed in the supplied public programmes. These are mention
# hints only, not verified geographic records or a substitute for the registry.
_SOURCE_LABELS = (
    "Sân bay Phú Bài","Quốc Học Huế","Phá Tam Giang","Đầm Chuồn","Cầu Trường Tiền",
    "Đại Nội Huế","Chùa Thiên Mụ","Làng hương Thủy Xuân","Lăng Minh Mạng",
    "Biển Mỹ Khê","Cầu Tình Yêu","Cá chép hóa rồng","Sông Hàn","Rừng dừa Bảy Mẫu",
    "Phố cổ Hội An","Chùa Linh Ứng","Bán đảo Sơn Trà","Cầu Rồng","Chợ Cồn",
    "Sân bay Đà Nẵng","Nội Bài","Chu Lai","Sa Kỳ","Lý Sơn","Đảo Bé","Đảo Lớn",
    "Hải đội Hoàng Sa","Chùa Hang","Hang Câu","Cổng Tò Vò","Bà Nà","Tắm Khoáng Thần Tài",
    "Núi Thần Tài",
)

@lru_cache(maxsize=1)
def _candidate_name_index():
    """Unpublished name observations only; never facts, coordinates or IDs."""
    from entity_resolution import normalize
    path=Path(__file__).resolve().parent/"data"/"warehouse"/"poi_name_candidates_v1.json"
    try:
        rows=json.loads(path.read_text(encoding="utf-8")).get("candidates",[])
    except (OSError,ValueError,AttributeError):
        return {}
    index={}
    for row in rows:
        if not isinstance(row,dict): continue
        if any(str(row.get(k) or "").upper().startswith("HOLD_") for k in ("candidate_status","identity_resolution_status","type_assignment_status")):
            continue
        label=row.get("canonical_name_candidate")
        if not isinstance(label,str) or not 3<=len(label)<=160: continue
        key=normalize(label)
        # No fuzzy matching or broad single-token candidate expansion.
        if len(key.split())<2: continue
        index.setdefault(key.split()[0],{}).setdefault(key,label)
    return index

# Do not turn figurative comparisons into visits. Mask only the compared
# name, retaining later visits and the untouched schedule used for display.
_CAPITAL = "[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ]"
_TITLE_WORD = _CAPITAL + r"[^\W\d_]*"
_COMPARISON = re.compile(
    r"(?i:\b(?:lãng mạn|đẹp|mát mẻ|thơ mộng|mộng mơ|hùng vĩ|y hệt|giống|được ví|tựa)\s+như[ \t]+)"
    rf"(?P<name>{_TITLE_WORD}(?:[ \t]+{_TITLE_WORD}){{0,5}})"
)
_NIGHT_ORIGIN = re.compile(r"(?i:\(khởi hành\s+(?P<time>(?:[01]?\d|2[0-3]):[0-5]\d)\s+(?:tối|đêm) hôm trước từ )(?P<origin>[^()\n]{1,60})\)")


def visit_text(text):
    text = _COMPARISON.sub(lambda m: m[0][:-len(m["name"])] + " " * len(m["name"]), text)
    text = _NIGHT_ORIGIN.sub(lambda m: " " * len(m[0]), text)
    # A landscape description alone has no unique map position.
    return re.sub(r"(?i)\bruộng bậc thang(?=\s*(?:[.,!;]|$))", lambda m: " " * len(m[0]), text)


def activity_mentions(text, places=()):
    """Evidence from actual activity, not from a day heading or guessed route."""
    from entity_resolution import normalize
    q=normalize(visit_text(text))
    pool={}
    for p in places:
        if not isinstance(p,dict) or not p.get("name"): continue
        name=p["name"]
        for alias in (name, *({"Bà Nà Hills":["Bà Nà"],"Hội An":["Phố cổ Hội An"],
                                "Sơn Trà":["Bán đảo Sơn Trà"],"Chùa Linh Ứng Sơn Trà":["Chùa Linh Ứng"],"Đại Nội":["Đại Nội Huế"]}.get(name,[]))):
            pool[normalize(alias)]={"label":alias,"resolved_name":None if p.get("resolution_status") == "UNRESOLVED" else name}
    for name in _SOURCE_LABELS:
        pool.setdefault(normalize(name),{"label":name,"resolved_name":None})
    # Bridge the complete name-observation catalog into source mention
    # extraction, while explicitly keeping unresolved candidates off the map.
    index=_candidate_name_index()
    for token in set(q.split()):
        for key,label in index.get(token,{}).items():
            pool.setdefault(key,{"label":label,"resolved_name":None})
    matches=[]
    for alias,row in pool.items():
        if not alias: continue
        for m in re.finditer(r"(?<!\w)"+re.escape(alias)+r"(?!\w)",q):
            matches.append((m.start(),m.end(),row))
    selected=[]; spans=[]
    for start,end,row in sorted(matches,key=lambda m:(m[0],-(m[1]-m[0]))):
        if any(start<b and end>a for a,b in spans): continue
        spans.append((start,end))
        selected.append(dict(row))
    return selected

def source_day_title(text):
    lines=[l.strip(" \t|") for l in str(text or "").splitlines() if l.strip()]
    if not lines: return ""
    if len(lines)>1 and re.match(r"^\d{1,2}/\d{1,2}",lines[0]) and not event_start(lines[1]) and not BULLET.match(lines[1]):
        # Calendar header may be on two separate lines in a poster.
        return " – ".join(lines[:2])
    return lines[0] if not event_start(lines[0]) and not BULLET.match(lines[0]) and not UNTIMED_ACTIVITY.match(lines[0]) else ""

def explicit_source_stop_labels(text):
    """Extract only standalone source headings and unambiguous transfer labels."""
    heading = next((line.strip() for line in (text or "").splitlines() if line.strip()), "")
    heading = re.sub(r"^(?:ngày\s+)?\d{1,2}\s*[./-]\s*\d{1,2}(?:\s*[./-]\s*\d{4})?\s*[:–—-]\s*", "", heading)
    heading = heading.rstrip(". ").strip()
    label = r"[^\W\d_][\wÀ-ỹ]*(?:[ \t]+[\wÀ-ỹ]+){0,5}"
    transfer = re.fullmatch(rf"(.+?)\s+từ\s+({label})\s+đến\s+({label})", heading, re.I)
    if transfer and modes(transfer[1] + " từ") and not CHOICE.search(heading):
        return list(transfer.groups()[1:])
    if (not re.fullmatch(label, heading) or not heading.istitle()
            or re.match(r"^(?:ăn|tự do|tham quan|nghỉ|khởi hành|tập trung|kết thúc|đón|tiễn)\b", heading, re.I)):
        return []
    return [heading]


def ordered_activity_places(text, places):
    """Retain recognized entities; order by activity, header-only context last.
    The sequence is not a routed transport itinerary."""
    from entity_resolution import canonical_place_key
    by_name={p["name"]:p for p in places if p.get("name")}
    out=[]; seen=set()
    def append(name):
        p=by_name.get(name)
        if p:
            key=canonical_place_key(name)
            if key not in seen:
                out.append(p);seen.add(key)
    for ev in events(text):
        for m in activity_mentions(ev["text"],places):
            append(m["resolved_name"])
    for p in places:
        append(p.get("name"))
    return out

def scoped_tour_weather(weather, days, start_date):
    """Only source-aligned dates for each place; no slot fallback or padded day."""
    from weather_tour_analysis import has_forecast_values
    allowed={}
    if start_date:
        try:
            first=date.fromisoformat(str(start_date))
            for d in days:
                actual=(first+timedelta(days=int(d["day"])-1)).isoformat()
                for p in d.get("places",[]):
                    name=p.get("name") if isinstance(p,dict) else p
                    if isinstance(name,str): allowed.setdefault(name,set()).add(actual)
        except (ValueError,TypeError,KeyError):
            return {}
    return {name:matches for name,forecast in (weather or {}).items()
            if isinstance(forecast,list) and (matches:=[w for w in forecast if isinstance(w,dict)
              and w.get("date") in allowed.get(name,set())
              and has_forecast_values(w)])}

def declared_tour_days(raw):
    """Only read a duration from the preamble of a supplied day-by-day tour."""
    normalized = normalize_tour_layout(raw)
    first = DAY_MARKER.search(normalized)
    if not first:
        return None
    preamble = normalized[:first.start()]
    counts = {int(match["days"]) for match in DURATION.finditer(preamble)
              if int(match["days"]) > 0}
    return next(iter(counts)) if len(counts) == 1 else None


def review_schedule(raw, days, start_date=None, route_provider=None):
    has_explicit_transport = bool(DAY_MARKER.search(raw or "")) and any(
        ev["modes"] or _UNSPECIFIED_TRANSFER.search(ev["text"])
        for day in days for ev in events(day["text"])
    )
    if not supplied_tour(raw) and not has_explicit_transport:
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
        for ev in rows:
            ev["source_mentions"]=activity_mentions(ev["text"],d.get("places",[]))
            ev["unresolved_mentions"]=[m["label"] for m in ev["source_mentions"] if not m["resolved_name"]]
            ev["source_dates"]=PRINTED_DATE.findall(ev["text"])
        day_date=None
        if start_date:
            try: day_date=(date.fromisoformat(str(start_date))+timedelta(days=n-1)).isoformat()
            except (ValueError,TypeError): pass
        previous_start = None
        for i,a in enumerate(rows):
            a0,a1=a["start_min"],a["end_min"]
            if a.get("time_ambiguous"):
                issue(n, "TIME_RANGE_REVIEW",
                      "Cần xác nhận giờ bắt đầu và kết thúc, ghi rõ AM hoặc PM cho từng mốc.", "HIGH")
                previous_start = None
            if a0 is not None and not (a["choice"] or a["extra"]):
                if a1 is not None and a1 <= a0:
                    # A stated cross-midnight window needs dates before clock
                    # times on either side can be compared for order.
                    previous_start = None
                else:
                    if previous_start and a0 < previous_start["start_min"]:
                        issue(n, "TIME_SEQUENCE_REVIEW",
                              f"Mốc {a['start']} được liệt kê sau {previous_start['start']} dù giờ bắt đầu sớm hơn. Cần đối chiếu thứ tự và ngày thực hiện với điều hành.", "HIGH")
                    previous_start = a
            if a0 is not None and a1 is not None:
                if a1<=a0:
                    issue(n,"TIME_RANGE_REVIEW",f"Khung {a['start']}–{a['end']} cần xác nhận ngày/giờ kết thúc.","HIGH")
                else:
                    for b in rows[i+1:]:
                        b0,b1=b["start_min"],b["end_min"]
                        if b0 is None or b1 is None or b1<=b0: continue
                        overlap=min(a1,b1)-max(a0,b0)
                        if overlap>0:
                            optional = any(item["choice"] or item["extra"] for item in (a, b))
                            issue(n,"TIME_OVERLAP",f"{a['start']}–{a['end']} và {b['start']}–{b['end']} trùng {overlap} phút. Xác nhận nếu đây là các lựa chọn thay thế.",
                                  "MEDIUM" if optional else "HIGH")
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
        if re.search(r"\b(?:qua|vượt|đi qua)\s+đèo\b",d["text"],re.I):
            issue(n,"PASS_CONFIRM","Kiểm tra tình trạng lưu thông, thời tiết và thời gian dự phòng trên chặng qua đèo.")
        if re.search(r"\b(?:nhận phòng|check[\s-]?in khách sạn)\b",d["text"],re.I) and n>1 and not CHECKOUT.search(d["text"]):
            issue(n,"CHECKOUT_CONFIRM","Ngày có nhận phòng mới nhưng chưa thấy giờ trả phòng trước đó trong ngày; xác nhận việc bàn giao hành lý.")
        if len(rows)>0 and n==days[-1]["day"] and END_TRANSFER.search(d["text"]) and not FLIGHT_ID.search(d["text"]):
            issue(n,"RETURN_CONFIRM","Xác nhận điểm tiễn đoàn và giờ chuyến bay nếu tiễn sân bay; chưa được suy ra giờ bay từ giờ xe khởi hành.")
        if not rows:
            issue(n,"SCHEDULE_DETAIL","Chưa tách được khung giờ; cần đối chiếu chương trình gốc.")
        legs=transfer_segments(rows,d.get("places",[]),route_provider,route_budget,route_cache)
        continuity = transfer_continuity(legs)
        time_review = transfer_time_review(legs, schedule=rows)
        for timing in time_review:
            gap = timing["window_gap_minutes"]
            if timing["status"] == "OVERLAPPING_WINDOWS":
                issue(n, "TRANSFER_TIME_OVERLAP",
                      f"Khung giờ chặng trước kết thúc {timing['previous_end']} nhưng chặng sau bắt đầu {timing['next_start']}, chồng {abs(gap)} phút theo chương trình. Cần xác nhận ngày giờ và lịch nối tiếp.", "HIGH")
            elif timing["status"] == "NO_WINDOW_GAP":
                issue(n, "TRANSFER_NO_WINDOW_GAP",
                      f"Hai khung giờ di chuyển tiếp giáp tại {timing['next_start']}; chưa thấy khoảng thời gian riêng cho trung chuyển hoặc thủ tục. Cần đối chiếu.", "MEDIUM")
            elif timing["status"] == "WINDOW_OCCUPIED":
                issue(n, "TRANSFER_GAP_OCCUPIED",
                      f"Các mục theo giờ chiếm toàn bộ {gap} phút giữa hai khung di chuyển {timing['previous_end']}–{timing['next_start']}. Cần đối chiếu trung chuyển và hạn làm thủ tục với điều hành.", "HIGH")
            elif "remaining_window_upper_bound_minutes" in timing:
                occupied = timing["scheduled_activity_minutes"]
                remaining = timing["remaining_window_upper_bound_minutes"]
                longest = timing["longest_unoccupied_window_minutes"]
                uninterrupted = f", trong đó khoảng liên tục dài nhất là {longest} phút" if longest < remaining else ""
                stated = (f"Các mục có thời lượng chiếm {occupied}/{gap} phút"
                          if occupied else f"Có mốc hẹn phải giữ trong khoảng {gap} phút")
                issue(n, "TRANSFER_TIME_REVIEW",
                      f"{stated} giữa hai chặng ({timing['previous_end']}–{timing['next_start']}). Còn tối đa {remaining} phút{uninterrupted} trước khi tính các mục chưa rõ giờ, trung chuyển và thủ tục; chưa kết luận kịp chuyến.")
            elif timing["status"] == "WINDOW_GAP_ONLY":
                issue(n, "TRANSFER_TIME_REVIEW",
                      f"Khoảng giữa hai khung giờ {timing['previous_end']}–{timing['next_start']} là {gap} phút theo chương trình. Cần trừ các hoạt động xen giữa, xác nhận thời gian di chuyển và hạn làm thủ tục; chưa kết luận kịp chuyến.")
        for connection in continuity:
            if connection["status"] == "CONNECTION_REVIEW":
                issue(n, "TRANSFER_CONNECTION_REVIEW",
                      f"Cần đối chiếu chặng nối từ {connection['previous_destination']} đến {connection['next_origin']}: xác nhận điểm trung chuyển, phương tiện và thời gian; chưa khẳng định chương trình thiếu chặng.")
            elif connection["status"] == "ENDPOINTS_REVIEW":
                issue(n, "TRANSFER_ENDPOINTS_REVIEW",
                      "Chưa đủ điểm đầu/cuối để đối chiếu tính liên tục giữa các chặng di chuyển.")
        for message in _road_window_warnings(rows, legs):
            issue(n, "ROAD_WINDOW_REVIEW", message, "HIGH")
        delay_chain=connected_delay_review(legs) if len(legs)<=256 else {
            "chains":[],"hypothetical":True,"feasibility_verified":False,
            "schedule_changed":False,"execution_authorized":False,"provider_calls":0}
        for chain in delay_chain["chains"]:
            impact=next((case for case in chain["cases"] if case["downstream_start_delay"]),None)
            if impact:
                delay=impact["hypothetical_first_leg_delay_minutes"]
                issue(n,"CONNECTED_DELAY_REVIEW",
                      f"Giả lập chặng đầu của một nhóm chặng xe liên tiếp trễ {delay} phút: có thể ảnh hưởng giờ bắt đầu chặng sau, kể cả khi giả định khoảng trống giữa các chặng dùng được. Cần đối chiếu với điều hành; không phải dự báo thực tế.","MEDIUM")
        printed = calendar_headers(d["text"])
        date_match=PRINTED_DATE.search(printed[0][0]) if printed and printed[0].start() == 0 else None
        parsed.append({"day":n,"date":day_date,"source_date":date_match[0] if date_match else None,"source_text":d["text"],"source_heading":source_day_title(d["text"]),"events":rows,"modes":mm,"transfer_segments":legs,"transfer_continuity":continuity,"transfer_time_review":time_review,
                       "time_budget":source_schedule_budget(rows),
                       "connected_delay_review":delay_chain,
                       "transfer_delay_scenarios": transfer_delay_scenarios(legs) if len(legs)<=256 else {"state":"SCOPE_LIMIT","hypothetical":True,"execution_authorized":False},
                       "route_status":"SEGMENTS_REQUIRED","places":[p["name"] for p in d.get("places",[])],
                       "route_topics":["Địa lý, hành chính, lịch sử, văn hóa và kinh tế theo tuyến đã xác nhận"],
                       "site_topics":[p["name"] for p in d.get("places",[])],
                       "service_status":"NEEDS_CONFIRMATION"})
    source_day_numbers = [int(m[1]) for m in DAY_MARKER.finditer(normalize_tour_layout(raw))]
    processed_day_numbers = [d["day"] for d in days]
    declared_days = declared_tour_days(raw)
    if declared_days is not None and sorted(processed_day_numbers) != list(range(1, declared_days + 1)):
        issue(None,"DECLARED_DURATION_REVIEW",
              f"Chương trình ghi {declared_days} ngày nhưng mới tách được {len(processed_day_numbers)} mục ngày; cần đối chiếu số thứ tự và nội dung gốc, không tự bổ sung ngày thiếu.","HIGH")
    if len(source_day_numbers) != len(set(source_day_numbers)):
        issue(None,"DUPLICATE_DAY_REVIEW","Số thứ tự ngày bị lặp trong chương trình; cần xác nhận trước khi sử dụng lịch.","HIGH")
    if sorted(source_day_numbers) != sorted(processed_day_numbers):
        issue(None,"DAY_COVERAGE_REVIEW","Chưa xử lý đủ các ngày trong chương trình gốc; không coi hồ sơ này là đầy đủ.","HIGH")
    if source_day_numbers and sorted(set(source_day_numbers)) != list(range(1,max(source_day_numbers)+1)):
        issue(None,"DAY_SEQUENCE_REVIEW","Thiếu ngày hoặc số thứ tự ngày không liên tục; đối chiếu chương trình gốc.","HIGH")
    if any(before > after for before, after in zip(source_day_numbers, source_day_numbers[1:])):
        issue(None, "DAY_ORDER_REVIEW", "Số thứ tự ngày không tăng theo chương trình gốc. Cần xác nhận lại trình tự di chuyển giữa các ngày.", "HIGH")
    if processed_day_numbers == source_day_numbers == list(range(1, len(parsed) + 1)):
        # Tie the question to the first and last stated legs only. The programme
        # can omit private repositioning or use separate stops in one facility.
        timing_uncertain = {i["day"] for i in issues if i["code"] in {"TIME_RANGE_REVIEW", "TIME_SEQUENCE_REVIEW"}}
        for earlier, later in zip(parsed, parsed[1:]):
            if earlier["day"] in timing_uncertain or later["day"] in timing_uncertain:
                continue
            outgoing = earlier["transfer_segments"][-1:]
            incoming = later["transfer_segments"][:1]
            connections = transfer_continuity(outgoing + incoming)
            if connections and connections[0]["status"] == "CONNECTION_REVIEW":
                connection = connections[0]
                issue(later["day"], "INTERDAY_CONNECTION_REVIEW",
                      f"Chặng cuối ghi cho ngày {earlier['day']} đến {connection['previous_destination']}; chặng đầu ngày {later['day']} đi từ {connection['next_origin']}. Cần xác nhận với điều hành cách nối hai đầu chặng và nơi tập kết.")
    if not start_date:
        if calendar_headers(raw):
            issue(None,"DEPARTURE_REQUIRED","Chương trình có ngày/tháng nhưng chưa xác nhận năm hoặc ngày khởi hành. Chưa thể gán dự báo theo ngày tour.")
        else:
            issue(None,"DEPARTURE_REQUIRED","Chưa xác định ngày khởi hành; không gán dự báo theo ngày tour.")
    for day in parsed:
        day["operational_profile"] = operational_day_profile(day, [i for i in issues if i["day"] == day["day"]])
    return {"kind":"SUPPLIED_TOUR","start_date":start_date,"declared_days":declared_days,
            "source_day_order":source_day_numbers,"days":parsed,"issues":issues,
            "source_preserved":True,"status":"REVIEW_REQUIRED",
            "note":"Khung giờ là dữ kiện từ lữ hành, không phải giờ hoạt động đã kiểm chứng. Tuyến đường, phương tiện, dịch vụ và dự báo còn thiếu phải được xác nhận.",
            "tasks":["Xác nhận ngày đi, giờ đón/tiễn và danh sách đoàn","Xác nhận khách sạn, nhà hàng, vé và dịch vụ đã đặt",
                     "Đối chiếu giờ hoạt động, thời gian từng chặng và phương án thay thế",
                     "Chuẩn bị thuyết minh trên tuyến và tại từng điểm đã nhận diện"]}


def guest_pace_review(requirements, route, operations=None):
    """Review existing road estimates; never treat missing travel as zero."""
    if not any(r.get("code") in {"GENTLE_PACE","WHEELCHAIR_ACCESS"} for r in requirements):
        return []
    def duration(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
    supplied = (operations or {}).get("kind") == "SUPPLIED_TOUR"
    rows = (operations or {}).get("days", []) if supplied else route
    review = []
    for day in rows:
        if supplied:
            legs = day.get("transfer_segments") or []
            road = [leg for leg in legs if leg.get("modes") == ["ROAD"] and not leg.get("choice")]
            # A measured road leg is only a partial indication of total travel.
            known = [leg["duration_minutes"] for leg in road if leg.get("status") == "ROAD_ESTIMATE_AVAILABLE" and duration(leg.get("duration_minutes"))]
            minutes = sum(known) if known else None
            coverage = "PARTIAL_ROAD_ESTIMATE" if known else "UNKNOWN"
        else:
            value = day.get("estimated_drive_minutes")
            minutes = value if duration(value) and day.get("routing_confidence") in {"LIVE","ESTIMATE"} and not day.get("interday_transfer_unknown") else None
            coverage = "ROUTE_ESTIMATE" if minutes is not None else "UNKNOWN"
        long_day = minutes is not None and minutes > 240
        review.append({"day":day["day"],"road_minutes_estimate":minutes,"coverage":coverage,
                       "long_road_day":long_day,"rest_schedule":"NEEDS_CONFIRMATION",
                       "status":"REVIEW_REQUIRED",
                       "task":("Rà lại nhịp di chuyển trên 4 giờ, bố trí điểm nghỉ và xác nhận thời lượng tham quan." if long_day
                               else "Xác nhận thời lượng các chặng, thời gian nghỉ và quãng đi bộ; chưa kết luận lịch khả thi.")})
    return review


def guest_accessibility_review(requirements, route, operations=None):
    """Build point-specific verification tasks, not accessibility assertions."""
    if not any(r.get("code") in {"WHEELCHAIR_ACCESS","GENTLE_PACE"} for r in requirements):
        return []
    supplied = (operations or {}).get("kind") == "SUPPLIED_TOUR"
    rows = (operations or {}).get("days", []) if supplied else route
    review = []
    for day in rows:
        labels = {}
        if supplied:
            for event in day.get("events", []):
                for mention in event.get("source_mentions", []):
                    name = mention.get("resolved_name") or mention.get("label")
                    if isinstance(name, str) and name.strip():
                        labels.setdefault(name, "IDENTITY_UNCONFIRMED" if not mention.get("resolved_name") else "ACCESS_UNCONFIRMED")
        # A route anchor can be a city rather than a facility; never infer
        # that its amenities apply to every attraction in that city.
        for name in day.get("places", []):
            if isinstance(name, str) and name.strip():
                labels.setdefault(name, "ACCESS_UNCONFIRMED")
        review.append({"day":day["day"],"status":"REVIEW_REQUIRED",
                       "points":[{"label":name,"status":status} for name,status in labels.items()],
                       "checks":["Lối vào và lối đi thực tế","Bậc cấp, độ dốc và quãng đi bộ",
                                 "Chỗ nghỉ, nhà vệ sinh phù hợp","Điểm đón/trả và phương tiện hỗ trợ"],
                       "task":"Xác nhận cơ sở hoặc điểm tham quan cụ thể và điều kiện tiếp cận với đơn vị phục vụ; chưa có kết luận phù hợp."})
    return review


def guest_guidance_text(result):
    """Expose only stated guest needs and conditional preparation tasks."""
    requirements = (result.get("pre_tour_brief") or {}).get("guest_requirements") or []
    tasks = list(dict.fromkeys(r["task"] for r in requirements
                 if isinstance(r, dict) and isinstance(r.get("task"), str)
                 and r.get("status") == "NEEDS_CONFIRMATION"))
    # Explain the existing selector in the actual guide response. Do not
    # convert a proposal preference into a confirmed operational decision.
    tour = result.get("tour_intelligence") or {}
    comparison = tour.get("comparison")
    lines = []
    if isinstance(comparison, dict):
        if comparison.get("official_alert_hold") is True:
            lines.append("Chưa chọn phương án hành trình do có cảnh báo chính thức. Cần đối chiếu hướng dẫn hiện hành với điều hành và đơn vị vận hành.")
        else:
            risk_days = comparison.get("weather_risk_days")
            if isinstance(risk_days, list):
                numbers = sorted({n for n in risk_days if type(n) is int and n > 0})
                if numbers:
                    lines.append("Ngày " + ", ".join(map(str,numbers)) + ": ưu tiên phương án linh hoạt theo dự báo; xác nhận điểm thay thế, thời gian di chuyển và chi phí trước khi chốt.")
        if comparison.get("weather_incomplete") is True:
            lines.append("Chưa đủ dự báo đúng phạm vi hành trình; cần cập nhật trước khi quyết định.")
    if not tasks:
        return "\n".join(lines)
    lines.append("Chuẩn bị theo nhu cầu đoàn khách:")
    if tour.get("selected") == "ADAPTIVE_PACE" and not (isinstance(comparison,dict) and comparison.get("official_alert_hold") is True):
        lines.append("Ưu tiên phương án có thời gian nghỉ và giảm di chuyển không cần thiết; chưa chốt giờ nghỉ hoặc khả năng tiếp cận.")
    lines.extend("• " + task for task in tasks)
    for row in (result.get("pre_tour_brief") or {}).get("guest_pace_review") or []:
        minutes = row.get("road_minutes_estimate")
        if minutes is None:
            label = "chưa đủ dữ liệu thời lượng đường bộ"
        elif row.get("coverage") == "PARTIAL_ROAD_ESTIMATE":
            label = f"{minutes:g} phút ước tính từ các chặng đường bộ đã có dữ liệu (chưa phải tổng thời gian di chuyển)"
        else:
            label = f"{minutes:g} phút đường bộ ước tính, chưa gồm các hoạt động và thời gian nghỉ"
        lines.append(f"• Ngày {row['day']}: {label}. {row['task']}")
    for row in (result.get("pre_tour_brief") or {}).get("guest_accessibility_review") or []:
        labels = ", ".join(point["label"] for point in row["points"]) or "chưa xác định điểm cụ thể"
        lines.append(f"• Ngày {row['day']}, cần kiểm tra khả năng tiếp cận: {labels}. {row['task']}")
    return "\n".join(lines)


def proposal_schedule_text(result):
    """Render the selected planning budget through the existing chat entry point."""
    tour = result.get("tour_intelligence") or {}
    selected = next((row for row in tour.get("candidates", []) if row.get("style") == tour.get("selected")), None)
    if not selected:
        return ""
    lines = ["Lịch đề xuất theo thứ tự thực hiện, thời lượng dùng để lập kế hoạch."]
    try:
        start = date.fromisoformat(result.get("start_date"))
    except (ValueError, TypeError):
        start = None
    impacts = {row["day"]: row for row in result.get("weather_impact") or [] if row.get("day")}
    for day in selected.get("daily_plan", []):
        items = []
        for item in day.get("activities", []):
            minutes = item.get("duration_minutes")
            basis = item.get("duration_basis")
            label = (f"{minutes} phút theo khung giờ gốc" if minutes is not None and basis == "PROGRAMME_WINDOW" else
                     f"{minutes} phút" if minutes is not None else
                     "tính trong tổng đường bộ" if basis == "IN_AGGREGATE_ESTIMATE" else "chờ xác nhận thời lượng")
            if item.get("choice") or item.get("extra"):
                label += ", lựa chọn cần chốt"
            items.append(f"{item['label']} ({label})")
        budget = day.get("time_budget") or {}
        details = []
        if budget.get("estimated_transfer_minutes") is not None:
            details.append(f"di chuyển đường bộ ước tính {budget['estimated_transfer_minutes']} phút")
        if budget.get("estimated_buffer_minutes"):
            details.append(f"dự phòng {budget['estimated_buffer_minutes']} phút")
        total = budget.get("total_estimated_minutes")
        if total is not None:
            details.append(f"tổng dự kiến {total} phút")
        elif budget.get("planned_activity_minutes") is not None:
            details.append(f"{budget['planned_activity_minutes']} phút hoạt động dự kiến, tổng ngày chờ xác nhận")
        elif budget.get("fixed_window_minutes") is not None:
            details.append(f"{budget['fixed_window_minutes']} phút theo các khung giờ cố định trong lịch gốc")
        suffix = f". {' · '.join(details).capitalize()}" if details else ""
        number = day["day"]
        visit = start + timedelta(days=number - 1) if start and isinstance(number, int) and 1 <= number <= 14 and (date.max - start).days >= number - 1 else None
        when = f" ({visit:%d/%m/%Y})" if visit else ""
        lines.append(f"• Ngày {number}{when} — " + (" → ".join(items) if items else "chưa có điểm để phân bổ hoạt động") + suffix + ".")
        # Do not present a forecast slot, an unrelated date or missing data as clearance.
        impact = impacts.get(number) or {}
        if visit and impact:
            if impact.get("official_alerts"):
                lines.append("  Cảnh báo chính thức — " + str(impact.get("action") or "Đối chiếu bản tin tại điểm."))
            elif visit.isoformat() in (impact.get("forecast_dates") or []) and impact.get("action"):
                lines.append("  Thời tiết — " + impact["action"])
            else:
                lines.append("  Chưa có dự báo đúng ngày. Cần kiểm tra lại trước khi đi.")
        if alternative := day.get("conditional_alternative"):
            lines.append(f"  Dự phòng — {alternative['label']}. {alternative['condition']}")
    return "\n".join(lines)


def tour_date_label(value):
    try:
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return str(value)


def guide_decision_answer(result):
    """Practical tour response from existing specialist results, without a new
    provider, invented distance, or claim that the supplied tour is feasible."""
    ops=result.get("operations") or {}
    days=ops.get("days") or []
    if not days:
        return "Chưa đọc được đầy đủ các ngày trong chương trình. Bạn hãy gửi lại bản rõ hơn."
    issues=ops.get("issues") or []
    from tour_briefing import day_operational_guidance
    from tour_connections import connection_message, day_connections, road_notes
    incomplete = any(issue.get("code") in {"DECLARED_DURATION_REVIEW","DUPLICATE_DAY_REVIEW","DAY_COVERAGE_REVIEW","DAY_SEQUENCE_REVIEW"} for issue in issues)
    lines=[(f"Đã đọc được {len(days)} mục ngày; chưa xác nhận chương trình đầy đủ." if incomplete
            else f"Chương trình gồm {len(days)} ngày.") + " Dưới đây là những việc cần lưu ý để chuẩn bị tour."]
    if not ops.get("start_date"):
        lines.append("Cần xác nhận ngày khởi hành đầy đủ (bao gồm năm) trước khi sử dụng dự báo thời tiết.")
    no_forecast=[]
    contingency_days=[]
    for day in days:
        n=day["day"]
        heading=day.get("source_heading") or ""
        lead=f"Ngày {n}"+(f" ({tour_date_label(day['date'])})" if day.get("date") else "")
        if heading:
            lead+=" – "+heading
        lines.append(lead)
        # Keep every stated activity and explicit choice in its own order.
        # Do not infer a route from the order of recognized place cards.
        for ev in day.get("events",[]):
            when=ev.get("start") or ev.get("part") or ""
            if ev.get("end"): when+="–"+ev["end"]
            activity=" ".join(ev["text"].split())
            lines.append("• "+((when+": ") if when else "")+activity)
            checks=[]
            if re.search(r"\bsân bay\b",activity,re.I):
                checks.append("xác nhận giờ bay, điểm đón/tiễn và hành lý")
            if ev.get("choice"):
                checks.append("chốt một phương án với đoàn, không cộng cả hai vào tuyến")
            if "SEA" in ev.get("modes",[]):
                checks.append("xác nhận vé, giờ tàu và điều kiện xuất bến")
            if re.search(r"\b(?:biển|rừng dừa|đầm|phá|cano|ca nô|thác)\b",activity,re.I):
                checks.append("xác nhận điều kiện hoạt động ngoài trời/đường thủy và phương án thay thế")
            if re.search(r"\b(?:phun lửa|biểu diễn|lễ hội)\b",activity,re.I):
                checks.append("kiểm tra lịch hoạt động thực tế")
            if checks: lines.append("  Cần chuẩn bị: "+"; ".join(dict.fromkeys(checks))+".")
        budget = day.get("time_budget") or {}
        fixed_minutes = budget.get("fixed_window_minutes")
        if fixed_minutes:
            lines.append(f"• Các mục có khung giờ cố định chiếm {fixed_minutes} phút trong chương trình. Tổng thời gian thực hiện cần xác nhận.")
        elif budget.get("unbounded_required_items"):
            lines.append("• Chưa đủ mốc bắt đầu và kết thúc để tính thời lượng các hoạt động bắt buộc.")
        unresolved=list(dict.fromkeys(label for ev in day.get("events",[]) for label in ev.get("unresolved_mentions",[])))
        if unresolved:
            lines.append("• Điểm ghi trong tour chưa có định danh đầy đủ: "+", ".join(unresolved)+". Cần xác minh trước khi định tuyến và thuyết minh.")
        warnings=[i["message"] for i in issues if i.get("day")==n and i.get("message")]
        for warning in dict.fromkeys(warnings): lines.append("• "+warning)
        guidance = day_operational_guidance(result, day)
        for message in guidance["official"]:
            lines.append("• "+message)
        if not guidance["official"]:
            for message in road_notes(result, day):
                lines.append("• " + message)
            for row in day_connections(result, day):
                lines.append("• " + connection_message(day, row))
        for action in guidance["actions"]:
            lines.append("• Thời tiết theo ngày: "+action)
        if not guidance["complete"]:
            no_forecast.append(str(n))
        if guidance["forecast_contingency"] and not (guidance["official"] or guidance["risky"]):
            contingency_days.append((n, guidance["backups"]))
        else:
            for alternative in guidance["backups"]:
                lines.append("• Dự phòng: "+alternative)
        profile=day.get("operational_profile") or {}
        if not warnings and not profile.get("alternatives") and not unresolved:
            lines.append("• Xác nhận thời lượng, vé/đặt chỗ và giờ hoạt động tại các điểm trên.")
    if no_forecast:
        lines.append("Thời tiết: chưa đủ dự báo đúng ngày tham quan và từng điểm đến (ngày "+", ".join(no_forecast)+"). Không dùng dự báo ngày khác thay thế.")
    if contingency_days:
        affected = ", ".join(str(day) for day, _ in contingency_days)
        lines.append(f"Dự phòng khi chưa đủ dự báo (ngày {affected})")
        for alternative in dict.fromkeys(text for _, backups in contingency_days for text in backups):
            lines.append("• "+alternative)
    for issue in issues:
        if issue.get("day") is None and issue.get("code")!="DEPARTURE_REQUIRED":
            lines.append("• "+issue["message"])
    guest_guidance = guest_guidance_text(result)
    if guest_guidance:
        lines.append(guest_guidance)
    lines.append("Chương trình gốc được giữ nguyên. Xem chi tiết lịch theo ngày, dịch vụ và tư liệu thuyết minh bên dưới.")
    return "\n".join(lines)


def field_brief(result):
    """Prioritize action without replacing the complete source-backed review."""
    from tour_briefing import day_operational_guidance
    from tour_connections import connection_message, day_connections
    ops = result.get("operations") or {}
    days = ops.get("days") or []
    if ops.get("kind") != "SUPPLIED_TOUR" or len(days) < 2 or len(result.get("answer") or "") < 900:
        return
    issues = ops.get("issues") or []
    if any(i.get("code") in {"DECLARED_DURATION_REVIEW", "DUPLICATE_DAY_REVIEW", "DAY_COVERAGE_REVIEW", "DAY_SEQUENCE_REVIEW"} for i in issues):
        return
    urgent, actions = [], []
    missing_forecast = False
    for day in days:
        n = day["day"]
        guidance = day_operational_guidance(result, day)
        missing_forecast |= not guidance["complete"]
        urgent.extend(f"Ngày {n} · {m}" for m in guidance["official"])
        if guidance["risky"] and not guidance["official"]:
            urgent.append(f"Ngày {n} · Cần xem rủi ro thời tiết và phương án thay thế trước khi chốt lịch.")
        if not guidance["official"]:
            closest = min(day_connections(result, day), key=lambda c: c["gap_minutes"], default=None)
            if closest and closest["gap_minutes"] == 0:
                actions.append(f"Ngày {n} · " + connection_message(day, closest))
        for event in day.get("events", []):
            text = event["text"]
            night = _NIGHT_ORIGIN.search(text)
            if night:
                actions.append(f"Ngày {n} · Xe rời {night['origin']} lúc {night['time']} tối hôm trước. Nhắc khách giờ có mặt và xác nhận điểm đón.")
            if event["choice"] and "xe máy" in text.lower() and "ô tô" in text.lower():
                actions.append(f"Ngày {n} · Chốt xe máy hay ô tô trước khi phân xe và sắp hành lý.")
    for issue in issues:
        n = issue.get("day")
        message = (f"Ngày {n} · " if n else "") + issue["message"]
        if issue.get("severity") == "HIGH":
            urgent.append(message)
        elif issue["code"] in {"INLAND_WATER_CONFIRM", "MARINE_CONFIRM", "PASS_CONFIRM", "AIR_CONFIRM", "TRANSFER_TIME_REVIEW"}:
            actions.append(message)
    if ops.get("start_date") and missing_forecast:
        actions.append("Chưa đủ dự báo đúng ngày cho toàn tuyến. Kiểm tra trước khi khởi hành.")
    if not actions and not urgent:
        return
    lines = [f"Mình đã đọc lịch {len(days)} ngày. Mình đề xuất kiểm tra những việc sau trước khi chốt đoàn."]
    lines.extend("• " + m for m in dict.fromkeys(urgent))
    lines.extend("• " + m for m in list(dict.fromkeys(actions))[:3])
    if not ops.get("start_date"):
        lines.append("Đoàn bắt đầu ngày 1 vào ngày, tháng, năm nào để mình đối chiếu dự báo?")
    return "\n".join(lines)
