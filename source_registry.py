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
    "osrm": {"id":"osrm","kind":"OPEN_ROUTING_API","base_url":"https://router.project-osrm.org","policy":"ALLOWED_WITH_LIMITS","license":"OSM-derived / public demo service terms","attribution":"© OpenStreetMap contributors","rate_limit_seconds":1.1,"data_types":["route","distance","travel_time"],"trust":0.92},
    "open_meteo": {"id":"open_meteo","kind":"OPEN_WEATHER_API","base_url":"https://api.open-meteo.com","policy":"ALLOWED_AUTO","license":"CC BY 4.0","attribution":"Open-Meteo","data_types":["weather","forecast","climate"],"trust":0.95},
    "open_meteo_air_quality": {"id":"open_meteo_air_quality","kind":"OPEN_WEATHER_API","base_url":"https://air-quality-api.open-meteo.com","policy":"ALLOWED_AUTO","license":"CC BY 4.0","attribution":"Open-Meteo","data_types":["air_quality","safety"],"trust":0.94},
    "open_meteo_marine": {"id":"open_meteo_marine","kind":"OPEN_WEATHER_API","base_url":"https://marine-api.open-meteo.com","policy":"ALLOWED_AUTO","license":"CC BY 4.0","attribution":"Open-Meteo","data_types":["marine","weather","safety"],"trust":0.94},
    "geonames": {"id":"geonames","kind":"GEOGRAPHY_API","base_url":"https://www.geonames.org","policy":"ALLOWED_WITH_LIMITS","license":"GeoNames terms","attribution":"GeoNames","requires_key":True,"credential_env":"GEONAMES_USERNAME","data_types":["geography","coordinates","history","culture"],"trust":0.88},
    "opentripmap": {"id":"opentripmap","kind":"TOURISM_POI_API","base_url":"https://api.opentripmap.com","policy":"ALLOWED_WITH_LIMITS","license":"ODbL","attribution":"OpenTripMap","requires_key":True,"credential_env":"OPENTRIPMAP_API_KEY","data_types":["tourism","poi","service","image_reference"],"trust":0.82},
    "traveltype": {"id":"traveltype","kind":"OPEN_DATA_DATASET","base_url":"https://traveltype.app/en/data","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Verify dataset-specific terms before republication","attribution":"TravelType dataset","data_types":["tourism","poi","geography","history","culture"],"trust":0.78},
    "unesco": {"id":"unesco","kind":"OFFICIAL_OPEN_DATA","base_url":"https://data.unesco.org","policy":"ALLOWED_WITH_LIMITS","license":"UNESCO dataset-specific terms","attribution":"UNESCO","data_types":["heritage","history","culture","architecture","tourism","geography"],"trust":0.98},
    "open_data_tourism": {"id":"open_data_tourism","kind":"OFFICIAL_OPEN_DATA","base_url":"https://dt.gov.vn/applications/tourism","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Verify dataset-specific terms before republication","attribution":"Cơ quan cung cấp dữ liệu","data_types":["destination","heritage","poi","image_reference"],"trust":0.98},
    "vietnam_tourism_platform": {"id":"vietnam_tourism_platform","kind":"OFFICIAL_TOURISM","base_url":"https://nentangso.vietnamtourism.gov.vn","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Verify page/dataset reuse terms before republication","attribution":"Cục Du lịch Quốc gia Việt Nam","data_types":["destination","tourism","image_reference"],"trust":0.98},
    "khamphadisan": {"id":"khamphadisan","kind":"EDITORIAL_DISCOVERY","base_url":"https://khamphadisan.com.vn","policy":"MANUAL_REVIEW_ONLY","license":"Website terms / copyright applies","attribution":"Khám Phá Di Sản","rate_limit_seconds":2.0,"max_requests_per_run":20,"data_types":["tourism","poi"],"trust":0.72,"ingest_mode":"name_only"},
    "google_cse": {"id":"google_cse","kind":"OFFICIAL_SEARCH_API","base_url":"https://www.googleapis.com/customsearch/v1","policy":"ALLOWED_WITH_LIMITS","license":"Search results only; fetch target page under its own terms","attribution":"Google Custom Search","data_types":["discovery"],"trust":0.65},
    "sunrise_sunset": {"id":"sunrise_sunset","kind":"OPEN_API","base_url":"https://api.sunrise-sunset.org","policy":"ALLOWED_AUTO","license":"Service terms","attribution":"Sunrise-Sunset.org","data_types":["astronomy","tourism","weather"],"trust":0.70},
    "wikivoyage": {"id":"wikivoyage","kind":"OPEN_API","base_url":"https://vi.wikivoyage.org/w/api.php","policy":"ALLOWED_AUTO","license":"CC BY-SA / Wikimedia project terms","attribution":"Wikivoyage contributors","rate_limit_seconds":1.0,"data_types":["tourism","destination","history","culture","food"],"trust":0.88},
    "overpass_osm": {"id":"overpass_osm","kind":"OPEN_DATA_API","base_url":"https://overpass-api.de/api/interpreter","policy":"ALLOWED_WITH_LIMITS","license":"ODbL","attribution":"© OpenStreetMap contributors","rate_limit_seconds":2.0,"data_types":["poi","tourism","service","geography"],"trust":0.90},
    "rest_countries": {"id":"rest_countries","kind":"OPEN_API","base_url":"https://restcountries.com","policy":"ALLOWED_AUTO","license":"REST Countries terms","attribution":"REST Countries","data_types":["geography","country","culture"],"trust":0.82},
    "vietnam_tourism_database": {"id":"vietnam_tourism_database","base_url":"https://csdl.vietnamtourism.gov.vn/","attribution":"Cục Du lịch Quốc gia Việt Nam","data_types":["destination","tourism","poi","service","food"],"resource_urls":["https://csdl.vietnamtourism.gov.vn/dest","https://csdl.vietnamtourism.gov.vn/cslt","https://csdl.vietnamtourism.gov.vn/index.php/rest"],"source_family":"VIETNAM_NATIONAL_TOURISM_AUTHORITY","scope_note":"Published and self-registered entries are discovery leads, not proof of current operation.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_heritage_database": {"id":"vietnam_heritage_database","base_url":"https://congdulieu.dsvh.gov.vn/","attribution":"Cục Di sản văn hóa","data_types":["heritage","history","culture","architecture","official_event"],"resource_urls":["https://congdulieu.dsvh.gov.vn/"],"source_family":"VIETNAM_CULTURAL_HERITAGE_AUTHORITY","scope_note":"Check record-specific designation, dates, rights and scope.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_statistics_yearbooks": {"id":"vietnam_statistics_yearbooks","base_url":"https://www.nso.gov.vn/nien-giam/","attribution":"Cục Thống kê","data_types":["statistics","geography","economy","demography","official_open_data"],"resource_urls":["https://www.nso.gov.vn/nien-giam/","https://www.nso.gov.vn/default/2026/07/nien-giam-thong-ke-2025/"],"source_family":"VIETNAM_STATISTICS_AUTHORITY","scope_note":"Retain reference year, statistical definition and administrative boundaries; do not combine old and new province totals.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_spatial_data_portal": {"id":"vietnam_spatial_data_portal","base_url":"https://vnsdi.mae.gov.vn/","attribution":"Cổng thông tin không gian địa lý Việt Nam","data_types":["geography","coordinates","official_open_data","route","tourism"],"resource_urls":["https://vnsdi.mae.gov.vn/","https://vnsdi.mae.gov.vn/resources"],"source_family":"VIETNAM_NATIONAL_GEOGRAPHIC_AUTHORITY","scope_note":"Review dataset version, civilian scope, rights, administrative effective date and actual service endpoint. Do not import restricted or sensitive layers.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_admin_boundary_portal": {"id":"vietnam_admin_boundary_portal","base_url":"https://thongtin.diagioi.gov.vn/","attribution":"Cục Đo đạc, Bản đồ và Thông tin địa lý Việt Nam","data_types":["geography","official_open_data","coordinates"],"resource_urls":["https://thongtin.diagioi.gov.vn/"],"source_family":"VIETNAM_NATIONAL_GEOGRAPHIC_AUTHORITY","scope_note":"Portal describes integration API; current administrative version and API permission not verified.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_basemap_portal": {"id":"vietnam_basemap_portal","base_url":"https://dosm.vnsdi.gov.vn/","attribution":"Cục Đo đạc, Bản đồ và Thông tin địa lý Việt Nam","data_types":["geography","coordinates","official_open_data"],"resource_urls":["https://dosm.vnsdi.gov.vn/"],"source_family":"VIETNAM_NATIONAL_GEOGRAPHIC_AUTHORITY","scope_note":"Review actual dataset licence, terms, administrative version and official cartographic representation before display.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_disaster_monitoring": {"id":"vietnam_disaster_monitoring","base_url":"https://vndms.gov.vn/","attribution":"Hệ thống giám sát thiên tai Việt Nam","data_types":["weather","safety"],"resource_urls":["https://vndms.gov.vn/"],"source_family":"VIETNAM_DISASTER_MONITORING_AUTHORITY","scope_note":"Public warning references only; validate exact locality, issue and expiry before use; absence of warning does not establish safety.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_landslide_flood_warning": {"id":"vietnam_landslide_flood_warning","base_url":"https://luquetsatlo.nchmf.gov.vn/","attribution":"Cục Khí tượng Thủy văn","data_types":["weather","safety"],"resource_urls":["https://luquetsatlo.nchmf.gov.vn/"],"source_family":"VIETNAM_METEOROLOGICAL_AUTHORITY","scope_note":"Civilian hazard warning reference only; review access terms, time and area; never infer safety from map absence.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_cultural_atlas": {"id":"vietnam_cultural_atlas","base_url":"https://cdt.gov.vn/","attribution":"Kho dữ liệu Văn hóa số Quốc gia","data_types":["culture","heritage","history","tourism","poi"],"resource_urls":["https://cdt.gov.vn/"],"source_family":"VIETNAM_NATIONAL_CULTURAL_DATA","scope_note":"Record-level dates, exact identity, provenance and asset rights require review.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "met_norway_locationforecast": {"id":"met_norway_locationforecast","base_url":"https://api.met.no/weatherapi/locationforecast/2.0/","attribution":"MET Norway","data_types":["weather","forecast"],"resource_urls":["https://api.met.no/weatherapi/locationforecast/2.0/documentation","https://docs.api.met.no/doc/TermsOfService","https://docs.api.met.no/doc/License.html"],"source_family":"MET_NORWAY","scope_note":"Human authority must accept service terms. Backend identification, shared cache with at least three hours and response expiry, conditional requests, attribution and no bulk traffic. No live execution granted.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"CC BY 4.0 / NLOD; separate service terms and human acceptance required","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_official_weather_bulletins": {"id":"vietnam_official_weather_bulletins","base_url":"https://nchmf.gov.vn/","attribution":"Trung tâm Dự báo khí tượng thủy văn quốc gia","data_types":["weather","forecast","safety","marine"],"resource_urls":["https://nchmf.gov.vn/"],"source_family":"VIETNAM_METEOROLOGICAL_AUTHORITY","scope_note":"Require current issue time, validity period and exact alert geography; no automatic live status from archive.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "unesco_world_heritage_list": {"id":"unesco_world_heritage_list","base_url":"https://whc.unesco.org/en/list","attribution":"UNESCO World Heritage Centre","data_types":["heritage","history","culture","architecture","tourism","geography"],"resource_urls":["https://whc.unesco.org/en/list"],"source_family":"UNESCO","scope_note":"Use property-specific record and inscription criteria; same family as UNESCO data, not independent corroboration.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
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
    "ECONOMY": {"economy","statistics"},
    "PEOPLE": {"demography","statistics","culture"},
    "ADMIN": {"geography","official_open_data","statistics"},
    # Route these to relevant knowledge/reference candidates. A registry
    # match is neither a verified claim nor authorization to scrape a site.
    "NATURE": {"nature","geography","heritage","knowledge","tourism"},
    "RELIGION": {"religion","heritage","culture","knowledge"},
    "DESTINATION": {"destination","tourism","poi","knowledge"},
    "EVENT": {"official_event","tourism","editorial"},
}

def get_source(source_id: str) -> dict:
    if source_id not in SOURCES: raise KeyError(f"Unknown source: {source_id}")
    return dict(SOURCES[source_id])

def allowed_for_auto(source_id: str) -> bool:
    return get_source(source_id)["policy"] in {"ALLOWED_AUTO", "ALLOWED_WITH_LIMITS"}

# Separate cost/access review from existing connectivity policy.
_FREE_REFERENCE_ENDPOINTS = {
    "wikipedia": "https://vi.wikipedia.org/w/api.php",
    "wikimedia_vi": "https://vi.wikipedia.org/w/api.php",
    "wikidata": "https://www.wikidata.org/w/api.php",
    "wikimedia_commons": "https://commons.wikimedia.org/w/api.php",
    "wikivoyage": "https://vi.wikivoyage.org/w/api.php",
}


def free_reference_access(source_id: str) -> str:
    source = SOURCES.get(source_id)
    if not isinstance(source, dict):
        return "HOLD_UNKNOWN_SOURCE_TERMS"
    if source_id in {"google_cse", "opentripmap", "geonames"} or source.get("requires_key") or source.get("credential_env"):
        return "HOLD_CREDENTIAL_OR_BILLING_REVIEW"
    if source_id.startswith("open_meteo"):
        return "HOLD_COMMERCIAL_USE_TERMS"
    if (source_id in _FREE_REFERENCE_ENDPOINTS
            and source.get("base_url") == _FREE_REFERENCE_ENDPOINTS[source_id]
            and source.get("policy") == "ALLOWED_AUTO"):
        return "FREE_REFERENCE_CANDIDATE"
    return "HOLD_SOURCE_ACCESS_TERMS"


def _configured(source_id: str) -> bool:
    s = get_source(source_id)
    env = s.get("credential_env")
    return not s.get("requires_key") or bool(os.getenv(env, "").strip())

def normalize_domain(domain: str) -> str:
    key = str(domain or "GENERAL").strip().upper()
    return {"GEO":"GEOGRAPHY","POI":"TOURISM","IMAGE":"MEDIA","PHOTOS":"MEDIA","CULINARY":"FOOD"}.get(key, key)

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


# Manually inspected public directory pages, not service-operation evidence.
# Exact destination IDs are routing hints; city/province lists still require
# record-level geographic matching. Shopping references are internal only.
_SERVICE_DIRECTORY_ROWS = (
    ("national-accommodation", "ACCOMMODATION", (), "https://csdl.vietnamtourism.gov.vn/index.php/cslt",
     "VIETNAM_NATIONAL_TOURISM_AUTHORITY", "SELF_REGISTERED_OR_PUBLISHED_DIRECTORY", None),
    ("national-restaurant", "RESTAURANT", (), "https://csdl.vietnamtourism.gov.vn/index.php/rest",
     "VIETNAM_NATIONAL_TOURISM_AUTHORITY", "DIRECTORY_LISTING", None),
    ("national-shopping", "SHOPPING", (), "https://csdl.vietnamtourism.gov.vn/index.php/shop",
     "VIETNAM_NATIONAL_TOURISM_AUTHORITY", "DIRECTORY_LISTING", None),
    ("national-transport", "TRANSPORT", (), "https://csdl.vietnamtourism.gov.vn/index.php/vtkdl",
     "VIETNAM_NATIONAL_TOURISM_AUTHORITY", "DIRECTORY_LISTING", None),
    ("danang-accommodation", "ACCOMMODATION", ("dst:da-nang", "dst:hoi-an"),
     "https://danangfantasticity.com/en/he-thong-co-so-luu-tru-2-sao-va-tuong-duong-tai-da-nang",
     "DANANG_TOURISM_AUTHORITY", "EQUIVALENT_OR_EXPIRED_RATING_NOT_CURRENT_STAR_CERTIFICATION", "2026-04"),
    ("hue-accommodation", "ACCOMMODATION", ("dst:hue",),
     "https://visithue.vn/hue-co-them-1-co-so-luu-tru-duoc-cong-nhan-dat-tieu-chuan-4-sao/?pid=MjQwMjB8Y3NkbGRs0",
     "HUE_TOURISM_PORTAL", "DATED_RATING_REPORT_NOT_OPERATION_CONFIRMATION", None),
    ("quangninh-accommodation", "ACCOMMODATION", ("dst:ha-long",),
     "https://travel.quangninh.gov.vn/explore/stay",
     "QUANG_NINH_TOURISM_AUTHORITY", "PROVINCE_DIRECTORY_FILTER_EXACT_LOCALITY", None),
)


def service_reference_leads(entity_id: str, domain: str = "SERVICE") -> List[Dict[str, Any]]:
    """Scope research discovery; no new network or publication permission."""
    domain=normalize_domain(domain)
    if not isinstance(entity_id,str) or not entity_id.strip() or domain not in {"SERVICE","ACCOMMODATION"}:
        return []
    rows=[]
    for key,category,scope,url,family,kind,as_of in _SERVICE_DIRECTORY_ROWS:
        if scope and entity_id not in scope:
            continue
        if domain=="ACCOMMODATION" and category!="ACCOMMODATION":
            continue
        rows.append({"reference_id":key,"requested_entity_id":entity_id,
                     "category":category,"url":url,"source_family":family,
                     "evidence_kind":kind,"data_as_of":as_of,
                     "inspected_on":"2026-12-13","scope_filter_required":True,
                     "required_record_fields":["exact_service_id","exact_address_and_locality",
                         "operator","operator_or_authority_status_evidence","checked_at",
                         "effective_period","independent_confirmation"],
                     "status":"REVIEW_REQUIRED","operation_verified":False,
                     "rating_current_verified":False,"automatic_collection":False,
                     "publication_authorized":False})
    return sorted(rows,key=lambda r:(r["reference_id"].startswith("national-"),r["reference_id"]))


def public_reference_leads(domain: str) -> List[Dict[str, Any]]:
    """Domain-routed public reference catalog, not a fetch or evidence result.

    Public readability is not an API license, commercial-use clearance, or
    permission to crawl. Keep sources separate from executable connectors.
    """
    return [
        {"source_id": row["key"], "publisher": row["attribution"],
         "source_family": row["source_family"], "urls": list(row["resource_urls"]),
         "scope_note": row["scope_note"], "status": "REVIEW_REQUIRED",
         "automatic_collection": False, "verified": False}
        for row in list_sources(domain=domain)
        if row.get("access_class") == "PUBLIC_READ_REVIEW_REQUIRED"
    ]
