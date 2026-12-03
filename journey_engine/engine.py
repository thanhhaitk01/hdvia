
import math, re, json, unicodedata, urllib.parse, urllib.request, os
from api_adapters import OPEN_API_ADAPTER
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from coverage_registry import resolve_known_place
from entity_resolution import deduplicate_places, canonical_entity_name

PLACE_CACHE = {
    "huế": ("Huế",16.4637,107.5909), "hue": ("Huế",16.4637,107.5909),
    "đà nẵng": ("Đà Nẵng",16.0544,108.2022), "da nang": ("Đà Nẵng",16.0544,108.2022),
    "hội an": ("Hội An",15.8801,108.3380), "hoi an": ("Hội An",15.8801,108.3380),
    "bà nà": ("Bà Nà Hills",15.9977,107.9898), "ba na": ("Bà Nà Hills",15.9977,107.9898),
    "sơn trà": ("Sơn Trà",16.1060,108.2700), "son tra": ("Sơn Trà",16.1060,108.2700),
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

class JourneyIntelligenceEngine:
    VERSION="2.4.2.3"

    PLACE_ALIASES = {
        "ba na hill": "Bà Nà Hills", "ba na hills": "Bà Nà Hills",
        "bana": "Bà Nà Hills", "ba na": "Bà Nà Hills",
        "pho co hoi an": "Hội An", "phố cổ hội an": "Hội An",
        "thanh dia my son": "Mỹ Sơn", "thánh địa mỹ sơn": "Mỹ Sơn",
        "san bay da nang": "Đà Nẵng", "sân bay đà nẵng": "Đà Nẵng",
        "son tra": "Sơn Trà", "sơn trà": "Sơn Trà",
    }

    AMBIGUOUS_PLACES = {
        "linh ung": ["Chùa Linh Ứng Sơn Trà", "Chùa Linh Ứng Bà Nà", "Chùa Linh Ứng Ngũ Hành Sơn"],
        "chua linh ung": ["Chùa Linh Ứng Sơn Trà", "Chùa Linh Ứng Bà Nà", "Chùa Linh Ứng Ngũ Hành Sơn"],
    }

    def __init__(self, weather_provider=None, geocoder=None):
        self.weather_provider=weather_provider or self._open_meteo
        self.geocoder=geocoder or self._open_api_geocoder

    def parse_days(self, raw):
        """Parse both structured and natural Vietnamese day markers.

        Accepted examples include:
        - Ngày 1: Đà Nẵng -> Hội An
        - Ngày 1 Đà Nẵng, Ngày 2 Hội An, Ngày 3 Huế
        - ngày đầu Đà Nẵng; ngày hôm sau Hội An
        The parser preserves free-form text instead of forcing a rigid template.
        """
        raw = (raw or "").replace("\r", "\n").strip()
        if not raw:
            return []
        marker = re.compile(r"(?i)(?:^|[\n;|,])\s*(ngày|day)\s*(\d+)\s*[:\-]?\s*")
        matches=list(marker.finditer(raw))
        days=[]
        if matches:
            for i,m in enumerate(matches):
                end=matches[i+1].start() if i+1<len(matches) else len(raw)
                text=raw[m.end():end].strip(" \n\t,;|-")
                days.append({"day":int(m.group(2)),"text":text})
        else:
            # Natural ordinal day references are handled conservatively.
            ordinal=re.compile(r"(?i)(?:^|[\n;|,])\s*(ngày đầu(?: tiên)?|ngày thứ (\d+)|ngày hôm sau|ngày tiếp theo)\s*[:\-]?\s*")
            om=list(ordinal.finditer(raw))
            if om:
                next_day=1
                for i,m in enumerate(om):
                    token=m.group(1).lower()
                    explicit=m.group(2)
                    day=int(explicit) if explicit else next_day
                    end=om[i+1].start() if i+1<len(om) else len(raw)
                    text=raw[m.end():end].strip(" \n\t,;|-")
                    days.append({"day":day,"text":text})
                    next_day=day+1
        if not days:
            # A duration-only request such as "Phú Quốc 4 ngày 3 đêm" is a valid
            # tour brief, not a one-day itinerary. Create a clearly marked planning
            # skeleton so downstream intelligence can fill/optimize every day.
            duration_match=re.search(r"\b(\d{1,2})\s*(?:ngày|days?)\b", raw.lower())
            duration=int(duration_match.group(1)) if duration_match else 0
            requested_places=self.detect_places(raw)
            if duration>1 and requested_places:
                # A compact brief such as "Đà Nẵng – Hội An – Huế 3 ngày"
                # is a destination sequence, not three copies of the first place.
                ordered=[p["name"] for p in requested_places]
                days=[{"day":i+1,"text":f"{ordered[i % len(ordered)]} — khung kế hoạch ngày {i+1}"}
                      for i in range(min(duration,14))]
            else:
                parts=[p.strip() for p in re.split(r"\n+|[;|]+",raw) if p.strip()]
                days=[{"day":i+1,"text":p} for i,p in enumerate(parts[:14])]
        days=sorted(days, key=lambda d:d["day"])[:14]
        for d in days:
            # Entity-first normalization: aliases such as "Bà Nà", "Ba Na Hills"
            # and "Sun World Bà Nà Hills" resolve to one real point before any
            # weather, route or UI payload is built.
            d["places"]=deduplicate_places(self.detect_places(d["text"]))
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
        for m in re.finditer(r"\b(\d{1,2})(?::(\d{2}))?\s*(?:-|đến|to)\s*(\d{1,2})(?::(\d{2}))?\s*(?:giờ|h)?\b",q):
            found.append({"from":f"{int(m.group(1)):02d}:{int(m.group(2) or 0):02d}","to":f"{int(m.group(3)):02d}:{int(m.group(4) or 0):02d}"})
        return found

    def detect_activities(self, text):
        q=(text or "").lower()
        mapping={
            "sightseeing":["tham quan","tham quan phố cổ","tham quan di tích","ngắm cảnh"],