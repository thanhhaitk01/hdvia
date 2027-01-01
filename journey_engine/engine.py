
import math, re, json, unicodedata, urllib.parse, urllib.request, os
from api_adapters import OPEN_API_ADAPTER
from collections import OrderedDict
from contextvars import ContextVar
from threading import RLock
from concurrent.futures import ThreadPoolExecutor, as_completed
from provider_budget import submit_with_budget, bounded_timeout
from public_apis import _throttle_public_host, production_provider_hold
from datetime import date, datetime, timedelta, timezone
from coverage_registry import resolve_known_place, RECOGNIZED_PLACES, _norm as registry_key
from entity_resolution import deduplicate_places, canonical_entity_name, canonical_place_key
from entity_geography_guard import has_unqualified_person, non_geographic
from geo_temporal_intelligence import geometry_matches_endpoints
from knowledge_recognition import recognize, normalize, _reference_revision
from tour_briefing import incomplete_forecast_plan
from weather_tour_analysis import (
    FORECAST_DAYS, LOCAL, PLANNING_METRICS, align_forecast_slots, complete_planning_metrics,
    daily_rows, has_forecast_values, planning_metric,
)
from journey_risk_evidence import forecast_risk_evidence, transfer_endpoint_review
from journey_operations import (
    DAY_MARKER, DURATION, ROUTE_SEPARATOR, route_prefix, route_end, events, explicit_source_stop_labels, modes,
    normalize_tour_layout, ordered_activity_places, visit_text, resolve_departure, _coord, valid_leg_geometry,
    review_schedule, scoped_tour_weather, source_schedule_budget, supplied_tour, guest_pace_review, guest_accessibility_review,
)

MAX_JOURNEY_DAYS = 14
# Tracks provider attempts, even unsuccessful ones, through nested parsing.
_local_resolution_attempt = ContextVar("journey_local_resolution_attempt", default=None)

PLACE_CACHE = {
    "huế": ("Huế",16.4637,107.5909), "hue": ("Huế",16.4637,107.5909),
    "đà nẵng": ("Đà Nẵng",16.0544,108.2022), "da nang": ("Đà Nẵng",16.0544,108.2022),
    "hội an": ("Hội An",15.8801,108.3380), "hoi an": ("Hội An",15.8801,108.3380),
    "bà nà": ("Bà Nà Hills",15.9977,107.9898), "ba na": ("Bà Nà Hills",15.9977,107.9898),
    "mỹ sơn": ("Mỹ Sơn",15.7647,108.1194), "my son": ("Mỹ Sơn",15.7647,108.1194),
    "quảng ngãi": ("Quảng Ngãi",15.1214,108.8044), "quang ngai": ("Quảng Ngãi",15.1214,108.8044),
    "hà nội": ("Hà Nội",21.0285,105.8542), "ha noi": ("Hà Nội",21.0285,105.8542),
    "hạ long": ("Hạ Long",20.9101,107.1839), "ha long": ("Hạ Long",20.9101,107.1839),
    "ninh bình": ("Ninh Bình",20.2506,105.9745), "ninh binh": ("Ninh Bình",20.2506,105.9745),
    "sa pa": ("Sa Pa",22.3364,103.8438), "sapa": ("Sa Pa",22.3364,103.8438),
    "phong nha": ("Phong Nha - Kẻ Bàng",17.5916,106.2823),
    "quảng bình": ("Quảng Bình",17.4676,106.6220), "quang binh": ("Quảng Bình",17.4676,106.6220),
    "nha trang": ("Nha Trang",12.2388,109.1967),
    "đà lạt": ("Đà Lạt",11.9404,108.4583), "da lat": ("Đà Lạt",11.9404,108.4583),
    "tp hồ chí minh": ("TP. Hồ Chí Minh",10.8231,106.6297), "ho chi minh": ("TP. Hồ Chí Minh",10.8231,106.6297),
    "thành phố hồ chí minh": ("TP. Hồ Chí Minh",10.8231,106.6297),
    "cần thơ": ("Cần Thơ",10.0452,105.7469), "can tho": ("Cần Thơ",10.0452,105.7469),
    "thái nguyên": ("Thái Nguyên",21.5944,105.8482), "thai nguyen": ("Thái Nguyên",21.5944,105.8482),
    "phú quốc": ("Phú Quốc",10.2899,103.9840), "phu quoc": ("Phú Quốc",10.2899,103.9840),
}
CACHED_PLACES_BY_NAME = {name.casefold(): (name, lat, lon) for name, lat, lon in PLACE_CACHE.values()}
ISLAND_TRANSFERS = {"phu quoc", "con dao", "ly son", "hon tre", "cu lao cham", "dao be"}
WEATHER_CODES = {
0:"Trời quang",1:"Ít mây",2:"Mây rải rác",3:"Nhiều mây",45:"Sương mù",48:"Sương mù",
51:"Mưa phùn nhẹ",53:"Mưa phùn",55:"Mưa phùn dày",61:"Mưa nhẹ",63:"Mưa vừa",65:"Mưa to",
71:"Tuyết nhẹ",73:"Tuyết",75:"Tuyết dày",80:"Mưa rào nhẹ",81:"Mưa rào",82:"Mưa rào mạnh",
95:"Dông",96:"Dông có mưa đá",99:"Dông mạnh"
}

def haversine_km(a,b):
    R=6371.0
    p1,p2=math.radians(a["lat"]),math.radians(b["lat"])
    dp=math.radians(b["lat"]-a["lat"]); dl=math.radians(b["lon"]-a["lon"])
    x=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return round(R*2*math.asin(math.sqrt(x)),1)

def target_aliases(name):
    n=(name or "").lower()
    return {n, n.replace(" hills","").strip()}


def _supplied_road_status(segments):
    """Summarize explicit road legs without requesting or inferring a day route."""
    legs = [leg for leg in segments if leg["status"] in {"ROAD_ESTIMATE_AVAILABLE", "ROAD_DATA_UNAVAILABLE"}]
    if not legs:
        return {"state": "NOT_REQUESTED", "provider": "osrm",
                "error": "Cần xác nhận các chặng và phương tiện riêng trước khi định tuyến."}
    states = {leg.get("provider_state", "NOT_REQUESTED") for leg in legs}
    missing = sum(leg["status"] == "ROAD_DATA_UNAVAILABLE" for leg in legs)
    if 0 < missing < len(legs):
        state = "MIXED_DEGRADED"
    elif missing:
        state = "ERROR" if "ERROR" in states else "NOT_REQUESTED"
    else:
        state = "MIXED_CACHE" if len(states) > 1 else next(iter(states))
    return {"state": state, "provider": "osrm", "road_legs": len(legs), "missing_legs": missing,
            "error": "Chưa đủ dữ liệu định tuyến cho các chặng đường bộ." if missing else None}


def _scheduled_weather_backup(operations, plan, affected):
    """Use programme times as checkpoints, never as verified driving times."""
    n = plan["day"]
    if any(i["severity"] == "HIGH" and i["day"] in (None, n) for i in operations["issues"]):
        return
    day = next((d for d in operations["days"] if d["day"] == n), None)
    if not day or not day["date"] or plan["forecast_dates"] != [day["date"]]:
        return
    rows = day["events"]

    def visit_place(event):
        mentions = event["source_mentions"]
        if (not event["choice"] and not event["extra"] and not event["modes"]
                and event["start"] and len(mentions) == 1
                and not re.search(r"\b(?:không|hủy|huỷ|bỏ)\b", event["text"], re.I)
                and re.match(r"tham quan\b", event["text"], re.I)):
            return mentions[0]["resolved_name"]

    # Keep missing road data ahead of a usable estimate on a multi-leg day.
    for leg in sorted(day["transfer_segments"], key=lambda row: row["status"] != "ROAD_DATA_UNAVAILABLE"):
        origin, destination = leg["origin"], leg["destination"]
        if (leg["status"] not in {"ROAD_DATA_UNAVAILABLE", "ROAD_ESTIMATE_AVAILABLE"} or leg["modes"] != ["ROAD"]
                or leg["choice"] or leg["time_scope"] != "EVENT_WINDOW" or not leg["start"]
                or not origin or not destination or not {origin, destination}.intersection(affected)
                or re.search(r"\b(?:không|hủy|huỷ|bỏ)\b", leg["source_activity"], re.I)):
            continue
        if leg["status"] == "ROAD_ESTIMATE_AVAILABLE":
            source = " từ bộ nhớ đệm" if leg["provider_state"] == "CACHE" else ""
            detail = f"ước tính {leg['duration_minutes']} phút theo OSRM{source}, chưa tính giao thông thực tế."
        else:
            detail = "chưa có dữ liệu tuyến."
        plan["action"] = (
            f"Chặng {origin} → {destination} {detail} "
            f"Trước {leg['start']}, hỏi lái xe về tình trạng đường và giờ đến dự kiến. "
            "Nếu thời tiết bất lợi, xác nhận lại với điều hành trước khi đi."
        )
        following = leg["event_index"] + 1
        if (following < len(rows) and visit_place(rows[following]) == destination
                and leg["end"] and rows[following]["start"] >= leg["end"]):
            plan["plan_c"] = (
                f"Nếu xe trễ, trao đổi với điều hành để dời hoặc rút ngắn "
                f"lượt tham quan {destination} lúc {rows[following]['start']}."
            )
        return
    for event in rows:
        place = visit_place(event)
        if place in affected:
            plan["action"] = (
                f"Xác nhận điều kiện thực tế tại {place} trước giờ tham quan {event['start']}. "
                "Nếu thời tiết bất lợi, thống nhất với điều hành việc rút ngắn hoặc hoãn phần ngoài trời."
            )
            return



def _administrative_area(text):
    """A typed area alone is not a point of interest or a drivable stop."""
    from province_data import BY_PROVINCE_NAME, resolve_province
    label = " ".join(unicodedata.normalize("NFC", text or "").split()).strip(" .;!?")
    label = re.sub(r"^(?:\d{1,2}[:h]\d{2}\s*[-:]?\s*)?(?:(?:tham quan|ghé thăm|ghé|đến|tại|đi tới)\s+)?", "", label, flags=re.I)
    if not label or len(label)>160:
        return None
    if label.casefold() not in BY_PROVINCE_NAME:
        if label.casefold().startswith("xã hội "):
            return None
        local, sep, parent = label.partition(",")
        if not re.fullmatch(r"(?:xã|phường|đặc khu)\s+[\wÀ-ỹ]+(?:[ -]+[\wÀ-ỹ]+){0,6}", local.strip(), re.I):
            return None
        if sep and not resolve_province(parent.strip()):
            return None
    return {"name":label, "lat":None, "lon":None, "route_ready":False,
            "source":"administrative-label", "resolution_status":"UNRESOLVED",
            "coordinate_scope":"AREA_ONLY"}


