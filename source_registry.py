"""HDVIA BETA 2.1 governed source registry + public tourism source catalog.

Compatibility contract: legacy 6-layer/world-acquisition callers use SOURCES,
get_source(), allowed_for_auto(), registry_snapshot(). New BETA 2.1 brains use
list_sources(), source_keys_for(), and status(). Secrets are never embedded.
"""
from __future__ import annotations
import os
from typing import Any, Dict, List

VERSION = "2.4.2.3"

SOURCES: Dict[str, Dict[str, Any]] = {
    "wikimedia_vi": {"id":"wikimedia_vi","kind":"OPEN_API","base_url":"https://vi.wikipedia.org/w/api.php","policy":"ALLOWED_AUTO","license":"CC BY-SA / Wikimedia project terms","attribution":"Wikimedia / Wikipedia contributors","rate_limit_seconds":1.0,"data_types":["knowledge","entity","image_reference"],"trust":0.92},
    "wikipedia": {"id":"wikipedia","kind":"OPEN_API","base_url":"https://vi.wikipedia.org/w/api.php","policy":"ALLOWED_AUTO","license":"CC BY-SA / Wikimedia project terms","attribution":"Wikimedia / Wikipedia contributors","rate_limit_seconds":1.0,"data_types":["knowledge","history","culture","tourism"],"trust":0.92},
    "wikidata": {"id":"wikidata","kind":"OPEN_API","base_url":"https://www.wikidata.org/w/api.php","policy":"ALLOWED_AUTO","license":"CC0","attribution":"Wikidata / Wikimedia Foundation","rate_limit_seconds":0.5,"data_types":["entity","coordinates","aliases","image_reference","history","culture","tourism"],"trust":0.96},
    "wikimedia_commons": {"id":"wikimedia_commons","kind":"OPEN_MEDIA_API","base_url":"https://commons.wikimedia.org/w/api.php","policy":"ALLOWED_AUTO","license":"Per-file Wikimedia Commons license","attribution":"Wikimedia Commons contributors","rate_limit_seconds":1.0,"data_types":["image"],"trust":0.94},
    "openverse": {"id":"openverse","kind":"OPEN_MEDIA_API","base_url":"https://api.openverse.org/v1/images/","policy":"ALLOWED_AUTO","license":"Per-asset license returned by API","attribution":"Openverse / individual creators","rate_limit_seconds":0.5,"data_types":["image"],"trust":0.90},
    "open_meteo_geocoding": {"id":"open_meteo_geocoding","kind":"OPEN_GEOCODING_API","base_url":"https://geocoding-api.open-meteo.com","policy":"ALLOWED_AUTO","license":"CC BY 4.0","attribution":"Open-Meteo","rate_limit_seconds":0.5,"data_types":["geography","coordinates","entity"],"trust":0.95},
    "nominatim_osm": {"id":"nominatim_osm","kind":"OPEN_DATA_API","base_url":"https://nominatim.openstreetmap.org/search","policy":"ALLOWED_WITH_LIMITS","license":"ODbL","attribution":"© OpenStreetMap contributors","rate_limit_seconds":1.1,"max_requests_per_run":3,"data_types":["entity","coordinates","poi","route"],"trust":0.90},
    "openstreetmap": {"id":"openstreetmap","kind":"OPEN_DATA_API","base_url":"https://www.openstreetmap.org","policy":"ALLOWED_WITH_LIMITS","license":"ODbL","attribution":"© OpenStreetMap contributors","rate_limit_seconds":1.1,"data_types":["entity","coordinates","poi","route","service","tourism"],"trust":0.90},
    "osrm": {"id":"osrm","kind":"OPEN_ROUTING_API","base_url":"https://router.project-osrm.org","policy":"ALLOWED_WITH_LIMITS","license":"OSM-derived / service terms","attribution":"© OpenStreetMap contributors","rate_limit_seconds":0.5,"data_types":["route","distance","travel_time"],"trust":0.92},
    "open_meteo": {"id":"open_meteo","kind":"OPEN_WEATHER_API","base_url":"https://api.open-meteo.com","policy":"ALLOWED_AUTO","license":"CC BY 4.0","attribution":"Open-Meteo","data_types":["weather","forecast","climate"],"trust":0.95},
    "open_meteo_air_quality": {"id":"open_meteo_air_quality","kind":"OPEN_WEATHER_API","base_url":"https://air-quality-api.open-meteo.com","policy":"ALLOWED_AUTO","license":"CC BY 4.0","attribution":"Open-Meteo","data_types":["air_quality","safety"],"trust":0.94},
    "open_meteo_marine": {"id":"open_meteo_marine","kind":"OPEN_WEATHER_API","base_url":"https://marine-api.open-meteo.com","policy":"ALLOWED_AUTO","license":"CC BY 4.0","attribution":"Open-Meteo","data_types":["marine","weather","safety"],"trust":0.94},
    "geonames": {"id":"geonames","kind":"GEOGRAPHY_API","base_url":"https://www.geonames.org","policy":"ALLOWED_WITH_LIMITS","license":"GeoNames terms","attribution":"GeoNames","requires_key":True,"credential_env":"GEONAMES_USERNAME","data_types":["geography","coordinates","history","culture"],"trust":0.88},
    "opentripmap": {"id":"opentripmap","kind":"TOURISM_POI_API","base_url":"https://api.opentripmap.com","policy":"ALLOWED_WITH_LIMITS","license":"ODbL","attribution":"OpenTripMap","requires_key":True,"credential_env":"OPENTRIPMAP_API_KEY","data_types":["tourism","poi","service","image_reference"],"trust":0.82},
    "traveltype": {"id":"traveltype","kind":"OPEN_DATA_DATASET","base_url":"https://traveltype.app/en/data","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Verify dataset-specific terms before republication","attribution":"TravelType dataset","data_types":["tourism","poi","geography","history","culture"],"trust":0.78},
    "unesco": {"id":"unesco","kind":"OFFICIAL_OPEN_DATA","base_url":"https://data.unesco.org","policy":"ALLOWED_WITH_LIMITS","license":"UNESCO dataset-specific terms","attribution":"UNESCO","data_types":["heritage","history","culture","architecture","tourism","geography"],"trust":0.98},
    "open_data_tourism": {"id":"open_data_tourism","kind":"OFFICIAL_OPEN_DATA","base_url":"https://dt.gov.vn/applications/tourism","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Verify dataset-specific terms before republication","attribution":"Cơ quan cung cấp dữ liệu","data_types":["destination","heritage","poi","image_reference"],"trust":0.98},
    "vietnam_tourism_platform": {"id":"vietnam_tourism_platform","kind":"OFFICIAL_TOURISM","base_url":"https://nentangso.vietnamtourism.gov.vn","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Verify page/dataset reuse terms before republication","attribution":"Cục Du lịch Quốc gia Việt Nam","data_types":["destination","tourism","image_reference"],"trust":0.98},
    "khamphadisan": {"id":"khamphadisan","kind":"EDITORIAL_DISCOVERY","base_url":"https://khamphadisan.com.vn","policy":"MANUAL_REVIEW_ONLY","license":"Website terms / copyright applies","attribution":"Khám Phá Di Sản","rate_limit_seconds":2.0,"max_requests_per_run":20,"data_types":["editorial","image_reference"],"trust":0.72,"ingest_mode":"metadata_and_compact_summary"},
    "google_cse": {"id":"google_cse","kind":"OFFICIAL_SEARCH_API","base_url":"https://www.googleapis.com/customsearch/v1","policy":"ALLOWED_WITH_LIMITS","license":"Search results only; fetch target page under its own terms","attribution":"Google Custom Search","data_types":["discovery"],"trust":0.65},
    "sunrise_sunset": {"id":"sunrise_sunset","kind":"OPEN_API","base_url":"https://api.sunrise-sunset.org","policy":"ALLOWED_AUTO","license":"Service terms","attribution":"Sunrise-Sunset.org","data_types":["astronomy","tourism","weather"],"trust":0.70},
    "wikivoyage": {"id":"wikivoyage","kind":"OPEN_API","base_url":"https://vi.wikivoyage.org/w/api.php","policy":"ALLOWED_AUTO","license":"CC BY-SA / Wikimedia project terms","attribution":"Wikivoyage contributors","rate_limit_seconds":1.0,"data_types":["tourism","destination","history","culture","food"],"trust":0.88},
    "overpass_osm": {"id":"overpass_osm","kind":"OPEN_DATA_API","base_url":"https://overpass-api.de/api/interpreter","policy":"ALLOWED_WITH_LIMITS","license":"ODbL","attribution":"© OpenStreetMap contributors","rate_limit_seconds":2.0,"data_types":["poi","tourism","service","geography"],"trust":0.90},
    "rest_countries": {"id":"rest_countries","kind":"OPEN_API","base_url":"https://restcountries.com","policy":"ALLOWED_AUTO","license":"REST Countries terms","attribution":"REST Countries","data_types":["geography","country","culture"],"trust":0.82},
}

