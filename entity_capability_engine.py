"""HDVIA 2.3 Entity Capability Intelligence.

Determines which data families are meaningful for a resolved entity, which need
live acquisition, and which are not applicable. This prevents the AI from
mistaking an unavailable field for a field that makes no semantic sense.
"""
from __future__ import annotations
from typing import Any, Dict, Iterable, List

VERSION = "2.4.2.3"

PROFILES: Dict[str, Dict[str, Any]] = {
    "ADMINISTRATIVE_AREA": {"applicable":["IDENTITY","ADDRESS","COORDINATES","BOUNDARY","POPULATION","HISTORY","MEDIA","ROUTE","TRAVEL_TIME","CURRENT_STATUS"],"live":["CURRENT_STATUS","ROUTE","TRAVEL_TIME"],"not_applicable":[]},
    "RESERVOIR": {"applicable":["IDENTITY","ADDRESS","COORDINATES","AREA","HYDROLOGY","HISTORY","MEDIA","ROUTE","TRAVEL_TIME","CURRENT_STATUS"],"live":["WEATHER","FORECAST_7D","CURRENT_STATUS","ROUTE","TRAVEL_TIME"],"not_applicable":[]},
    "MOUNTAIN_PEAK": {"applicable":["IDENTITY","ADDRESS","COORDINATES","ELEVATION","GEOGRAPHY","HISTORY","MEDIA","ROUTE","TRAVEL_TIME","CURRENT_STATUS"],"live":["WEATHER","FORECAST_7D","CURRENT_STATUS","ROUTE","TRAVEL_TIME"],"not_applicable":[]},
    "CABLE_CAR": {"applicable":["IDENTITY","ROUTE","STATIONS","OPERATING_HOURS","FARE","MEDIA","CURRENT_STATUS","TRAVEL_TIME"],"live":["CURRENT_STATUS","OPERATING_HOURS","FARE","ROUTE","TRAVEL_TIME"],"not_applicable":[]},
    "TOURISM_COMPLEX": {"applicable":["IDENTITY","ADDRESS","COORDINATES","ATTRACTIONS","HISTORY","MEDIA","ROUTE","TRAVEL_TIME","OPENING_HOURS","CURRENT_STATUS"],"live":["WEATHER","FORECAST_7D","CURRENT_STATUS","OPENING_HOURS","ROUTE","TRAVEL_TIME"],"not_applicable":[]},
    "FOOD": {"applicable":["IDENTITY","ORIGIN","INGREDIENTS","PREPARATION","CULTURE","HISTORY","VARIANTS","MEDIA"],"live":[],"not_applicable":["WEATHER","FORECAST_7D","ROUTE","TRAVEL_TIME"]},
    "HISTORICAL_PERSON": {
        "applicable": ["IDENTITY","BIOGRAPHY","HISTORY","WORKS","RELATIONS","MEDIA"],
        "live": [], "not_applicable": ["WEATHER","FORECAST_7D","COORDINATES","ROUTE","TRAVEL_TIME","CURRENT_STATUS"],
    },
    "PERSON": {
        "applicable": ["IDENTITY","BIOGRAPHY","RELATIONS","MEDIA"],
        "live": [], "not_applicable": ["WEATHER","FORECAST_7D","ROUTE","TRAVEL_TIME"],
    },
    "RELIGIOUS_SITE": {"applicable":["IDENTITY","ADDRESS","COORDINATES","RELIGION_BELIEF","HISTORY","CULTURE","FESTIVAL","MEDIA","ROUTE","TRAVEL_TIME","CURRENT_STATUS"],"live":["WEATHER","FORECAST_7D","CURRENT_STATUS","ROUTE","TRAVEL_TIME"],"not_applicable":[]},
    "HISTORICAL_SITE": {
        "applicable": ["IDENTITY","ADDRESS","COORDINATES","HISTORY","CONSTRUCTION","RESTORATION","MANAGEMENT","MEDIA","ROUTE","TRAVEL_TIME","CURRENT_STATUS"],
        "live": ["WEATHER","FORECAST_7D","CURRENT_STATUS","ROUTE","TRAVEL_TIME"], "not_applicable": [],
    },
    "PLACE": {
        "applicable": ["IDENTITY","ADDRESS","COORDINATES","MEDIA","ROUTE","TRAVEL_TIME","CURRENT_STATUS"],
        "live": ["WEATHER","FORECAST_7D","CURRENT_STATUS","ROUTE","TRAVEL_TIME"], "not_applicable": [],
    },
    "RESTAURANT": {
        "applicable": ["IDENTITY","ADDRESS","COORDINATES","MEDIA","ROUTE","TRAVEL_TIME","OPENING_HOURS","CURRENT_STATUS"],
        "live": ["CURRENT_STATUS","OPENING_HOURS","ROUTE","TRAVEL_TIME"], "not_applicable": [],
    },
    "HOTEL": {
        "applicable": ["IDENTITY","ADDRESS","COORDINATES","MEDIA","ROUTE","TRAVEL_TIME","OPENING_HOURS","CURRENT_STATUS"],
        "live": ["CURRENT_STATUS","OPENING_HOURS","ROUTE","TRAVEL_TIME"], "not_applicable": [],
    },
    "EVENT": {
        "applicable": ["IDENTITY","DATE","LOCATION","PROGRAM","MEDIA","CURRENT_STATUS"],
        "live": ["CURRENT_STATUS","DATE"], "not_applicable": [],
    },
    "UNKNOWN": {"applicable": ["IDENTITY","MEDIA"], "live": [], "not_applicable": []},
}