class JourneyIntelligenceEngine:
    VERSION="2.4.2.3"

    PLACE_ALIASES = {
        "ba na hill": "Bà Nà Hills", "ba na hills": "Bà Nà Hills",
        "bana": "Bà Nà Hills", "ba na": "Bà Nà Hills",
        "pho co hoi an": "Hội An", "phố cổ hội an": "Hội An",
        "thanh dia my son": "Mỹ Sơn", "thánh địa mỹ sơn": "Mỹ Sơn",
        "san bay da nang": "Đà Nẵng", "sân bay đà nẵng": "Đà Nẵng",
    }

    def __init__(self, weather_provider=None, geocoder=None):
        self.weather_provider=weather_provider or self._open_meteo
        self.geocoder=geocoder or self._open_api_geocoder
        self._local_cache=OrderedDict()
        self._local_cache_lock=RLock()

    def _geocode(self, name):
        tracking=_local_resolution_attempt.get()
        if tracking is not None:
            tracking[0]=True
        return self.geocoder(name)

    def _cached_local(self, operation, text, compute):
        # Only cache provider-independent parsing results. A failed lookup is
        # not a stable negative result; fresh learned coordinates must be read.
        if type(self) is not JourneyIntelligenceEngine or not isinstance(text,str) or len(text)>1024:
            return compute(text)
        revision=_reference_revision()
        key=(operation,text,revision)
        with self._local_cache_lock:
            cached=self._local_cache.get(key)
            if cached is not None:
                self._local_cache.move_to_end(key)
                return json.loads(cached)
        parent=_local_resolution_attempt.get()
        tracking=[False]
        token=_local_resolution_attempt.set(tracking)
        try:
            result=compute(text)
        finally:
            _local_resolution_attempt.reset(token)
            if parent is not None and tracking[0]:
                parent[0]=True
        if not tracking[0] and revision==_reference_revision():
            snapshot=json.dumps(result,ensure_ascii=False,separators=(",",":"))
            if len(snapshot)<=32768:
                with self._local_cache_lock:
                    self._local_cache[key]=snapshot
                    self._local_cache.move_to_end(key)
                    while len(self._local_cache)>128:
                        self._local_cache.popitem(last=False)
        return result

    def parse_days(self, raw):
        return self._cached_local("days",raw,self._parse_days)

    def detect_places(self, text):
        return self._cached_local("places",text,self._detect_places)

    def _parse_days(self, raw):
        """Parse both structured and natural Vietnamese day markers.

        Accepted examples include:
        - Ngày 1: Đà Nẵng -> Hội An
        - Ngày 1 Đà Nẵng, Ngày 2 Hội An, Ngày 3 Huế
        - ngày đầu Đà Nẵng; ngày hôm sau Hội An
        The parser preserves free-form text instead of forcing a rigid template.
        """
        supplied=supplied_tour(raw)
        raw = normalize_tour_layout(raw).strip()
        if len(list(DAY_MARKER.finditer(raw))) >= 2:
            raw = re.sub(r"(?i)\.\s+(?:hãy\s+)?(?:lập|lên) (?:kế hoạch|lịch trình|lịch|hành trình)(?: (?:cho|giúp) (?:đoàn|tôi|mình|anh))?[.!]?\s*$", "", raw)
        if not raw:
            return []
        matches=list(DAY_MARKER.finditer(raw))
        days=[]
        if matches:
            for i,m in enumerate(matches):
                end=matches[i+1].start() if i+1<len(matches) else len(raw)
                text=raw[m.end():end].strip(" \n\t,;|-")
                days.append({"day":int(m[1]),"text":text,"day_assignment":"SUPPLIED"})
        else:
            # Natural ordinal day references are handled conservatively.
            ordinal=re.compile(r"(?i)(?:^|[\n;|,])\s*(ngày đầu(?: tiên)?|ngày thứ (\d+)|ngày hôm sau|ngày tiếp theo)\s*[:\-]?\s*")
            om=list(ordinal.finditer(raw))
            if om:
                next_day=1
                for i,m in enumerate(om):
                    explicit=m.group(2)
                    day=int(explicit) if explicit else next_day
                    end=om[i+1].start() if i+1<len(om) else len(raw)
                    text=raw[m.end():end].strip(" \n\t,;|-")
                    days.append({"day":day,"text":text,"day_assignment":"SUPPLIED"})
                    next_day=day+1
        if not days:
            # A duration-only request such as "Phú Quốc 4 ngày 3 đêm" is a valid
            # tour brief, not a one-day itinerary. Create a clearly marked planning
            # skeleton so downstream intelligence can fill/optimize every day.
            duration=self.infer_trip_length(raw)
            stops=self._ordered_route_stops(raw)
            if duration >= 1:
                requested_places = stops or self.detect_places(raw)
                if requested_places:
                    count=min(duration,MAX_JOURNEY_DAYS)
                    groups=[[] for _ in range(count)]
                    if len(requested_places) == 1:
                        groups=[[requested_places[0]] for _ in range(count)]
                    elif len(requested_places) <= count:
                        for index, stop in enumerate(requested_places):
                            groups[index * (count-1) // (len(requested_places)-1)].append(stop)
                    else:
                        size, extra=divmod(len(requested_places),count)
                        offset=0
                        for index in range(count):
                            end=offset+size+(index<extra)
                            groups[index]=requested_places[offset:end]
                            offset=end
                    for index, group in enumerate(groups, 1):
                        text=" → ".join(p["name"] for p in group) or "Cần phân bổ điểm cho ngày này"
                        days.append({"day":index,"text":text,"day_assignment":"PROPOSAL",
                                     "stops":group if stops else [],"places":group,
                                     "transport_modes":modes(raw)})
            if not days:
                parts=[p.strip() for p in re.split(r"\n+|[;|]+",raw) if p.strip()]
                days=[{"day":i+1,"text":p,"day_assignment":"PROPOSAL"}
                      for i,p in enumerate(parts[:MAX_JOURNEY_DAYS])]
        days=sorted((d for d in days if 0 < d["day"] <= MAX_JOURNEY_DAYS),
                    key=lambda d:d["day"])[:MAX_JOURNEY_DAYS]
        for d in days:
            # Entity-first normalization: aliases such as "Bà Nà", "Ba Na Hills"
            # and "Sun World Bà Nà Hills" resolve to one real point before any
            # weather, route or UI payload is built.
            if "places" not in d:
                candidate_text = visit_text(d["text"]) if supplied else d["text"]
                d["stops"]=self._ordered_route_stops(candidate_text)
                if d["stops"] and (not supplied or "\n" not in d["text"]):
                    d["places"]=d["stops"]
                else:
                    d["places"]=self.detect_places(candidate_text)
                    if supplied:
                        ordered = ordered_activity_places(d["text"], d["places"])
                        labels = explicit_source_stop_labels(d["text"])
                        seen = {canonical_place_key(p["name"]): p for p in ordered}
                        for label in labels:
                            key = canonical_place_key(label)
                            if key not in seen and not has_unqualified_person(label) and not recognize(label)["ambiguities"]:
                                seen[key] = {
                                    "name": label, "lat": None, "lon": None, "route_ready": False,
                                    "source": "source-program", "resolution_status": "UNRESOLVED",
                                }
                        # Retain source-only heading stops even without map coordinates.
                        heading_keys = []
                        for stop in d["stops"]:
                            if stop.get("resolution_status") == "AMBIGUOUS":
                                continue
                            key = canonical_place_key(stop["name"])
                            plain = canonical_place_key(re.sub(r"^TP[.]?\s+", "", stop["name"], flags=re.I))
                            if plain in seen:
                                key = plain
                            seen.setdefault(key, stop)
                            heading_keys.append(key)
                        d["places"] = [seen[key] for key in dict.fromkeys(heading_keys + list(seen))]
                        if len(labels) == 2:
                            keys = [canonical_place_key(label) for label in labels]
                            d["places"] = [seen[key] for key in dict.fromkeys(keys + list(seen)) if key in seen]
            d["places"]=[p for p in d["places"] if p.get("resolution_status") != "AMBIGUOUS"]
            d["time_windows"]=self.detect_time_windows(d["text"])
            d["activities"]=self.detect_activities(d["text"])
        return days

    def detect_time_windows(self, text):
        q=(text or "").lower()
        found=[]
        patterns=[
            (r"\b(?:sáng|buổi sáng|morning)\b","morning"),
            (r"\b(?:trưa|buổi trưa|noon|lunch)\b","noon"),
            (r"\b(?:chiều|buổi chiều|afternoon)\b","afternoon"),
            (r"\b(?:tối|buổi tối|evening|dinner)\b","evening"),
            (r"\b(?:đêm|qua đêm|overnight)\b","overnight"),
        ]
        for pattern,label in patterns:
            if re.search(pattern,q): found.append(label)
        # Keep the route panel and the operations review on the same clock.
        # The free-form 24-hour pattern below would misread a range with PM.
        if re.search(r"\d[ \t]*[ap]\.?m\b", q):
            slots = events(text)
            if slots:
                found.extend({"from": row["start"], "to": row["end"]}
                             for row in slots if row["start"] and row["end"])
                return found
        for m in re.finditer(r"(?<!/)\b([01]?\d|2[0-3])(?::([0-5]\d))?\s*(?:-|đến|to)\s*([01]?\d|2[0-3])(?::([0-5]\d))?\s*(?:giờ|h)?\b(?!/)",q):
            found.append({"from":f"{int(m.group(1)):02d}:{int(m.group(2) or 0):02d}","to":f"{int(m.group(3)):02d}:{int(m.group(4) or 0):02d}"})
        return found

    def detect_activities(self, text):
        q=(text or "").lower()
        mapping={
            "sightseeing":["tham quan","tham quan phố cổ","tham quan di tích","ngắm cảnh"],
            "food":["ăn trưa","ăn tối","ăn sáng","ẩm thực","nhà hàng","bữa trưa","bữa tối"],
            "checkin":["check-in","check in","nhận phòng","trả phòng"],
            "outdoor":["đi bộ","leo núi","tắm biển","dù lượn","trekking","ngoài trời"],
            "transfer":["đón khách","tiễn khách","di chuyển","đi từ","đưa khách","sân bay"],
        }
        english = {
            "sightseeing": r"visit|sightseeing|guided tour",
            "food": r"breakfast|lunch|dinner",
            "checkin": r"check[ -]out",
            "outdoor": r"hiking|walking tour",
            "transfer": r"transfer|pick[ -]?up|drop[ -]?off|(?:bus|taxi|coach|flight|train|ferry) from",
        }
        return [kind for kind,terms in mapping.items()
                if any(t in q for t in terms) or re.search(r"\b(?:" + english[kind] + r")\b", q)]

    def resolve_place_mentions(self, text):
        """Return canonical place aliases and ambiguity notices without guessing."""
        q = " ".join((text or "").lower().split())
        q_ascii = "".join(c for c in unicodedata.normalize("NFD", q) if unicodedata.category(c) != "Mn")
        aliases = []
        for alias, canonical in self.PLACE_ALIASES.items():
            alias_ascii = "".join(c for c in unicodedata.normalize("NFD", alias) if unicodedata.category(c) != "Mn")
            if self._mention_position(alias, q) is not None or self._mention_position(alias_ascii, q_ascii) is not None:
                aliases.append({"mention":alias,"resolved":canonical,"confidence":"HIGH"})
        ambiguous = [
            {"mention":row["mention"],"candidates":[c["name"] for c in row["candidates"]],
             "confidence":"LOW","action":"Cần HDV chọn đúng địa điểm trước khi tối ưu tuyến."}
            for row in recognize(text)["ambiguities"]
        ]
        return {"aliases":aliases,"ambiguous":ambiguous}

    @staticmethod
    def _mention_position(name, text):
        if not name:
            return None
        match = re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I)
        return match.start() if match else None

    def _exact_place(self, label):
        canonical = canonical_entity_name(label)
        cached = PLACE_CACHE.get(label.casefold()) or CACHED_PLACES_BY_NAME.get(canonical.casefold())
        if cached:
            name, lat, lon = cached
            return {"name":canonical_entity_name(name),"lat":lat,"lon":lon,"source":"hdvia-cache"}
        item = RECOGNIZED_PLACES.get(registry_key(label))
        if not item or non_geographic(item):
            return None
        catalog = item.get("catalog") or {}
        return {"name":canonical_entity_name(item["name"]),"lat":catalog.get("lat"),"lon":catalog.get("lon"),
                "source":"hdvia-catalog" if catalog.get("lat") is not None else "coverage-registry",
                "province":item.get("province"),"region":item.get("region")}

    def _ordered_route_stops(self, text):
        """Resolve each route segment in place, without collapsing revisits."""
        if _administrative_area(text):
            return []
        line=(text or "").split("\n",1)[0]
        prefix=route_prefix(line)
        start=prefix.end() if prefix else 0
        if prefix:
            leading_duration=DURATION.match(line,len(line)-len(line[start:].lstrip()))
            if leading_duration:
                start=leading_duration.end()
        while start < len(line) and line[start] in " :\t":
            start+=1
        if prefix:
            qualifier=re.match(r"(?:đi|qua|tuyến)[ \t]+",line[start:],re.I)
            if qualifier:
                start+=qualifier.end()
        duration=DURATION.search(line,start)
        end=duration.start() if duration else route_end(line)
        if re.match(r"(?:bay|xe|tàu|phà|di chuyển)\s+(?:từ|đi|đến)\b",line[start:end],re.I) or re.search(r"[:;?!]",line[start:end]):
            return []
        separator=ROUTE_SEPARATOR
        if duration and _administrative_area(line[start:end]):
            return [_administrative_area(line[start:end])]
        if (duration or (prefix and DURATION.search(line,0,start))) and not separator.search(line,start,end):
            separator=re.compile(r"[ \t]*,[ \t]*")
        bounds=[(m.start(),m.end()) for m in separator.finditer(line,start,end)]
        if not bounds:
            return []
        spans=list(zip([start, *(b for _,b in bounds)], [*(a for a,_ in bounds),end]))
        parts=[]
        for left,right in spans:
            label=line[left:right].strip(" ,.!\t")
            if not label or not re.search(r"[^\W\d_]", label) or len(label)>120:
                return []
            if parts and self._exact_place(line[parts[-1][0]:right].strip()):
                left=parts.pop()[0]
                label=line[left:right].strip(" ,.!\t")
            parts.append((left,right,label))
        if len(parts)<2:
            return []
        stops=[]
        geocoded={}
        for left, right, label in parts:
            area=_administrative_area(label)
            if area:
                area.update(input_label=label,position=left,position_end=right)
                stops.append(area)
                continue
            ambiguity=self.resolve_place_mentions(label)["ambiguous"]
            place=None if ambiguity else self._exact_place(label)
            if not ambiguity and (not place or place.get("lat") is None or place.get("lon") is None):
                query=(place or {}).get("name") or label
                if query not in geocoded and len(geocoded)<8 and not has_unqualified_person(query):
                    geocoded[query]=self._geocode(query)
                candidate=geocoded.get(query)
                if candidate and not non_geographic(candidate) and candidate.get("lat") is not None and candidate.get("lon") is not None:
                    place={**candidate,"name":query}
            status="AMBIGUOUS" if ambiguity else "UNRESOLVED"
            if place:
                status="RESOLVED" if place.get("lat") is not None and place.get("lon") is not None else "COORDINATES_REQUIRED"
            stop=dict(place or {"name":label,"lat":None,"lon":None,"source":"route-input"})
            left+=len(line[left:right])-len(line[left:right].lstrip(" ,.!\t"))
            stop.update(input_label=label,position=left,position_end=left+len(label),
                        resolution_status=status,route_ready=status=="RESOLVED")
            if ambiguity:
                stop["ambiguities"]=ambiguity
            stops.append(stop)
        return stops

    def _detect_places(self,text):
        """Resolve known places in the order they appear, including common HDV aliases."""
        # Mask administrative spans before normal name matching. Preserve offsets
        # and a single geocoder budget even with many activities in the same day.
        area = _administrative_area(text)
        if area:
            return [area]
        matches=[]; seen=set()
        def mask(match):
            area = _administrative_area(match.group())
            if not area:
                return match.group()
            matches.append((match.start(),area))
            return " " * len(match.group())
        if re.search(r"(?i)\b(?:xã|phường|đặc khu|thành phố|tỉnh)\s", text or ""):
            chunks = re.compile(r"[^;\n→>]+")
            text = chunks.sub(mask, text)
        low=(text or "").lower()
        aliases=self.resolve_place_mentions(text)
        canonical_mentions=[a["resolved"] for a in aliases["aliases"]]
        for key,(name,lat,lon) in PLACE_CACHE.items():
            start=self._mention_position(key,low)
            if name in seen or start is None:
                continue
            matches.append((start,{"name":canonical_entity_name(name),"lat":lat,"lon":lon,"source":"hdvia-cache"}))
            seen.add(name)
        for canonical in canonical_mentions:
            for key,(name,lat,lon) in PLACE_CACHE.items():
                if name == canonical and name not in seen:
                    start=self._mention_position(canonical_place_key(canonical),canonical_place_key(low))
                    start=len(low) if start is None else start
                    matches.append((start,{"name":canonical_entity_name(name),"lat":lat,"lon":lon,"source":"hdvia-alias"})); seen.add(name); break
        # Preserve recognized Vietnam tourism names even when this local route cache
        # has no coordinates. Never silently drop a known place from a journey.
        # Long source schedules can exceed the normal conversational lookup cap.
        # Keep existing live-geocode budget; additional recognized names do not
        # receive fabricated coordinates or trigger more remote requests.
        registry_limit=64 if len(events(text))>=2 else 8
        for registry_index,item in enumerate(resolve_known_place(text or "",limit=registry_limit)):
            if non_geographic(item):
                continue
            name=item.get("name")
            if any(canonical_place_key(name) in {canonical_place_key(c) for c in a["candidates"]} for a in aliases["ambiguous"]):
                continue
            catalog=item.get("catalog") or {}
            canonical_catalog_name=catalog.get("name")
            if canonical_catalog_name and canonical_catalog_name in seen:
                continue
            if not name or name in seen: continue
            if catalog.get("lat") is not None and catalog.get("lon") is not None:
                place={"name":name,"lat":float(catalog["lat"]),"lon":float(catalog["lon"]),"source":"hdvia-catalog","route_ready":True}
            else:
                # Recognition alone is not enough for Weather/Route. Resolve a
                # recognized province/hub through the live geocoder before returning
                # an incomplete point. This keeps the Entity -> coordinate ->
                # Weather/Routing chain intact for newly learned destinations.
                resolved = self._geocode(name) if registry_index<8 else None
                if (resolved and not non_geographic(resolved) and
                        resolved.get("lat") is not None and resolved.get("lon") is not None):
                    # The registry owns the identity; the configured resolver
                    # supplies coordinates, not a replacement place name.
                    place = {**resolved, "name": name}
                    place.setdefault("source", "geocoding")
                    place.setdefault("route_ready", True)
                    place.setdefault("province", item.get("province"))
                    place.setdefault("region", item.get("region"))
                else:
                    place={"name":name,"lat":None,"lon":None,"source":"coverage-registry","province":item.get("province"),"region":item.get("region"),"route_ready":False}
            start=self._mention_position(name,low)
            matches.append((len(low) if start is None else start,place))
            seen.add(name)
        found=[place for _,place in sorted(matches,key=lambda item:item[0])]
        if not aliases["ambiguous"]:
            # Never stop after resolving the first segment. A mixed itinerary can
            # contain one catalogued place plus one newly encountered place, and
            # dropping the latter is exactly the failure mode that causes missing
            # weather/route data in the final answer.
            parts = re.split(r"\s*(?:→|->|>)\s*|\s*,\s*(?=(?:ngày|day)\s*\d+)", text or "", flags=re.I)
            for part in parts:
                part = re.sub(r"(?i)^\s*(?:ngày|day)\s*\d+\s*[:\-]?\s*", "", " ".join(part.split()))
                if not (2<=len(part)<=60):
                    continue
                normalized_part = canonical_entity_name(part)
                if any(canonical_entity_name(str(x.get("name",""))) == normalized_part for x in found):
                    continue
                if has_unqualified_person(part):
                    continue
                p = self._geocode(part)
                if p and not non_geographic(p):
                    found.append(p)
        # Final entity collapse is deliberately done before Weather/Routing so
        # aliases cannot trigger duplicate API calls or duplicate visible cards.
        return deduplicate_places([p for p in found if not non_geographic(p)])

    def _persistent_coordinate(self, name):
        """Read the coordinate learned by the autonomous coordinate engine."""
        try:
            path=os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "warehouse", "coordinate_index.json")
            with open(path, "r", encoding="utf-8") as f:
                payload=json.load(f)
            records=payload.get("records", {}) if isinstance(payload, dict) else {}
            key=" ".join(str(name or "").casefold().split())
            item=records.get(key)
            if item and item.get("lat") is not None and item.get("lon") is not None:
                return {"name":item.get("name") or name,"lat":float(item["lat"]),"lon":float(item["lon"]),
                        "source":"hdvia-coordinate-index","route_ready":True,
                        "coordinate_confidence":item.get("confidence"),
                        "coordinate_updated_at":item.get("updated_at")}
        except Exception:
            pass
        return None

    def _open_api_geocoder(self,name):
        """Resolve coordinates from HDVIA memory first, then live open geocoders."""
        remembered=self._persistent_coordinate(name)
        if remembered:
            return remembered
        from provider_budget import can_wait
        if not OPEN_API_ADAPTER.live_geocoding or not can_wait(0.1):
            return None
        result=OPEN_API_ADAPTER.geocode(name)
        for item in (result.get("data",{}).get("results",[]) if result.get("ok") else []):
            lat=item.get("latitude"); lon=item.get("longitude")
            if lat is not None and lon is not None:
                return {"name":item.get("name") or name,"lat":float(lat),"lon":float(lon),"source":"open-meteo-geocoding","route_ready":True}
        return self._nominatim(name)

    def _nominatim(self,name):
        if production_provider_hold("osm_nominatim"):
            return None
        try:
            q=urllib.parse.urlencode({"q":name+", Vietnam","format":"jsonv2","limit":1})
            req=urllib.request.Request(
                "https://nominatim.openstreetmap.org/search?"+q,
                headers={"User-Agent":"HDVIA/1.8.1-beta-commercial Journey Intelligence"})
            bounded_timeout(6)
            _throttle_public_host(req.full_url)
            with urllib.request.urlopen(req,timeout=bounded_timeout(6)) as r:
                raw=r.read(2_000_001)
                if len(raw)>2_000_000:
                    return None
                data=json.loads(raw.decode("utf-8"))
            if data:
                return {"name":name,"lat":float(data[0]["lat"]),
                        "lon":float(data[0]["lon"]),"source":"nominatim"}
        except Exception:
            return None

    def _fallback_weather(self):
        return align_forecast_slots([], datetime.now(LOCAL).date())

    def _open_meteo(self,p):
        """Open-Meteo adapter with the existing deterministic fallback."""
        if p.get("lat") is None or p.get("lon") is None:
            return self._fallback_weather()
        live=OPEN_API_ADAPTER.weather(float(p["lat"]), float(p["lon"]), FORECAST_DAYS)
        data = live.get("data") if live.get("ok") is True else None
        daily = data.get("daily") if isinstance(data, dict) else None
        today=datetime.now(LOCAL).date()
        rows=daily_rows(daily,today)
        freshness = live.get("freshness") or {}
        state=str(freshness.get("state") or "LIVE").upper()
        fetched_at = live.get("fetched_at")
        if rows and state in {"LIVE","CACHE"}:
            from journey_hourly_weather import hourly_packets
            hourly=hourly_packets(live,float(p["lat"]),float(p["lon"]),today,now=datetime.now(timezone.utc))
            out=[]
            for row in rows:
                code=row.get("code",-1)
                out.append({**row,"provider":live.get("provider"),**({"source_url":live["source_url"]} if live.get("provider")=="visual_crossing" else {}),"condition":WEATHER_CODES.get(code,"Không rõ"),"code":code,
                            "rain_mm":row.get("rain_mm"),"tmin":row.get("tmin"),"tmax":row.get("tmax"),
                            "rain":row.get("rain"),"wind":row.get("wind"),"provider_state":state,
                            **({"hourly_forecast":hourly[row["date"]]} if row["date"] in hourly else {}),
                            **({"fetched_at": fetched_at} if isinstance(fetched_at, str) else {})})
            return align_forecast_slots(out,today)
        return align_forecast_slots([],today)

    def _normalize_weather(self, weather):
        """Keep seven dated slots without shifting later observations."""
        base=datetime.now(LOCAL).date()
        for row in weather if isinstance(weather,list) else []:
            if not isinstance(row,dict):
                continue
            value=row.get("date")
            if not isinstance(value,str):
                continue
            try:
                parsed=date.fromisoformat(value)
            except ValueError:
                continue
            if parsed.isoformat()==value:
                base=parsed
                break
        return align_forecast_slots(weather,base)

    def _forecast_for_day(self, place_name, day_number, weather, calendar_weather=None):
        """Select only the forecast that belongs to this journey day."""
        if calendar_weather is not None:
            item=calendar_weather.get(place_name,{}).get(day_number)
            return [item] if isinstance(item,dict) else []
        forecast=weather.get(place_name) or []
        if 1<=day_number<=len(forecast) and isinstance(forecast[day_number-1],dict):
            return [forecast[day_number-1]]
        return []

    def risk(self,w):
        evidence=forecast_risk_evidence(w)
        level=evidence["level"]
        incomplete=evidence["incomplete"]
        if level=="UNKNOWN":
            return {"level":"UNKNOWN","reason":"Chưa đủ dữ liệu thời tiết.","action":"Kiểm tra lại trước tour.",
                    "risk_evidence":evidence}
        action={"HIGH":"Chuẩn bị Plan B và thông báo HDV/khách.",
                "MEDIUM":"Theo dõi sát, dành thời gian dự phòng và chuẩn bị phương án thay thế.",
                "LOW":"Theo dõi thông thường."}[level]
        reason="Mưa/gió/nhiệt độ có thể ảnh hưởng hoạt động ngoài trời."
        if incomplete:
            reason+=" Một số chỉ số dự báo còn thiếu; chưa thể đánh giá đầy đủ."
        return {"level":level,"reason":reason,"action":action,"risk_evidence":evidence}

    def _parse_start_date(self, start_date):
        if not start_date:
            return None
        if isinstance(start_date, datetime):
            return start_date.date()
        value=str(start_date).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
        return None

    def _time_window_minutes(self, windows):
        total=0
        explicit=[]
        for w in windows or []:
            if not isinstance(w, dict):
                continue
            def mins(v):
                h,m=map(int,str(v).split(":")); return h*60+m
            a,b=mins(w["from"]),mins(w["to"])
            if b < a:
                b += 24*60
            total += b-a
            explicit.append((a,b))
        return total, explicit

    def _activity_minutes(self, activities, places_count):
        base={"sightseeing":120,"food":60,"checkin":45,"outdoor":120,"transfer":30}
        total=sum(base.get(x,0) for x in activities or [])
        if not total and places_count:
            total=90*places_count
        return total

    def _calendarized_weather(self, weather, start_date, days):
        start=self._parse_start_date(start_date)
        if not start:
            return None
        indexed={}
        for name, forecast in weather.items():
            by_date={str(x.get("date")):x for x in forecast if isinstance(x,dict)}
            indexed[name]={}
            for d in days:
                actual=start+timedelta(days=d["day"]-1)
                indexed[name][d["day"]]=by_date.get(str(actual))
        return indexed

    def _time_window_minutes(self, windows):
        total=0
        explicit=[]
        for w in windows or []:
            if not isinstance(w, dict):
                continue
            def mins(v):
                h,m=map(int,str(v).split(":")); return h*60+m
            a,b=mins(w["from"]),mins(w["to"])
            if b < a:
                b += 24*60
            total += b-a
            explicit.append((a,b))
        return total, explicit

    def _activity_minutes(self, activities, places_count):
        base={"sightseeing":120,"food":60,"checkin":45,"outdoor":120,"transfer":30}
        total=sum(base.get(x,0) for x in activities or [])
        if not total and places_count:
            total=90*places_count
        return total

    def _calendarized_weather(self, weather, start_date, days):
        start=self._parse_start_date(start_date)
        if not start:
            return None
        indexed={}
        for name, forecast in weather.items():
            by_date={str(x.get("date")):x for x in forecast if isinstance(x,dict)}
            indexed[name]={}
            for d in days:
                actual=start+timedelta(days=d["day"]-1)
                indexed[name][d["day"]]=by_date.get(str(actual))
        return indexed

    @staticmethod
    def _route_day_points(days):
        """Propose a road transfer to each arriving day, preserving visit lists."""
        previous = None
        for day in days:
            points = list(day.get("stops") or day.get("places", []))
            origin = None
            day_modes = day.get("transport_modes") or modes(day.get("text"))
            transfer_unknown = any(mode != "ROAD" for mode in day_modes)
            if day.get("supplied_schedule"):
                yield day, points, None, True
                previous = day
                continue
            previous_points = (previous.get("stops") or previous.get("places", [])) if previous else []
            consecutive = previous is not None and day["day"] == previous["day"] + 1
            if consecutive and previous_points and points and previous_points[-1]["name"] != points[0]["name"]:
                previous_modes = previous.get("transport_modes") or modes(previous.get("text"))
                other_transport = transfer_unknown or any(mode != "ROAD" for mode in previous_modes)
                if other_transport:
                    transfer_unknown = True
                else:
                    origin = previous_points[-1]["name"]
                    points.insert(0, previous_points[-1])
            if len({p["name"] for p in points})>1 and any(canonical_place_key(p["name"]) in ISLAND_TRANSFERS for p in points):
                transfer_unknown=True
            yield day, points, origin, transfer_unknown
            previous = day

    def _validate_time_feasibility(self, days, start_date=None):
        flags=[]
        for d, places, _, transfer_unknown in self._route_day_points(days):
            if d.get("supplied_schedule"):
                continue  # explicit slots are checked separately; avoid summed guessed durations
            windows=d.get("time_windows",[])
            window_minutes,_=self._time_window_minutes(windows)
            required=self._activity_minutes(d.get("activities",[]),len(d.get("places",[])))
            route_ready=not transfer_unknown and all(_coord(p) is not None for p in places)
            dist=(sum(haversine_km(places[i],places[i+1]) for i in range(len(places)-1)) if route_ready and len(places)>1 else 0)
            drive=round((dist/45.0)*60) if dist else 0
            required += drive + (round(drive*0.20) if drive else 0)
            if window_minutes and required > window_minutes + 30:
                flags.append({"code":"TIME_INFEASIBLE","severity":"HIGH","message":f"Ngày {d['day']} có khoảng thời gian khai báo {window_minutes} phút nhưng nhu cầu ước tính khoảng {required} phút."})
            elif window_minutes and required > window_minutes:
                flags.append({"code":"TIME_TIGHT","severity":"MEDIUM","message":f"Ngày {d['day']} có lịch khá sát: khoảng {window_minutes} phút cho khoảng {required} phút nhu cầu ước tính."})
            if windows and any(isinstance(w,dict) and w["from"]==w["to"] for w in windows):
                flags.append({"code":"ZERO_TIME_WINDOW","severity":"HIGH","message":f"Ngày {d['day']} có khung giờ bắt đầu và kết thúc trùng nhau."})
        return flags

    def validate_journey(self, days, places, start_date=None):
        """Deterministic feasibility checks before an HDV commits to the plan."""
        flags=[]
        seen_days=set()
        for d in days:
            day=d.get("day")
            if day in seen_days:
                flags.append({"code":"DUPLICATE_DAY","severity":"HIGH","message":f"Ngày {day} xuất hiện nhiều lần."})
            seen_days.add(day)
            if not d.get("places"):
                flags.append({"code":"EMPTY_DAY","severity":"MEDIUM","message":f"Ngày {day} chưa có điểm đến rõ ràng."})
            if len(d.get("places",[]))>=5:
                flags.append({"code":"DENSE_DAY","severity":"MEDIUM","message":f"Ngày {day} có {len(d['places'])} điểm; nên kiểm tra thời gian thực tế."})
        for d, route_points, _, transfer_unknown in self._route_day_points(days):
            if d.get("supplied_schedule"):
                continue  # full-day road distance is not a verified transfer
            if transfer_unknown:
                flags.append({"code":"TRANSFER_MODE_UNVERIFIED","severity":"MEDIUM","message":f"Ngày {d['day']} có chặng nối khác phương tiện đường bộ; cần xác nhận thời lượng riêng."})
            if any(p.get("lat") is None or p.get("lon") is None for p in route_points):
                flags.append({"code":"PLACE_COORDINATES_REQUIRED","severity":"MEDIUM","message":f"Ngày {d['day']} có điểm đã nhận diện nhưng chưa có tọa độ định tuyến; cần bổ sung định vị trước khi tối ưu quãng đường."})
                continue
            if transfer_unknown:
                continue
            dist=sum(haversine_km(route_points[i],route_points[i+1]) for i in range(len(route_points)-1))
            drive=round((dist/45.0)*60) if dist else 0
            if drive>300:
                flags.append({"code":"LONG_TRANSFER","severity":"HIGH","message":f"Ngày {d['day']} có khoảng {drive//60} giờ {drive%60} phút di chuyển ước tính."})
            elif drive>240:
                flags.append({"code":"LONG_TRANSFER","severity":"MEDIUM","message":f"Ngày {d['day']} có thời gian di chuyển ước tính trên 4 giờ."})
        names=[p["name"] for p in places]
        duplicates={n for n in names if names.count(n)>1}
        if duplicates:
            flags.append({"code":"DUPLICATE_PLACE","severity":"LOW","message":"Điểm lặp lại: " + ", ".join(sorted(duplicates)) + ". Hãy xác nhận có chủ ý hay không."})
        flags.extend(self._validate_time_feasibility(days, start_date=start_date))
        return flags

    def explain_recommendations(self, route, weather_impact, validation_flags):
        reasons=[]
        for d in route:
            if (d.get("estimated_drive_minutes") or 0)>240:
                reasons.append({"day":d["day"],"reason":"Thời gian di chuyển cao","evidence":f"~{d['estimated_drive_minutes']} phút lái xe + {d['recommended_buffer_minutes']} phút buffer","action":"Giảm điểm hoặc tăng thời gian nghỉ."})
        for w in weather_impact:
            if w["level"] in ("HIGH","MEDIUM"):
                metrics = [label.format(w[key]) for key, label in (
                    ("max_rain_probability", "Xác suất mưa tối đa {}%"),
                    ("max_wind_kmh", "gió tối đa {} km/h"),
                    ("max_temperature_c", "nhiệt độ tối đa {}°C"),
                ) if w.get(key) is not None]
                evidence = ("Cảnh báo chính thức đúng ngày" if w.get("official_alerts") else
                            ", ".join(metrics) or "Hiện tượng thời tiết trong dự báo theo ngày")
                reasons.append({"day":w["day"],"reason":"Thời tiết có thể ảnh hưởng hoạt động","evidence":evidence,"action":w["action"]})
        for f in validation_flags:
            if f["severity"] in ("HIGH","MEDIUM"):
                reasons.append({"day":None,"reason":f["message"],"evidence":f["code"],"action":"Rà lại lịch trước khi chốt tour."})
        return reasons

    def _find_place(self, mention):
        candidates=self.detect_places(mention)
        if candidates:
            return candidates[0]
        return None

    def _clean_day_text(self, places, fallback=""):
        if places:
            return " → ".join(p["name"] for p in places)
        return " ".join((fallback or "").split()).strip(" →,-")

    def mutate_journey(self, raw, command):
        """Apply robust natural-language itinerary mutations without guessing ambiguous places."""
        days=self.parse_days(raw)
        q=" ".join((command or "").lower().split())
        changed=False; notes=[]; clarification=None

        def day_by_no(n):
            return next((d for d in days if d["day"]==n), None)

        # "Đổi ngày 2 sang Hội An" / "Ngày 2 đổi thành Hội An" means replace the day.
        replace_patterns=[
            r"(?:đổi|doi)\s+(?:ngày|ngay)\s+(\d+)\s+(?:sang|thành|thanh|bằng|bang|qua|vào|vao)\s+(.+)$",
            r"(?:ngày|ngay)\s+(\d+)\s+(?:đổi|doi)\s+(?:thành|thanh|sang|bằng|bang)\s+(.+)$",
        ]
        for pat in replace_patterns:
            m=re.search(pat,q)
            if m:
                day_no=int(m.group(1)); mention=m.group(2).strip(" .,-")
                p=self._find_place(mention)
                if not p:
                    clarification={"type":"PLACE_NOT_RECOGNIZED","command":command,"message":"Chưa xác định được điểm đến muốn thay thế."}
                    return {"changed":False,"itinerary":raw,"notes":[],"days":days,"clarification":clarification}
                d=day_by_no(day_no)
                if not d:
                    return {"changed":False,"itinerary":raw,"notes":[f"Không tìm thấy ngày {day_no}."],"days":days,"clarification":None}
                d["places"]=[p]; d["text"]=p["name"]
                changed=True; notes.append(f"Đã đổi toàn bộ ngày {day_no} thành {p['name']}.")
                break
        if not changed:
            # Add: "thêm X vào ngày 2" OR "ngày 2 thêm X"
            add=re.search(r"(?:thêm|them)\s+(.+?)\s+(?:vào|vao)\s+(?:ngày|ngay)\s+(\d+)$",q)
            if not add:
                add=re.search(r"(?:ngày|ngay)\s+(\d+)\s+(?:thêm|them)\s+(.+)$",q)
                if add:
                    mention,day_no=add.group(2),int(add.group(1))
                else:
                    mention,day_no=None,None
            else:
                mention,day_no=add.group(1),int(add.group(2))
            if mention is not None:
                p=self._find_place(mention.strip(" .,-"))
                d=day_by_no(day_no)
                if p and d:
                    if p["name"] not in [x["name"] for x in d.get("places",[])]:
                        d["places"].append(p); changed=True; notes.append(f"Đã thêm {p['name']} vào ngày {day_no}.")
                    else:
                        notes.append(f"{p['name']} đã có trong ngày {day_no}.")
                elif not p:
                    clarification={"type":"PLACE_NOT_RECOGNIZED","command":command,"message":"Chưa xác định được điểm đến muốn thêm."}
                elif not d:
                    notes.append(f"Không tìm thấy ngày {day_no}.")

        # Move: "chuyển Hội An sang ngày 2", "cho Hội An xuống ngày 3", "đổi Hội An sang ngày 2".
        if not changed:
            move=re.search(r"(?:chuyển|chuyen|cho)\s+(.+?)\s+(?:sang|qua|vào|vao|xuống|xuong)\s+(?:ngày|ngay)\s+(\d+)$",q)
            if not move:
                move=re.search(r"(?:đổi|doi)\s+(.+?)\s+(?:sang|qua)\s+(?:ngày|ngay)\s+(\d+)$",q)
            if move:
                target=move.group(1).strip(" .,-"); dest_day=int(move.group(2)); moved=None; source=None
                for d in days:
                    for p in list(d.get("places",[])):
                        if target in p["name"].lower() or target in target_aliases(p["name"]):
                            d["places"].remove(p); source=d; moved=p; break
                    if moved: break
                dest=day_by_no(dest_day)
                if moved and dest:
                    if moved["name"] not in [x["name"] for x in dest.get("places",[])]: dest["places"].append(moved)
                    changed=True; notes.append(f"Đã chuyển {moved['name']} sang ngày {dest_day}.")
                elif moved and not dest:
                    source["places"].append(moved); notes.append(f"Không tìm thấy ngày {dest_day}; giữ nguyên {moved['name']}.")
                elif not moved:
                    notes.append(f"Chưa tìm thấy điểm {target} trong lịch trình.")

        # Remove: "bỏ Hội An", "xóa Bà Nà khỏi ngày 2".
        if not changed:
            remove = re.fullmatch(r"(?:hãy |vui lòng )?(?:bỏ|bo|xóa|xoa|xoá)\s+(.+?)(?:\s+(?:khỏi|khoi|ở|trong)\s+(?:ngày|ngay)\s+(\d+))?[.?!]*",q)
            if remove and not re.search(r"\b(?:thay|đổi) bằng\b", q):
                target = canonical_place_key(remove[1].strip(" .,-"))
                day_no = int(remove[2]) if remove[2] else None
                candidates = [(d,p) for d in days if day_no is None or d["day"] == day_no
                              for p in d.get("places", [])
                              if target in {canonical_place_key(a) for a in [p["name"], *target_aliases(p["name"])]}]
                if len(candidates) == 1:
                    d,p = candidates[0]
                    if len(d["places"]) == 1:
                        notes.append(f"{p['name']} là điểm duy nhất của ngày {d['day']}. Bạn muốn thay bằng điểm nào?")
                    else:
                        d["places"].remove(p)
                        changed=True
                        notes.append(f"Đã bỏ {p['name']} khỏi ngày {d['day']}.")
                elif len(candidates)>1:
                    notes.append("Điểm này xuất hiện nhiều lần. Bạn muốn bỏ ở ngày nào?")
                else:
                    notes.append("Chưa xác định được điểm cần bỏ trong ngày đã chọn.")

        # Replace in-place: "bỏ Bà Nà, thay bằng Mỹ Sơn" / "thay Bà Nà bằng Mỹ Sơn".
        if not changed:
            repl=re.search(r"(?:bỏ|bo)\s+(.+?),?\s+(?:thay|đổi|doi)\s+(?:bằng|bang)\s+(.+)$",q)
            if not repl:
                repl=re.search(r"(?:thay|doi)\s+(.+?)\s+(?:bằng|bang)\s+(.+)$",q)
            if repl:
                old,new_name=repl.group(1).strip(" .,-"),repl.group(2).strip(" .,-")
                np=self._find_place(new_name)
                if np:
                    for d in days:
                        for i,p in enumerate(d.get("places",[])):
                            if old in p["name"].lower() or old in target_aliases(p["name"]):
                                d["places"][i]=np; changed=True; notes.append(f"Đã thay {p['name']} bằng {np['name']} ở ngày {d['day']}."); break
                        if changed: break

        for d in days:
            d["text"]=self._clean_day_text(d.get("places",[]),d.get("text",""))
            d["time_windows"]=self.detect_time_windows(d["text"])
            d["activities"]=self.detect_activities(d["text"])
        rebuilt=[]
        for d in sorted(days,key=lambda x:x["day"]):
            rebuilt.append(f"Ngày {d['day']}: {self._clean_day_text(d.get('places',[]),d.get('text',''))}")
        return {"changed":changed,"itinerary":"\n".join(rebuilt),"notes":notes,"days":days,"clarification":clarification}

    def infer_trip_length(self, text, parsed_days=None):
        """Infer requested trip length from Vietnamese tour notation without inventing dates."""
        raw = normalize_tour_layout(text)
        markers = list(DAY_MARKER.finditer(raw))
        head = raw[:markers[0].start()] if markers else raw
        duration = DURATION.search(head)
        return max([int(duration["days"]) if duration else 0,
                    *(int(m[1]) for m in markers),
                    *(int(d.get("day",0)) for d in parsed_days or [])])

    def _profile_label(self, profile):
        profiles={"general":"Khách tổng quát","india":"Khách Ấn Độ","korea":"Khách Hàn Quốc","europe":"Khách châu Âu"}
        return profiles.get(str(profile or "general").lower(), "Khách tổng quát")

    @staticmethod
    def propose_catalog_visits(route):
        """Suggest exact catalog highlights; never replace supplied stops or certify access."""
        used = set()
        for day in route:
            if day.get("day_assignment") != "PROPOSAL" or day.get("activities"):
                continue
            candidates = []
            for name in day.get("places", []):
                record = RECOGNIZED_PLACES.get(registry_key(name), {})
                # An administrative record can shadow the travel catalog. Rejoin
                # only the exact name for suggestions, never copy coordinates.
                from destination_catalog import BY_NAME
                catalog = record.get("catalog") or BY_NAME.get(name.lower()) or {}
                if not catalog:
                    # Only exact current provincial names, never infer from an old alias.
                    from province_data import PROVINCES_CURRENT
                    from guide_vietnam import EXCLUDED_HUBS
                    local = next((p for p in PROVINCES_CURRENT
                                  if name in (p["name"],p["aliases"][0])), None)
                    if local:
                        catalog = {"name": name, "highlights": [
                            h for h in local["tourism_hubs"] if h not in EXCLUDED_HUBS and h != name]}
                if registry_key(catalog.get("name")) != registry_key(name):
                    continue
                for highlight in catalog.get("highlights") or []:
                    if not isinstance(highlight, str) or not highlight.strip():
                        continue
                    key = registry_key(highlight)
                    if key and key not in used and all(registry_key(x["name"]) != key for x in candidates):
                        candidates.append({"name": highlight, "anchor": name})
            # One main candidate per day, not a claim that all highlights are
            # reachable within the day or that any attraction is open.
            selected = candidates[:1]
            if not selected:
                continue
            used.add(registry_key(selected[0]["name"]))
            day["proposed_visits"] = selected
            day["proposed_schedule"] = (
                "Sau khi xác nhận giờ đón và thời lượng di chuyển: tham quan điểm chính; "
                "bố trí bữa ăn, nghỉ xen kẽ và thời gian dự phòng. "
                "Chưa chốt giờ mở cửa, thời lượng hoặc khả năng tiếp cận."
            )
            day["proposed_alternative"] = candidates[1] if len(candidates) > 1 else None

    @staticmethod
    def _proposal_day_timing(anchors, route_day, style, *, preceding_anchors, weather_known, risky):
        """Budget explicit visit order without splitting an aggregate route estimate into guessed legs."""
        rows = []
        local_minutes = 0
        visit_minutes = {"EXPERIENCE": 90, "PREMIUM": 90, "ADAPTIVE_PACE": 60}.get(style, 75)
        adaptive = style == "ADAPTIVE_PACE"
        route_origin = route_day.get("interday_transfer_from")
        missing_origin = preceding_anchors == [] and bool(anchors)
        origin = route_origin or ((preceding_anchors or [None])[-1])
        transfer_required = bool(anchors and (any(a != b for a, b in zip(anchors, anchors[1:]))
                                               or (origin and origin != anchors[0])
                                               or route_day.get("interday_transfer_unknown") or missing_origin))
        transfer_minutes = route_day.get("estimated_drive_minutes")
        if (not transfer_required or missing_origin or route_day.get("interday_transfer_unknown")
                or (origin and origin != anchors[0] and route_origin != origin)
                or route_day.get("routing_confidence") not in {"LIVE", "CACHE", "ESTIMATE"}
                or type(transfer_minutes) is not int or transfer_minutes <= 0):
            transfer_minutes = None
        leg_count = sum(a != b for a, b in zip(anchors, anchors[1:])) + bool(anchors and origin and origin != anchors[0])
        buffer_minutes = route_day.get("recommended_buffer_minutes") if transfer_minutes is not None else None
        main_by_anchor = {row["anchor"]: row["name"] for row in route_day.get("proposed_visits", [])}
        transfer_basis = ("ROUTE_ESTIMATE" if leg_count == 1 else "IN_AGGREGATE_ESTIMATE") if transfer_minutes is not None else "REQUIRES_CONFIRMATION"
        for anchor in anchors:
            if origin and origin != anchor:
                rows.append({"kind": "TRANSFER", "label": f"Di chuyển {origin} → {anchor}",
                             "origin": origin, "destination": anchor,
                             "duration_minutes": transfer_minutes if leg_count == 1 else None,
                             "duration_basis": transfer_basis})
            visit = main_by_anchor.get(anchor)
            rows.append({"kind": "VISIT", "label": f"Tham quan {visit or anchor}", "anchor": anchor,
                         "duration_minutes": visit_minutes, "duration_basis": "PLANNING_ESTIMATE"})
            local_minutes += visit_minutes
            if adaptive:
                rows.append({"kind": "REST", "label": f"Nghỉ tại {anchor}", "duration_minutes": 20,
                             "duration_basis": "PLANNING_ESTIMATE"})
                local_minutes += 20
            origin = anchor
        if transfer_required and (missing_origin or not any(row["kind"] == "TRANSFER" for row in rows)):
            rows.insert(0, {"kind": "TRANSFER", "label": "Xác nhận chặng nối", "duration_minutes": None,
                            "duration_basis": "REQUIRES_CONFIRMATION"})
        if anchors:
            rows.append({"kind": "MEAL", "label": "Bố trí bữa ăn", "duration_minutes": 60,
                         "duration_basis": "PLANNING_ESTIMATE"})
            local_minutes += 60
        for order, row in enumerate(rows, 1):
            row["order"] = order
        budget = {"planned_activity_minutes": local_minutes if rows else None,
                  "estimated_transfer_minutes": transfer_minutes, "estimated_buffer_minutes": buffer_minutes,
                  "transfer_status": "ESTIMATE_ONLY" if transfer_minutes is not None else (
                      "REQUIRES_CONFIRMATION" if transfer_required else "NO_STATED_LEG"),
                  "total_estimated_minutes": (local_minutes + (transfer_minutes or 0) + (buffer_minutes or 0)
                                              if rows and (not transfer_required or transfer_minutes is not None) else None)}
        alternative = route_day.get("proposed_alternative") or {}
        replacement = next((row for row in rows if row["kind"] == "VISIT" and row["anchor"] == alternative.get("anchor")), None)
        if replacement and weather_known and not risky:
            option = {"replace_activity_order": replacement["order"], "label": alternative["name"],
                      "condition": "Xác nhận giờ hoạt động, thời lượng và khả năng tiếp cận trước khi thay điểm."}
        elif rows and (not weather_known or risky):
            option = {"replace_activity_order": None, "label": "Điều chỉnh các mục bị ảnh hưởng",
                      "condition": "Xác nhận điều kiện thực tế và trao đổi với điều hành trước khi chọn mục thay thế."}
        else:
            return {"activities": rows, "time_budget": budget, "conditional_alternative": None}
        option.update(duration_minutes=None, status="NEEDS_CONFIRMATION", included_in_total=False)
        return {"activities": rows, "time_budget": budget, "conditional_alternative": option}

    def build_tour_intelligence(self, title, raw, days, places, profile="general", *, weather_impact=None, route=()):
        """Deterministic tour-design layer. It proposes options; it never overwrites the user's itinerary."""
        requested=max(self.infer_trip_length(raw,days), len(days), 1)
        count=len(days)
        requirements=self.explicit_guest_requirements(raw)
        need_adaptive=any(r["code"] in {"GENTLE_PACE","WHEELCHAIR_ACCESS"} for r in requirements)
        # Compare the existing proposal styles against actual upstream signals.
        # A risk signal can justify caution, never certify a venue or route.
        day_numbers={d["day"] for d in days}
        impacts=[r for r in (weather_impact or []) if isinstance(r,dict)
                 and type(r.get("day")) is int and r["day"] in day_numbers]
        official=any(r.get("official_alerts") or r.get("official_messages") for r in impacts)
        affected={r["day"] for r in impacts if r.get("level") in {"HIGH","MEDIUM"}
                  and r.get("forecast_basis")=="calendar_date" and r.get("forecast_dates")}
        unknown_weather=any(
            len([r for r in impacts if r["day"]==number])!=1
            or any(r.get("forecast_basis")!="calendar_date" or not r.get("forecast_dates")
                   or r.get("forecast_missing_places") or r.get("incomplete_metric_places")
                   or r.get("level") not in {"LOW","MEDIUM","HIGH"}
                   for r in impacts if r["day"]==number)
            for number in day_numbers)
        weather_known_days = {row["day"] for row in impacts
                              if row.get("forecast_basis") == "calendar_date" and row.get("forecast_dates")
                              and row.get("level") in {"LOW", "MEDIUM", "HIGH"}
                              and not (row.get("forecast_missing_places") or row.get("incomplete_metric_places"))}
        routes_by_day = {row["day"]: row for row in route}
        known=[p for p in places if p.get("name")]
        unique=[]
        seen=set()
        for p in known:
            if p["name"] not in seen:
                unique.append(p); seen.add(p["name"])
        if not unique:
            return {"status":"INSUFFICIENT_INPUT","requested_days":requested,"profile":profile,"candidates":[],"selected":"NONE"}
        # Keep the user's day structure authoritative. Candidate generation only fills a missing day count.
        styles=[
            ("CLASSIC","Cân bằng điểm nổi bật và nhịp di chuyển.",0.78),
            ("EXPERIENCE","Ưu tiên trải nghiệm địa phương và nhịp tour vừa phải.",0.84),
            ("PREMIUM","Ưu tiên ít điểm hơn, nhiều thời gian trải nghiệm và buffer.",0.82),
            ("WEATHER_SAFE","Ưu tiên phương án có khả năng chuyển đổi hoạt động ngoài trời.",0.80),
        ]
        if need_adaptive:
            styles.append(("ADAPTIVE_PACE","Ưu tiên nhu cầu di chuyển và nghỉ ngơi được nêu rõ; chưa xác nhận khả năng tiếp cận.",0.84))
        candidates=[]
        # Build a useful day structure even when the input names only one destination.
        # The optimizer must never fabricate attractions; it uses the known places as anchors
        # and assigns each requested day a distinct operational purpose.
        day_roles=[]
        if count == 1:
            day_roles=[("FULL_DAY","Ngày trọn vẹn", "Phân bổ điểm chính + trải nghiệm + buffer trong cùng ngày.")]
        else:
            day_roles.append(("START","Ngày 1 — Bắt đầu hành trình", "Ưu tiên nhịp hợp lý, xác nhận điểm đón và phân bổ thời gian theo lịch trình thực tế."))
            for i in range(2, count):
                if i == count - 1:
                    day_roles.append(("CORE",f"Ngày {i} — Trọng tâm hành trình", "Ưu tiên trải nghiệm/điểm chính còn thiếu và giữ buffer cho chặng tiếp theo."))
                else:
                    day_roles.append(("EXPERIENCE",f"Ngày {i} — Ngày trải nghiệm", "Ưu tiên cụm trải nghiệm chính, tránh xếp quá nhiều điểm rời rạc."))
            day_roles.append(("END",f"Ngày {count} — Kết thúc hành trình", "Giữ buffer và xác nhận điểm kết thúc theo lịch trình thực tế; không tự giả định sân bay hoặc giờ khởi hành."))
        # Distinct design proposals must differ in their practical instructions,
        # not just their labels. These are conditional planning policies, not
        # invented itineraries, measured cost savings or service confirmations.
        design_policies={
            "CLASSIC":("Giữ điểm chính và thứ tự tuyến; xác nhận thời lượng tại từng điểm.",
                       "Giữ độ bao phủ điểm tham quan nhưng cần dự phòng chậm lịch."),
            "EXPERIENCE":("Dành khoảng thời gian cho trải nghiệm địa phương tại cụm điểm đã chọn; xác nhận dịch vụ trước.",
                          "Ưu tiên chiều sâu trải nghiệm, có thể giảm số hoạt động bổ sung."),
            "PREMIUM":("Giữ các điểm bắt buộc, xem xét giảm hoạt động tùy chọn để có thời gian nghỉ và dự phòng.",
                       "Nhịp tour thoải mái hơn có thể cần thay đổi dịch vụ hoặc chi phí."),
            "WEATHER_SAFE":("Giữ lịch linh hoạt và xác nhận dự báo từng ngày trước khi phân bổ hoạt động.",
                            "Tăng tính linh hoạt nhưng có thể phải bỏ hoạt động tùy chọn."),
            "ADAPTIVE_PACE":("Xác nhận nhịp tham quan và điều kiện tiếp cận với đoàn trước khi phân bổ hoạt động.",
                             "Có thể cần giảm hoạt động tùy chọn hoặc kéo dài thời gian tại điểm."),
        }
        for code,reason,base in styles:
            score=base
            if profile=="india" and code in ("EXPERIENCE","PREMIUM"): score+=0.05
            if profile=="korea" and code in ("EXPERIENCE","WEATHER_SAFE"): score+=0.04
            if profile=="europe" and code in ("EXPERIENCE","PREMIUM"): score+=0.04
            if requested >= 4 and code in ("PREMIUM","WEATHER_SAFE"): score+=0.02
            score=min(score,0.99)
            daily_plan=[]
            for i, day in enumerate(days):
                role,heading,instruction=day_roles[i]
                anchors=[p["name"] for p in day.get("places",[]) if p.get("name")]
                heading=heading.replace(f"Ngày {i+1}",f"Ngày {day['day']}",1)
                daily_plan.append({"day":day["day"],"role":role,"title":heading,"anchors":anchors,"instruction":instruction,
                                   "guest_checks":[r["task"] for r in requirements],
                                   "schedule_status":"NEEDS_CONFIRMATION" if requirements else "PROPOSAL"})
                daily_plan[-1]["design_instruction"]=design_policies[code][0]
                daily_plan[-1]["instruction"] += " "+design_policies[code][0]
                if code=="ADAPTIVE_PACE":
                    daily_plan[-1]["instruction"] += " Bố trí nghỉ xen kẽ, không thêm điểm khi chưa xác nhận thời lượng và khả năng tiếp cận; giữ các điểm khách yêu cầu."
                    daily_plan[-1]["rest_breaks"]="PROPOSED_TIMES_NOT_SET"
                # Apply weather flexibility to adaptive pace too; a weather
                # concern must not erase a stated accessibility requirement.
                if day["day"] in affected and code in {"WEATHER_SAFE","ADAPTIVE_PACE"}:
                    daily_plan[-1]["instruction"] += " Xác nhận phương án thay thế phù hợp với dự báo ngày này và các nhu cầu của đoàn; chưa chốt dịch vụ."
                    daily_plan[-1]["schedule_status"]="NEEDS_CONFIRMATION"
                    daily_plan[-1]["weather_adjustment_required"]=True
                else:
                    daily_plan[-1]["weather_adjustment_required"]=False
                stated = events(day.get("text")) if day.get("day_assignment") == "SUPPLIED" else []
                if stated:
                    daily_plan[-1].update(activities=[{**event, "order": index, "label": " ".join(event["text"].split())}
                                                      for index, event in enumerate(stated, 1)],
                                          time_budget=source_schedule_budget(stated), conditional_alternative=None,
                                          schedule_status="NEEDS_CONFIRMATION")
                else:
                    daily_plan[-1].update(self._proposal_day_timing(
                        anchors, routes_by_day.get(day["day"], {}), code,
                        preceding_anchors=daily_plan[-2]["anchors"] if i else None,
                        weather_known=day["day"] in weather_known_days and not official,
                        risky=day["day"] in affected or official,
                    ))
            day_totals = [row["time_budget"].get("total_estimated_minutes") for row in daily_plan]
            candidates.append({
                "style":code,"score":round(score,2),"reason":reason,
                "tradeoff":design_policies[code][1],
                "comparison_checks":["Thời lượng từng chặng và điểm tham quan",
                    "Chi phí dịch vụ và khả năng đổi/hủy",
                    "Giờ hoạt động và điều kiện tiếp cận",
                    "Các điểm bắt buộc và nhu cầu thực tế của đoàn"],
                "days":count,"places": [p["name"] for p in unique],"daily_plan":daily_plan,
                "total_estimated_minutes": sum(day_totals) if day_totals and all(t is not None for t in day_totals) else None,
                "source":"HDVIA deterministic tour optimizer","status":"PROPOSAL",
                "integrity_note":"Không tự bịa điểm tham quan; điểm cụ thể cần lấy từ Knowledge Core/nguồn đã xác thực."
            })
        # Hard constraints outrank style scores. The scores remain legacy
        # proposal preferences, not measurements of cost, time or safety.
        for candidate in candidates:
            style=candidate["style"]
            checks=[]
            if need_adaptive and style!="ADAPTIVE_PACE":
                checks.append("EXPLICIT_PACE_OR_ACCESS_NEEDS")
            if affected and style not in {"WEATHER_SAFE","ADAPTIVE_PACE"}:
                checks.append("WEATHER_FLEXIBILITY_NEEDED")
            candidate["constraint_review"]={"unaddressed_design_constraints":checks,
                "weather_review_required":bool(affected or unknown_weather or official),
                "cost_verified":False,"duration_verified":False,"safety_confirmed":False}
        eligible=[x for x in candidates if not x["constraint_review"]["unaddressed_design_constraints"]]
        selected=max(eligible,key=lambda x:x["score"]) if eligible and not official else None
        reason=(selected["reason"] if selected else
                "Có cảnh báo chính thức; chưa chọn phương án, cần đối chiếu hướng dẫn và điều kiện thực tế." if official else
                "Chưa có phương án đáp ứng các điều kiện thiết kế.")
        if selected and affected:
            reason+=" Cần điều chỉnh ngày có rủi ro dự báo; chưa xác nhận điểm thay thế."
        return {"status":"REVIEW_REQUIRED" if requirements or affected or (weather_impact is not None and unknown_weather) or official or not selected else "READY",
                "requested_days":requested,"profile":profile,"guest_requirements":requirements,
                "profile_label":self._profile_label(profile),"candidates":candidates,
                "selected":selected["style"] if selected else "NONE","selection_reason":reason,
                "comparison":{"basis":"DESIGN_CONSTRAINTS_BEFORE_STYLE_SCORE",
                    "weather_risk_days":sorted(affected),"weather_incomplete":unknown_weather,
                    "official_alert_hold":official,"confirmed_feasible":False,
                    "cost_verified":False,"duration_verified":False,"safety_confirmed":False}}

    @staticmethod
    def explicit_guest_requirements(raw):
        """Extract stated needs only; never infer mobility or health from age or nationality."""
        text = unicodedata.normalize("NFC", str(raw or "")).casefold()
        rules = (
            ("OLDER_GROUP", r"\b(?:đoàn|nhóm|khách|người)\s+(?:khách\s+)?(?:cao tuổi|lớn tuổi)\b", "Xác nhận nhu cầu và nhịp tham quan thực tế của từng khách, không mặc định hạn chế theo tuổi."),
            ("GENTLE_PACE", r"\b(?:nhịp (?:tour |tham quan )?chậm|đi bộ ít|ít đi bộ|hạn chế đi bộ|không đi bộ nhiều|nghỉ nhiều|nhiều thời gian nghỉ)\b", "Ưu tiên các cụm điểm gần nhau, bố trí thời gian nghỉ và xác nhận quãng đi bộ."),
            ("WHEELCHAIR_ACCESS", r"\b(?:cần|dùng|sử dụng|có khách dùng|có khách sử dụng)\s+xe lăn\b", "Xác nhận lối vào, mặt đường, bậc cấp, nhà vệ sinh và phương tiện phù hợp trực tiếp với nơi phục vụ."),
        )
        requirements = []
        for code, pattern, task in rules:
            match = re.search(pattern, text)
            if match:
                # Avoid turning explicit negation into a requirement.
                prefix = text[max(0, match.start()-24):match.start()]
                if re.search(r"\b(?:không|chưa|không có)\s+$", prefix):
                    continue
                requirements.append({"code": code, "source_phrase": match.group(0),
                                     "status": "NEEDS_CONFIRMATION", "task": task})
        return requirements

    def build_pre_tour_brief(self, title, raw, days, places, weather_impact, risks, validation, profile="general"):
        """Prepare a guide-facing brief from already computed journey facts."""
        high=[f for f in validation if f.get("severity")=="HIGH"]
        medium=[f for f in validation if f.get("severity")=="MEDIUM"]
        requirements=self.explicit_guest_requirements(raw)
        return {
            "status":"REVIEW_REQUIRED" if high or requirements else "READY",
            "guest_requirements":requirements,
            "title":title or "HDVIA Tour",
            "guest_profile":profile,
            "guest_profile_label":self._profile_label(profile),
            "trip_days":max([int(d.get("day",0)) for d in days] or [0]),
            "destinations":[p.get("name") for p in places],
            "daily_checklist":[
                {"day":d.get("day"),"check":["Thời tiết","Di chuyển","Vé/giờ hoạt động","Ăn uống","Nhu cầu đặc biệt","Plan B/C"] + [r["task"] for r in requirements]}
                for d in days
            ],
            "weather_watch":weather_impact,
            "risk_watch":risks,
            "validation_high":high,
            "validation_medium":medium,
            "guide_actions":[
                "Xác nhận điểm đón và thời gian tập trung.",
                "Kiểm tra dữ liệu LIVE trước giờ khởi hành nếu nhà cung cấp hỗ trợ.",
                "Không coi dữ liệu ESTIMATE là dữ liệu LIVE.",
                "Xác nhận các điểm mơ hồ trước khi chốt lịch trình."
            ],
            "source":"HDVIA Journey Intelligence",
        }

    def build_tour_quality(self, result):
        """Post-plan quality score; intentionally separate from the existing journey quality score."""
        checks=[]
        days=result.get("days") or []
        checks.append(("day_coverage", bool(days), "Có cấu trúc ngày."))
        checks.append(("destination_coverage", bool(result.get("places")), "Có điểm đến được nhận diện."))
        impacts = result.get("weather_impact") or []
        if result.get("start_date"):
            available = {row["day"] for row in impacts if row.get("forecast_status") == "AVAILABLE"}
            weather_covered = bool(days) and all(row["day"] in available for row in days)
            weather_message = "Đủ chỉ số thời tiết đúng ngày và từng điểm trong lịch."
        else:
            forecasts = [(result.get("weather") or {}).get(p["name"], []) for p in result.get("places", [])]
            weather_covered = bool(forecasts) and all(len(rows) == FORECAST_DAYS and
                all(complete_planning_metrics(row) for row in rows) for rows in forecasts)
            weather_message = "Đủ chỉ số dự báo 7 ngày để tham khảo."
        checks.append(("weather_coverage", weather_covered, weather_message))
        checks.append(("plan_b_coverage", len(result.get("plan_b",[]))>=len(days), "Mỗi ngày có phương án dự phòng."))
        checks.append(("decision_trace", bool(result.get("decision_trace")), "Khuyến nghị có dấu vết quyết định."))
        checks.append(("trust_boundary", result.get("feasibility",{}).get("traffic")!="LIVE", "Không gắn nhãn LIVE cho tín hiệu chưa được cung cấp."))
        passed=sum(1 for _,ok,_ in checks if ok)
        return {"score":round(passed/len(checks)*100),"checks":[{"id":i,"passed":ok,"message":msg} for i,ok,msg in checks],"status":"PASS" if passed==len(checks) else "REVIEW"}

    def analyze(self,title,raw,start_date=None):
        supplied=supplied_tour(raw)
        from provider_budget import provider_budget, remaining
        if supplied and remaining() is not None:
            # Reserve time for the actual route, forecasts and safety analysis.
            # Only bound optional geocoding, never override host rate limits.
            with provider_budget(1.5):
                days=self.parse_days(raw)
        else:
            days=self.parse_days(raw)
        departure=self._parse_start_date(start_date or resolve_departure(raw))
        start_date=departure.isoformat() if departure else None
        requested_days=max(self.infer_trip_length(raw,days), len(days))
        if supplied:
            for d in days:
                d['supplied_schedule']=True
        places=[]; seen=set()
        for d in days:
            for p in d["places"]:
                if p.get("display_only") or p.get("coordinate_scope")=="AREA_ONLY":
                    p.update(lat=None,lon=None,route_ready=False,resolution_status="UNRESOLVED")
                if not p.get("entity_id") and p.get("resolution_status") not in {"UNRESOLVED","AMBIGUOUS"}:
                    recognized = recognize(p["name"])
                    exact = [e for e in recognized["entities"] if e.get("is_geographic")
                             and normalize(e.get("name")) == normalize(p["name"])
                             and e.get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"]
                    if len(exact) == 1 and not recognized["ambiguities"]:
                        p["entity_id"] = exact[0]["entity_id"]
                if p["name"] not in seen:
                    places.append(p); seen.add(p["name"])
        # Exact endpoint IDs belong on the source-backed legs produced below.
        operations=review_schedule(raw, days, start_date, route_provider=OPEN_API_ADAPTER.route)
        weather={}; weather_provider_status={}; risk_map={}; risks=[]
        geocode_provider_status={}
        route_provider_status={}
        supplied_segments = {day["day"]: day["transfer_segments"] for day in operations.get("days", [])}
        operation_days={day["day"]:day for day in operations.get("days",[])}
        # Weather is an external call. Run independent locations concurrently so a multi-stop
        # itinerary does not exceed a serverless request timeout merely because calls are serial.
        def fetch_weather(p):
            try:
                raw=self.weather_provider(p)
                state="LIVE"
                if isinstance(raw, dict):
                    state=str((raw.get("freshness") or {}).get("state") or "LIVE").upper()
                    raw=(raw.get("data") or raw.get("weather") or raw.get("forecast")) if raw.get("ok") is True else None
                if state not in {"LIVE", "CACHE"}:
                    raw = None
                payload = self._normalize_weather(raw)
                valid = [row for row in payload if has_forecast_values(row)]
                if not valid:
                    state="ERROR"
                elif all(row.get("provider_state")=="CACHE" for row in valid):
                    state="CACHE"
                return p["name"], payload, state
            except Exception:
                return p["name"], self._fallback_weather(), "ERROR"
        # Avoid requesting unrelated current weather for an undated/future tour.
        today=datetime.now(LOCAL).date()
        first=self._parse_start_date(start_date)
        weather_targets=[p for p in places if p.get("coordinate_scope")!="AREA_ONLY" and not p.get("display_only")]
        if operations or (first and self.weather_provider == self._open_meteo):
            eligible_names={p["name"] for d in days if first and today <= first+timedelta(days=d["day"]-1) < today+timedelta(days=FORECAST_DAYS) for p in d["places"]}
            weather_targets=[p for p in weather_targets if p["name"] in eligible_names]
        if weather_targets:
            with ThreadPoolExecutor(max_workers=min(4, len(weather_targets))) as pool:
                futures = {submit_with_budget(pool, fetch_weather, p): p["name"] for p in weather_targets}
                for fut in as_completed(futures):
                    try:
                        name, w, state = fut.result()
                    except TimeoutError:
                        # A queued task can exhaust the budget before fetch_weather runs.
                        # Keep other stops and the reviewed alert check without retrying.
                        name, w, state = futures[fut], self._fallback_weather(), "ERROR"
                    weather[name] = w
                    weather_provider_status[name] = state
        weather_for_visits = scoped_tour_weather(weather, days, start_date)
        if operations:
            weather=weather_for_visits
        from official_hazard_alerts import active_alerts, apply_to_risk, read_reviewed_snapshot
        alert_snapshot = read_reviewed_snapshot()
        alert_now = datetime.now(timezone.utc)
        for p in places:
            name = p["name"]
            if not operations and name not in weather:
                weather[name] = self._fallback_weather()
            w = (weather_for_visits if first or operations else weather).get(name, [])
            if not w:
                weather_provider_status[name] = "ERROR" if name in weather_provider_status else "NOT_REQUESTED"
            r=self.risk(w)
            from historical_hazard_review import historical_context
            # Use only the requested itinerary dates and actual provider result;
            # do not silently use historical context as official warning.
            if weather_provider_status.get(p["name"]) in {"LIVE","CACHE"}:
                history=historical_context(p,w,today=today)
                if history["messages"]:
                    r["historical_context"]=history
                    if history["matched_comparable_window"]:
                        r["reason"] += " "+history["messages"][0]
                        r["action"] += " Kiểm tra cảnh báo chính thức và tình trạng tuyến trước khi quyết định."
                        # Keep historical comparison separate from ordinary
                        # weather risk levels; it is not a calibrated threshold.
            alert_dates=([str(first+timedelta(days=d["day"]-1)) for d in days
                          if any(point["name"]==p["name"] for point in d["places"])]
                         if first else ([] if operations else None))
            r=apply_to_risk(r,active_alerts(p,dates=alert_dates,snapshot=alert_snapshot,now=alert_now))
            risk_map[p["name"]]=r
            if r["level"] in ("HIGH","MEDIUM") or (r.get("historical_context") or {}).get("matched_comparable_window"):
                risks.append({"place":p["name"],**r})
        route=[]
        journey_minutes=0
        for d, route_points, interday_transfer_from, transfer_unknown in self._route_day_points(days):
            # Record coordinate readiness separately from route/weather so a geocoding
            # failure is visible without inventing coordinates or requesting an invalid route.
            for p in route_points:
                if p.get("lat") is not None and p.get("lon") is not None:
                    geocode_provider_status.setdefault(p["name"], {
                        "state": "RESOLVED",
                        "provider": p.get("source") or "hdvia-place-resolution",
                        "error": None,
                    })
                else:
                    geocode_provider_status.setdefault(p["name"], {
                        "state": "ERROR",
                        "provider": "geocoding",
                        "error": "Không xác định được tọa độ.",
                    })
            route_ready=not supplied and not transfer_unknown and all(_coord(p) is not None for p in route_points)
            dist=(sum(haversine_km(route_points[i],route_points[i+1])
                     for i in range(len(route_points)-1)) if route_ready else (0 if len(route_points)<=1 else None))
            live_route=None
            route_geometry=None
            route_state="NOT_REQUESTED"
            if route_ready and len(route_points)>1:
                coords=";".join(f'{p["lon"]},{p["lat"]}' for p in route_points)
                try:
                    live=OPEN_API_ADAPTER.route(coords)
                except (OSError, TimeoutError, ValueError):
                    live=None
                if not isinstance(live, dict):
                    live={"ok": False, "freshness": {"state": "ERROR"}}
                route_state=str((live.get("freshness") or {}).get("state") or ("LIVE" if live.get("ok") else "ERROR")).upper()
                route_provider_status[d["day"]]={
                    "state":route_state,
                    "provider":live.get("provider","osrm"),
                    "error":live.get("error") if not live.get("ok") else None
                }
                if live.get("ok"):
                    payload=live.get("data")
                    rr=payload.get("routes") if isinstance(payload,dict) else None
                    candidate=rr[0] if isinstance(rr,list) and rr else None
                    if (isinstance(candidate,dict)
                            and all(isinstance(candidate.get(k),(int,float))
                                    and not isinstance(candidate[k],bool)
                                    and math.isfinite(candidate[k]) and candidate[k]>=0
                                    for k in ("distance","duration"))
                            and route_state in {"LIVE","CACHE"}):
                        geometry = valid_leg_geometry(candidate.get("geometry"))
                        # A valid line for different endpoints contradicts the
                        # whole receipt. A missing/invalid line still leaves
                        # the existing degraded scalar-only provider mode.
                        if geometry is not None and not geometry_matches_endpoints(geometry, route_points[0], route_points[-1]):
                            route_state="ERROR"
                            route_provider_status[d["day"]].update(state="ERROR", error="Hình học tuyến không khớp điểm đầu và cuối yêu cầu.")
                        else:
                            live_route=candidate
                            route_geometry=geometry
                    else:
                        route_state="ERROR"
                        route_provider_status[d["day"]].update(state="ERROR",error="Dữ liệu định tuyến không hợp lệ.")
            elif route_ready:
                route_provider_status[d["day"]]={"state":"NOT_REQUESTED","provider":"osrm","error":None}
            elif supplied:
                route_provider_status[d["day"]] = _supplied_road_status(supplied_segments.get(d["day"], []))
            elif transfer_unknown:
                route_provider_status[d["day"]]={"state":"NOT_REQUESTED","provider":"osrm","error":"Cần xác nhận phương tiện của chặng trước khi định tuyến."}
            else:
                route_provider_status[d["day"]]={"state":"ERROR","provider":"osrm","error":"Thiếu tọa độ cho chặng đường."}
            drive_minutes=(round(float(live_route.get("duration",0))/60) if live_route else (round((dist/45.0)*60) if dist is not None and dist > 0 else (0 if len(route_points) <= 1 else None)))
            live_distance_km=(round(float(live_route.get("distance",0))/1000,1) if live_route else (dist if dist is not None and dist > 0 else (0 if len(route_points) <= 1 else None)))
            if (transfer_unknown and len(route_points) <= 1) or not route_points or not route_ready:
                live_distance_km = drive_minutes = None
            buffer_minutes=round(drive_minutes*0.20) if drive_minutes else None
            journey_minutes += (drive_minutes or 0) + (buffer_minutes or 0)
            route.append({"day":d["day"],"text":d["text"],
                          "places":[p["name"] for p in d["places"]],
                          "stops":d.get("stops", []),"day_assignment":d.get("day_assignment"),
                          "distance_km":live_distance_km,
                          "interday_transfer_from":interday_transfer_from,
                          "interday_transfer_unknown":transfer_unknown,
                          "routing_source":"segments-required" if supplied else ("unavailable" if live_distance_km is None else (("osrm-cache" if route_state=="CACHE" else "osrm-live") if live_route else "hdvia-haversine-estimate")),
                          "routing_confidence":"UNKNOWN" if live_distance_km is None else (route_state if live_route else "ESTIMATE"),
                          "traffic_status":"LIVE_TRAFFIC_NOT_AVAILABLE" if not live_route else "TRAFFIC_NOT_SEPARATELY_SOURCED",
                          "route_geometry": route_geometry,
                          "route_geometry_status": (
                              ("CACHE_OSRM_GEOJSON" if route_state=="CACHE" else "LIVE_OSRM_GEOJSON") if route_geometry is not None
                              else ("GEOMETRY_UNAVAILABLE" if live_route or live_distance_km is None else "ESTIMATE_ONLY")
                          ),
                          "estimated_drive_minutes":drive_minutes,
                          "recommended_buffer_minutes":buffer_minutes,
                          "time_windows":d.get("time_windows",[]),
                          "activities":d.get("activities",[])})
        rec=["Kiểm tra lại thứ tự điểm và dành thời gian dự phòng khi di chuyển."] if places else [
            "Chưa nhận diện được địa điểm; hãy nhập tên điểm rõ hơn."
        ]
        if risks:
            rec.append("Ưu tiên các điểm MEDIUM/HIGH và chuẩn bị Plan B.")
        elif risk_map and all(row["level"] == "LOW" for row in risk_map.values()):
            rec.append("Các chỉ số dự báo hiện có dưới ngưỡng lưu ý. Kiểm tra điều kiện thực tế trước khi khởi hành.")
        elif risk_map:
            rec.append("Cần kiểm tra dự báo còn thiếu trước khi quyết định giữ lịch trình.")
        if any((x.get("estimated_drive_minutes") or 0)>240 for x in route):
            rec.append("Có ngày có thời gian di chuyển ước tính trên 4 giờ; nên rà lại nhịp tour và điểm nghỉ.")
        calendar_weather=self._calendarized_weather(weather,start_date,days)
        if operations and not start_date:
            calendar_weather={p["name"]:{d["day"]:None for d in days} for p in places}
        briefing=[]; plan_b=[]; weather_impact=[]
        for d in days:
            day_places=d["places"]
            if day_places:
                alert_date = (first + timedelta(days=d["day"]-1)).isoformat() if first else None
                day_alerts = ([active_alerts(p,dates=[alert_date],snapshot=alert_snapshot,now=alert_now)
                               for p in day_places if (risk_map.get(p["name"]) or {}).get("official_alerts")]
                              if alert_date else [])
                official = [alert for row in day_alerts for alert in row["alerts"]]
                official_messages = [message for row in day_alerts for message in row["messages"]]
                # Destination risk is a 7-day watchlist; day impact must use only
                # the forecast that belongs to this journey day.
                day_forecasts={p["name"]:self._forecast_for_day(p["name"],d["day"],weather,calendar_weather) for p in day_places}
                values = [row for rows in day_forecasts.values() for row in rows if has_forecast_values(row)]
                maxima = {key: max((value for row in values if (value := planning_metric(row, key)) is not None), default=None)
                          for key in ("rain", "wind", "tmax")}
                day_risks = {name: self.risk(rows) for name, rows in day_forecasts.items()}
                levels = {name: risk["level"] for name, risk in day_risks.items()}
                impact = max(levels.values(), key=("LOW", "UNKNOWN", "MEDIUM", "HIGH").index)
                affected = [name for name, level in levels.items() if level in {"MEDIUM", "HIGH"}]
                action = {
                    "HIGH": "Ưu tiên hoạt động trong nhà và xác nhận điều kiện tại điểm trước khi đổi lịch.",
                    "MEDIUM": "Theo dõi sát và chừa thời gian dự phòng. Chuẩn bị phương án thay thế.",
                    "LOW": "Các chỉ số dự báo dưới ngưỡng lưu ý. Tiếp tục theo dõi điều kiện tại từng điểm.",
                    "UNKNOWN": "Cần bổ sung dự báo trước khi đánh giá rủi ro cho cả ngày.",
                }[impact]
                observed_dates = {
                    name: {row["date"] for row in rows if row.get("date") and has_forecast_values(row)}
                    for name, rows in day_forecasts.items()
                }
                forecast_dates = sorted(set().union(*observed_dates.values()))
                forecast_missing_places = [name for name, dates in observed_dates.items() if not dates]
                incomplete_metric_places = [name for name, rows in day_forecasts.items()
                                            if not rows or not all(complete_planning_metrics(row) for row in rows)]
                forecast_status = ("UNKNOWN" if not forecast_dates else
                                   "PARTIAL" if incomplete_metric_places else "AVAILABLE")
                forecast_updated_at = min((row["fetched_at"] for row in values
                                           if isinstance(row.get("fetched_at"), str)), default=None)
                if official:
                    impact = "HIGH"
                    action = "Ưu tiên hướng dẫn trong cảnh báo chính thức; xác nhận việc hoãn hoặc đổi tuyến trước khi đi."
                    affected = list(dict.fromkeys([*affected, *(alert["place"] for alert in official)]))
                if forecast_missing_places:
                    action += " Chưa có dự báo cho: " + ", ".join(forecast_missing_places) + "."
                incomplete_only=[name for name in incomplete_metric_places if name not in forecast_missing_places]
                if incomplete_only:
                    action += " Thiếu chỉ số thời tiết tại: " + ", ".join(incomplete_only) + "."
                point_risk_evidence=[]
                for point in day_places:
                    name=point["name"]
                    exact_rows=[row for row in day_forecasts.get(name, []) if alert_date and row.get("date")==alert_date]
                    point_evidence=forecast_risk_evidence(exact_rows)
                    bulletin_ids=[a["bulletin_id"] for a in official if a.get("entity_id")==point.get("entity_id")
                                  and point.get("entity_id")]
                    point_risk_evidence.append({"name":name,"entity_id":point.get("entity_id"),"date":alert_date,
                        "level":"HIGH" if bulletin_ids else point_evidence["level"],
                        "incomplete":point_evidence["incomplete"],"signals":point_evidence["signals"],
                        "missing":point_evidence["missing"],"official_bulletin_ids":bulletin_ids,
                        "safety_clearance":False})
                from journey_hourly_weather import activity_hourly_review
                hourly_reviews=activity_hourly_review(operation_days.get(d["day"]),day_places,day_forecasts,alert_date,now=alert_now)
                hourly_affected=[r["name"] for r in hourly_reviews if r["level"] in {"MEDIUM","HIGH"}]
                if hourly_affected and not official:
                    # Hourly positives may escalate a day but never downgrade daily or official signals.
                    new_level=max([impact,*[r["level"] for r in hourly_reviews]],key=("LOW","UNKNOWN","MEDIUM","HIGH").index)
                    if new_level!=impact:
                        impact=new_level
                        action="Chỉ báo theo giờ làm tăng mức cần lưu ý; kiểm tra điều kiện thực tế. Nhận định riêng theo ngày: "+action
                    affected=list(dict.fromkeys([*affected,*hourly_affected]))
                transfer_review=transfer_endpoint_review(supplied_segments.get(d["day"],[]),point_risk_evidence,alert_date,official_alerts=official)
                weather_impact.append({"day":d["day"],"level":impact,"max_rain_probability":maxima["rain"],"max_wind_kmh":maxima["wind"],
                    "max_temperature_c": maxima["tmax"], "forecast_status": forecast_status,
                    "forecast_updated_at": forecast_updated_at,
                    "affected_places":affected,"forecast_dates":forecast_dates,"forecast_missing_places":forecast_missing_places,
                    "incomplete_metric_places":incomplete_metric_places,
                    "forecast_basis":"calendar_date" if calendar_weather else "forecast_slot","action":action,
                    "official_alerts":official,"official_messages":official_messages,
                    "point_risk_evidence":point_risk_evidence,"transfer_weather_review":transfer_review,
                    **({"hourly_activity_reviews":hourly_reviews} if hourly_reviews else {})})
                briefing.append({"day":d["day"],"title":f"Ngày {d['day']} — {day_places[0]['name']}",
                    "talking_points":[f"Giới thiệu bối cảnh và điểm nổi bật của {p['name']}." for p in day_places[:3]],
                    "hdv_check":"Kiểm tra thời tiết, thời gian di chuyển và nhu cầu khách trước khi khởi hành."})
                if official:
                    plan_b.append({"day":d["day"],"trigger":"Cảnh báo thiên tai chính thức",
                        "action":"Tuân thủ hướng dẫn chính thức. Hoãn hoặc đổi tuyến tránh khu vực được cảnh báo sau khi xác nhận với điều hành.",
                        "plan_c":"Dừng chặng nếu chưa xác nhận được tuyến thay thế phù hợp với hướng dẫn chính thức.",
                        "official_alerts":official})
                elif impact in {"MEDIUM", "HIGH"}:
                    plan_b.append({"day":d["day"],"trigger":f"Rủi ro theo dự báo ngày này tại {', '.join(affected)}",
                        "forecast_level": impact, "forecast_dates": forecast_dates,
                        "action":"Xác nhận điều kiện thực tế. Thống nhất với điều hành việc rút ngắn hoặc thay hoạt động ngoài trời.",
                        "plan_c":"Nếu điều kiện xấu kéo dài, xác nhận dịch vụ và tuyến trước khi chuyển sang phương án thay thế."})
                    if supplied and forecast_status == "AVAILABLE":
                        _scheduled_weather_backup(operations, plan_b[-1], affected)
                    if hourly_affected:
                        plan_b[-1]["action"] += (" Đối chiếu lại dự báo theo giờ tại " + ", ".join(dict.fromkeys(hourly_affected))
                            + " trước khi thực hiện khung giờ dự kiến; chỉ đổi hoạt động sau khi điều hành xác nhận dịch vụ và tuyến.")

                elif impact=="UNKNOWN":
                    plan_b.append(incomplete_forecast_plan(d["day"]))
                else:
                    plan_b.append({"day":d["day"],"trigger":"Các chỉ số dự báo ngày này dưới ngưỡng lưu ý.",
                        "action":"Giữ lịch trình chính; vẫn theo dõi điều kiện thực tế trước giờ khởi hành.",
                        "plan_c":"Nếu điều kiện thay đổi, giữ tuyến và thay điểm theo cùng nhóm trải nghiệm."})

        if not supplied:
            self.propose_catalog_visits(route)
            # Alternatives are candidates for the guide to check, never an
            # assertion of safety or availability. Official/unknown/high risk
            # keeps the existing hold/verification advice authoritative.
            impact_by_day = {row["day"]: row for row in weather_impact}
            route_by_day = {row["day"]: row for row in route}
            for plan in plan_b:
                impact = impact_by_day.get(plan["day"], {})
                alt = route_by_day.get(plan["day"], {}).get("proposed_alternative")
                if (alt and impact.get("level") in {"LOW", "MEDIUM"}
                        and not plan.get("official_alerts") and not impact.get("official_alerts")):
                    plan["action"] += (
                        f" Ứng viên thay thế: {alt['name']} ({alt['anchor']}). "
                        "Chỉ chọn sau khi xác nhận thời tiết tại điểm, đường đi, giờ mở cửa và nhu cầu của đoàn."
                    )
                elif alt:
                    plan["action"] += " Chưa đề xuất đổi điểm cụ thể khi điều kiện an toàn chưa được xác nhận."

        journey_memory={
            "context_key": re.sub(r"[^a-z0-9]+","-",(title or "journey").lower()).strip("-")[:80] or "journey",
            "summary": (f"{len(days)} ngày, {len(places)} điểm đã nhận diện; cần xác nhận từng chặng di chuyển." if supplied else (f"{len(days)} ngày/chặng, {len(places)} điểm; chưa đủ dữ liệu để tính tổng thời gian di chuyển." if any(x.get("estimated_drive_minutes") is None for x in route) else f"{len(days)} ngày/chặng, {len(places)} điểm, khoảng {round(journey_minutes/60,1)} giờ di chuyển + buffer ước tính.")),
            "days": [x["day"] for x in route],
            "places": [p["name"] for p in places],
        }
        weather_available = len(weather_impact) == len(days) and all(
            row["forecast_status"] == "AVAILABLE" for row in weather_impact)
        confidence=("HIGH" if places and weather_available and all(weather_provider_status.get(p["name"]) in {"LIVE","CACHE"}
                    for p in places) else ("MEDIUM" if places else "LOW"))
        # 1.7.5 quality layer: expose deterministic checks that help an HDV
        # catch incomplete itineraries before leaving for a tour.
        quality_flags=[]
        if not days:
            quality_flags.append({"code":"NO_DAYS","severity":"HIGH","message":"Chưa có ngày trong lịch trình."})
        if places and any(not d["places"] for d in days):
            quality_flags.append({"code":"MISSING_PLACE","severity":"MEDIUM","message":"Có ngày chưa nhận diện được điểm đến."})
        if requested_days > MAX_JOURNEY_DAYS:
            quality_flags.append({"code":"TOO_MANY_DAYS","severity":"MEDIUM","message":f"Yêu cầu {requested_days} ngày vượt giới hạn phân tích {MAX_JOURNEY_DAYS} ngày. Bản gốc vẫn được giữ lại."})
        validation_flags=self.validate_journey(days, places, start_date=start_date)
        validation_flags.extend(flag for flag in quality_flags if flag["code"]=="TOO_MANY_DAYS")
        validation_flags.extend(operations.get("issues", []))
        for flag in validation_flags:
            if flag not in quality_flags:
                quality_flags.append(flag)
        raw_resolution=self.resolve_place_mentions(raw)
        ambiguous = {a["mention"]:a for a in raw_resolution["ambiguous"]}
        for day in days:
            for stop in day.get("stops", []):
                ambiguous.update((a["mention"],a) for a in stop.get("ambiguities", []))
        raw_resolution["ambiguous"] = list(ambiguous.values())
        pending_clarification=[]
        for amb in raw_resolution.get("ambiguous",[]):
            pending_clarification.append({"type":"AMBIGUOUS_DESTINATION","mention":amb["mention"],"candidates":amb["candidates"],"message":amb["action"]})
        if pending_clarification:
            validation_flags.append({"code":"AMBIGUOUS_DESTINATION","severity":"HIGH","message":"Có địa danh chưa đủ thông tin để xác định chính xác; HDV cần chọn điểm trước khi tối ưu tuyến."})
            quality_flags.append({"code":"AMBIGUOUS_DESTINATION","severity":"HIGH","message":"Không tự đoán địa điểm mơ hồ."})
        if not supplied and any(not d.get("activities") for d in route):
            quality_flags.append({"code":"VISIT_PROGRAM_INCOMPLETE","severity":"MEDIUM","message":"Chưa xác nhận hoạt động tham quan cụ thể cho từng ngày."})
        if not supplied and any(not d.get("time_windows") for d in route):
            quality_flags.append({"code":"VISIT_TIMES_UNCONFIRMED","severity":"MEDIUM","message":"Chưa xác nhận khung giờ tham quan và nghỉ ngơi."})
        missing_road_legs = any(v.get("missing_legs") for v in route_provider_status.values())
        if missing_road_legs and confidence == "HIGH":
            confidence = "MEDIUM"
        if missing_road_legs or any(v.get("state") == "ERROR" for v in route_provider_status.values()):
            quality_flags.append({"code":"LIVE_ROUTE_UNAVAILABLE","severity":"MEDIUM","message":"Chưa lấy được tuyến đường bộ thực tế; số liệu ước tính không dùng để chốt giờ."})
        if not weather_available or any(v not in {"LIVE","CACHE"} for v in weather_provider_status.values()):
            quality_flags.append({"code":"FORECAST_UNAVAILABLE","severity":"MEDIUM","message":"Dự báo thời tiết còn thiếu; cần kiểm tra lại trước khi khởi hành."})
        if not start_date:
            quality_flags.append({"code":"DEPARTURE_UNCONFIRMED","severity":"MEDIUM","message":"Chưa xác nhận ngày khởi hành; dự báo hiện tại chỉ dùng tham khảo."})
        for flag in quality_flags:
            if flag not in validation_flags:
                validation_flags.append(flag)
        if not quality_flags:
            quality_flags.append({"code":"OK","severity":"LOW","message":"Các kiểm tra cấu trúc cơ bản đạt; không thay thế xác nhận thực tế."})
        quality={"score":max(0,100-len([x for x in quality_flags if x["severity"]=="HIGH"])*35-len([x for x in quality_flags if x["severity"]=="MEDIUM"])*15),"flags":quality_flags}
        explainability=self.explain_recommendations(route, weather_impact, validation_flags)
        # Explicit decision trace: every recommendation is linked to deterministic evidence.
        decision_trace=[]
        for item in explainability:
            decision_trace.append({"decision":item.get("action"),"reason":item.get("reason"),"evidence":item.get("evidence"),"source":"deterministic_journey_engine"})
        states=[str(v).upper() for v in weather_provider_status.values() if v]
        states += [str(v.get("state") or "").upper() for v in route_provider_status.values()]
        # Geocoding ERROR is a real external-data degradation, but RESOLVED is
        # intentionally not mapped to LIVE because coordinate sources can be cached
        # or learned locally. This keeps the aggregate state honest.
        if any(v.get("state") == "ERROR" for v in geocode_provider_status.values()):
            states.append("ERROR")
        # Disabled providers and exhausted budgets stay NOT_REQUESTED in the
        # per-day trace, but still leave an explicit road requirement unmet.
        if missing_road_legs:
            states.append("ERROR")
        states = set(states).intersection({"LIVE", "CACHE", "ERROR", "MIXED_DEGRADED", "MIXED_CACHE"})
        if not states:
            external_data_state = "UNKNOWN"
        elif states == {"ERROR"}:
            external_data_state = "ERROR"
        elif states.intersection({"ERROR", "MIXED_DEGRADED"}):
            external_data_state = "MIXED_DEGRADED"
        elif states == {"CACHE"}:
            external_data_state = "CACHE"
        elif supplied and states.intersection({"MIXED_CACHE", "CACHE"}):
            external_data_state = "MIXED_CACHE"
        else:
            external_data_state = "LIVE"
        feasibility={"status":"PASS" if not operations and requested_days<=MAX_JOURNEY_DAYS and not any(f.get("severity")=="HIGH" for f in validation_flags) else "REVIEW_REQUIRED",
                     "live_routing_days":sum(1 for x in route if x.get("routing_source")=="osrm-live"),
                     "estimated_routing_days":sum(1 for x in route if x.get("routing_confidence")=="ESTIMATE"),
                     "unknown_routing_days":sum(1 for x in route if x.get("routing_confidence")=="UNKNOWN"),
                     "traffic": "NOT_AVAILABLE_AS_SEPARATE_LIVE_SIGNAL",
                     "opening_hours": "NOT_ASSERTED_UNLESS_PROVIDED_OR_SOURCED"}
        if any(f.get("severity") in {"HIGH","MEDIUM"} for f in quality_flags):
            feasibility["status"]="REVIEW_REQUIRED"
        profile=str(os.getenv("HDVIA_TOURIST_PROFILE", "general")).strip().lower()
        tour_intelligence=({"status":"SUPPLIED_TOUR","requested_days":requested_days,"profile":profile,"candidates":[],"selected":"NONE"} if supplied else self.build_tour_intelligence(title, raw, days, places, profile=profile, weather_impact=weather_impact, route=route))
        if pre_requirements := self.explicit_guest_requirements(raw):
            feasibility["status"]="REVIEW_REQUIRED"
            tour_intelligence["guest_requirements"]=pre_requirements
        if tour_intelligence.get("selected") not in (None, "NONE"):
            decision_trace.append({"decision":tour_intelligence["selected"],"reason":tour_intelligence.get("selection_reason"),"evidence":f"profile={profile}; requested_days={tour_intelligence.get('requested_days')}","source":"HDVIA tour optimizer"})
        pre_tour_brief=self.build_pre_tour_brief(title, raw, days, places, weather_impact, risks, validation_flags, profile=profile)
        pre_tour_brief["guest_pace_review"]=guest_pace_review(pre_tour_brief["guest_requirements"],route,operations)
        pre_tour_brief["guest_accessibility_review"]=guest_accessibility_review(pre_tour_brief["guest_requirements"],route,operations)
        result_preview={"days":route,"places":places,"weather":weather,"weather_impact":weather_impact,"plan_b":plan_b,"decision_trace":decision_trace,"feasibility":feasibility,"start_date":start_date}
        tour_quality=self.build_tour_quality(result_preview)
        if supplied or feasibility["status"] == "REVIEW_REQUIRED":
            pre_tour_brief["status"]="REVIEW_REQUIRED"
            tour_quality["status"]="REVIEW"
            tour_quality["score"]=min(tour_quality["score"], quality["score"])
        return {"engine":"HDVIA Journey Intelligence Engine","version":self.VERSION,
                "title":title,"generated_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
                "itinerary":raw,"days":route,"places":places,"weather":weather,
                "route_stops":[{**p,"day":d["day"]} for d in days for p in d.get("stops",[])],
                "requested_days":requested_days,"day_limit":MAX_JOURNEY_DAYS,
                "start_date_status":"SCHEDULED" if start_date else "NEEDS_CONFIRMATION",
                "risk_map":risk_map,"risks":risks,"recommendations":rec,
                "briefing":briefing,"plan_b":plan_b,"weather_impact":weather_impact,
                "journey_memory":journey_memory,"confidence":confidence,"quality":quality,
                "validation":validation_flags,"place_resolution":raw_resolution,
                "pending_clarification":pending_clarification,"decision_trace":decision_trace,"feasibility":feasibility,"start_date":str(self._parse_start_date(start_date)) if self._parse_start_date(start_date) else None,
                "calendar_weather":calendar_weather,"explainability":explainability,
                "external_data_state":external_data_state,
                "weather_provider_status":weather_provider_status,
                "geocode_provider_status":geocode_provider_status,
                "route_provider_status":route_provider_status,
                "tour_intelligence":tour_intelligence,"pre_tour_brief":pre_tour_brief,"tour_quality":tour_quality,"operations":operations}