BLOCKED_AUTO_HOSTS = {"vietravel.com", "saigontourist.net", "vietnam.travel", "booking.com", "agoda.com", "tripadvisor.com"}

DOMAIN_MAP = {
    "GEOGRAPHY": {"geography","coordinates","entity","poi"},
    "HISTORY": {"history","knowledge","heritage"},
    "CULTURE": {"culture","knowledge","heritage"},
    "ARCHITECTURE": {"architecture","heritage","knowledge"},
    "FOOD": {"food","tourism","editorial"},
    "FESTIVAL": {"culture","tourism","official_event","knowledge"},
    "TOURISM": {"tourism","poi","destination","service"},
    "ROUTE": {"route","distance","travel_time","coordinates","poi"},
    "WEATHER": {"weather","forecast","climate"},
    "SAFETY": {"weather","safety","service","route"},
    "SERVICE": {"service","poi","tourism"},
    "MEDIA": {"image","image_reference"},
    "GUIDE": {"knowledge","tourism","editorial"},
    "CURRENT": {"tourism","official_event","official_open_data","weather","editorial"},
    "ENTITY_DISCOVERY": {"entity","history","culture","knowledge"},
}

def get_source(source_id: str) -> dict:
    if source_id not in SOURCES: raise KeyError(f"Unknown source: {source_id}")
    return dict(SOURCES[source_id])