KEYWORDS = {
    "ADMINISTRATIVE_AREA": ["xã","phường","đặc khu","huyện","quận","thành phố","tp ","tỉnh","thị xã","thị trấn"],
    "RESERVOIR": ["hồ","hồ chứa","reservoir"],
    "MOUNTAIN_PEAK": ["đỉnh","núi","peak","summit"],
    "CABLE_CAR": ["cáp treo","cable car","gondola"],
    "TOURISM_COMPLEX": ["khu du lịch","khu nghỉ dưỡng","quần thể du lịch","sun world","hills"],
    "FOOD": ["mỳ quảng","mì quảng","cao lầu","phở","bún","bánh","cơm"],
    "HISTORICAL_PERSON": ["nguyen du","nguyễn du","danh nhân","nhà thơ","nhân vật lịch sử","nhân vật"],
    "RELIGIOUS_SITE": ["chùa","thiền viện","đền","miếu","đình","nhà thờ","thánh thất","thánh địa","am","điện thờ","phủ thờ","từ đường"],
    "HISTORICAL_SITE": ["đền thờ","den tho","di tích","di tich","lăng","lang","khu di tích","nha tho","nhà thờ","từ đường","tu duong","tháp","tháp bà","chùa","miếu","đình","cung","thành cổ","bảo tàng","tháp cổ"],
    "RESTAURANT": ["nhà hàng","nha hang","restaurant","quán ăn","quan an","quán"],
    "HOTEL": ["khách sạn","khach san","hotel","resort"],
    "EVENT": ["lễ hội","le hoi","festival","sự kiện","su kien","event"],
}

class EntityCapabilityEngine:
    VERSION = VERSION
    def classify(self, entity: str, entity_type: str | None = None, *, description: str = "") -> Dict[str, Any]:
        raw = f"{entity} {description}".lower().strip()
        typ = (entity_type or "").upper().strip()
        if typ not in PROFILES and raw.startswith(("đền thờ ", "den tho ")):
            typ = "HISTORICAL_SITE"
        if typ not in PROFILES:
            # Place/site markers take precedence over person names embedded in the place name.
            ordered = ["ADMINISTRATIVE_AREA","CABLE_CAR","TOURISM_COMPLEX","RESERVOIR","MOUNTAIN_PEAK","FOOD","RELIGIOUS_SITE","HISTORICAL_SITE","RESTAURANT","HOTEL","EVENT","HISTORICAL_PERSON"]
            for candidate in ordered:
                if any(w in raw for w in KEYWORDS[candidate]):
                    typ = candidate; break
        typ = typ if typ in PROFILES else "UNKNOWN"
        p = PROFILES[typ]
        return {"version":self.VERSION,"entity":entity,"entity_type":typ,"profile":p.copy(),
                "data_capabilities": {"applicable":list(p["applicable"]),"live":list(p["live"]),"not_applicable":list(p["not_applicable"])} }

    def plan(self, entity: str, question: str, entity_type: str | None = None, *, description: str = "") -> Dict[str, Any]:
        c=self.classify(entity,entity_type,description=description); q=question.lower(); profile=c["data_capabilities"]
        requested=[]
        mapping={"thời tiết":"WEATHER","weather":"WEATHER","7 ngày":"FORECAST_7D","dự báo":"FORECAST_7D","tọa độ":"COORDINATES","tọa do":"COORDINATES","địa chỉ":"ADDRESS","khoảng cách":"ROUTE","di chuyển":"TRAVEL_TIME","thời gian đi":"TRAVEL_TIME","ở đâu":"ADDRESS","ở đâu":"ADDRESS","nằm ở đâu":"ADDRESS","hình ảnh":"MEDIA","ảnh":"MEDIA","quản lý":"MANAGEMENT","sửa chữa":"RESTORATION","xây dựng":"CONSTRUCTION","lịch sử":"HISTORY","tôn giáo":"RELIGION_BELIEF","tín ngưỡng":"RELIGION_BELIEF","thờ tự":"RELIGION_BELIEF","nghi lễ":"RELIGION_BELIEF","hôm nay":"CURRENT_STATUS","đang mở":"CURRENT_STATUS"}
        for k,v in mapping.items():
            if k in q and v not in requested: requested.append(v)
        if not requested: requested=[x for x in profile["applicable"][:6]]
        statuses={x:("LIVE_REQUIRED" if x in profile["live"] else "NOT_APPLICABLE" if x in profile["not_applicable"] else "AVAILABLE_OR_RESEARCH") for x in requested}
        return {**c,"question":question,"requested_fields":requested,"field_status":statuses,
                "needs_live": [x for x in requested if statuses[x]=="LIVE_REQUIRED"],
                "not_applicable": [x for x in requested if statuses[x]=="NOT_APPLICABLE"],
                "researchable": [x for x in requested if statuses[x]=="AVAILABLE_OR_RESEARCH"]}