def allowed_for_auto(source_id: str) -> bool:
    return get_source(source_id)["policy"] in {"ALLOWED_AUTO", "ALLOWED_WITH_LIMITS"}

def _configured(source_id: str) -> bool:
    s = get_source(source_id)
    env = s.get("credential_env")
    return not s.get("requires_key") or bool(os.getenv(env, "").strip())

def normalize_domain(domain: str) -> str:
    key = str(domain or "GENERAL").strip().upper()
    aliases = {
        "GEO":"GEOGRAPHY","POI":"TOURISM","IMAGE":"MEDIA","PHOTOS":"MEDIA","CULINARY":"FOOD",
        "ĐỊA LÝ":"GEOGRAPHY","ĐƠN VỊ HÀNH CHÍNH":"GEOGRAPHY","LỊCH SỬ":"HISTORY","DI SẢN":"HISTORY",
        "VĂN HÓA":"CULTURE","TÍN NGƯỠNG":"CULTURE","TÔN GIÁO":"CULTURE","NHÂN VẬT":"HISTORY",
        "CỘNG ĐỒNG ĐỊA PHƯƠNG":"CULTURE","KIẾN TRÚC":"ARCHITECTURE","KHẢO CỔ":"HISTORY","LÀNG NGHỀ":"CULTURE",
        "ẨM THỰC":"FOOD","ĐẶC SẢN":"FOOD","CHỢ VÀ MUA SẮM":"TOURISM","QUÀ LƯU NIỆM":"TOURISM",
        "KHÁCH SẠN":"SERVICE","LƯU TRÚ HOMESTAY":"SERVICE","NHÀ HÀNG":"FOOD","DỊCH VỤ DU LỊCH":"SERVICE",
        "VẬN CHUYỂN":"ROUTE","GIAO THÔNG":"ROUTE","LỘ TRÌNH":"ROUTE","ĐIỂM TRUNG CHUYỂN":"ROUTE",
        "SÂN BAY VÀ NHÀ GA":"ROUTE","THỜI TIẾT":"WEATHER","KHÍ HẬU":"WEATHER","MÙA DU LỊCH":"TOURISM",
        "AN TOÀN":"SAFETY","CẢNH BÁO KHẨN CẤP":"SAFETY","BIỂN VÀ ĐẢO":"TOURISM","NÚI VÀ RỪNG":"TOURISM",
        "HANG ĐỘNG":"TOURISM","SÔNG HỒ":"TOURISM","SINH THÁI":"TOURISM","ĐỘNG THỰC VẬT":"CULTURE",
        "BẢO TỒN":"CULTURE","MÔI TRƯỜNG":"SAFETY","DU LỊCH CỘNG ĐỒNG":"TOURISM","DU LỊCH NÔNG THÔN":"TOURISM",
        "LỄ HỘI":"FESTIVAL","SỰ KIỆN":"CURRENT","GIỜ MỞ CỬA":"CURRENT","VÉ VÀ QUY ĐỊNH THAM QUAN":"CURRENT",
        "ĐÔNG KHÁCH VÀ XẾP HÀNG":"CURRENT","KHẢ NĂNG TIẾP CẬN":"SERVICE","GIA ĐÌNH":"TOURISM","NGÂN SÁCH":"TOURISM",
        "DU LỊCH CAO CẤP":"TOURISM","DU LỊCH BỀN VỮNG":"TOURISM",
    }
    return aliases.get(key, key)

def list_sources(*, domain: str | None = None, configured_only: bool = False) -> List[Dict[str, Any]]:
    d = normalize_domain(domain) if domain else None
    rows=[]
    for key, s in SOURCES.items():
        if d and not (DOMAIN_MAP.get(d, {d.lower()}) & set(s.get("data_types", []))): continue
        if configured_only and not _configured(key): continue
        row=dict(s); row["key"]=key; rows.append(row)
    return sorted(rows, key=lambda x: (-float(x.get("trust",0)), x["key"]))

def source_keys_for(domain: str, *, configured_only: bool = False) -> List[str]:
    return [r["key"] for r in list_sources(domain=domain, configured_only=configured_only)]

def status() -> Dict[str, Any]:
    return {"ok":True,"version":VERSION,"source_count":len(SOURCES),
            "configured":[k for k in SOURCES if _configured(k)],
            "requires_configuration":[k for k in SOURCES if not _configured(k)]}

def registry_snapshot() -> dict:
    return {"version": VERSION, "sources": SOURCES}
