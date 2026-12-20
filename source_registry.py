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
    "crossref_scholarly_metadata": {"id":"crossref_scholarly_metadata","base_url":"https://api.crossref.org","attribution":"Crossref / depositing publishers","data_types":["history","culture","knowledge","heritage","architecture","religion","tourism","economy"],"resource_urls":["https://www.crossref.org/documentation/retrieve-metadata/rest-api/","https://api.crossref.org/works"],"source_family":"CROSSREF_DISCOVERY_INDEX","scope_note":"Bibliographic discovery only. DOI/title/publisher/type/year; no abstracts, full text, automatic claim verification or publication. Narrow guarded QA query separate from ordinary connector rights.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Open bibliographic metadata; check individual publication rights before accessing content","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.90},
    "vietnam_tourism_database": {"id":"vietnam_tourism_database","base_url":"https://csdl.vietnamtourism.gov.vn/","attribution":"Cục Du lịch Quốc gia Việt Nam","data_types":["destination","tourism","poi","service","food"],"resource_urls":["https://csdl.vietnamtourism.gov.vn/dest","https://csdl.vietnamtourism.gov.vn/cslt","https://csdl.vietnamtourism.gov.vn/index.php/rest"],"source_family":"VIETNAM_NATIONAL_TOURISM_AUTHORITY","scope_note":"Published and self-registered entries are discovery leads, not proof of current operation.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_government_province_directory": {"id":"vn_government_province_directory","base_url":"https://chinhphu.vn/","attribution":"Cổng Thông tin điện tử Chính phủ","data_types":["history","culture","geography","official_open_data","knowledge"],"resource_urls":["https://chinhphu.vn/thong-tin-tinh-thanh"],"source_family":"VIETNAM_GOVERNMENT_PORTAL","scope_note":"Official directory of all 34 provincial units; follow listed official locality references for discovery. Directory membership is not a claim or authorization for automated collection.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Public discovery reference; respect source-specific access and reuse terms","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_nso_admin_history": {"id":"vn_nso_admin_history","base_url":"https://danhmuchanhchinh.nso.gov.vn/","attribution":"Cục Thống kê — danh mục hành chính","data_types":["geography","official_open_data","statistics","history"],"resource_urls":["https://danhmuchanhchinh.nso.gov.vn/TongHop.aspx"],"source_family":"VIETNAM_NATIONAL_STATISTICS_AUTHORITY","scope_note":"Use official unit codes and applicable dates; preserve historical boundaries and verify legal effective dates.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Public discovery reference; respect source-specific access and reuse terms","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_cmap_cultural_map": {"id":"vn_cmap_cultural_map","base_url":"https://cmap.vn/","attribution":"Bộ Văn hóa, Thể thao và Du lịch — CMAP","data_types":["culture","heritage","tourism","official_event","poi"],"resource_urls":["https://cmap.vn/","https://bvhttdl.gov.vn/ban-do-so-van-hoa-viet-nam-cmap-lot-top-10-su-kien-van-hoa-the-thao-va-du-lich-tieu-bieu-nam-2026-20260228171222066.htm"],"source_family":"VIETNAM_CULTURAL_MAP","scope_note":"National cultural discovery; verify event dates, actual occurrence, location, reuse rights and API access before use.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Public discovery reference; respect source-specific access and reuse terms","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_moit_locality_directory": {"id":"vn_moit_locality_directory","base_url":"https://thitruongnuocngoai.moit.gov.vn/","attribution":"Bộ Công Thương — danh mục địa phương","data_types":["economy","official_open_data","tourism","knowledge"],"resource_urls":["https://thitruongnuocngoai.moit.gov.vn/dia-phuong"],"source_family":"VIETNAM_MINISTRY_INDUSTRY_TRADE","scope_note":"Official directory discovery for local economic and craft-sector sources; individual portal and record-level checks remain required.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Public discovery reference; respect source-specific access and reuse terms","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_state_archives": {"id":"vn_state_archives","base_url":"https://luutru.gov.vn/","attribution":"Cục Văn thư và Lưu trữ nhà nước","data_types":["history","heritage","geography","culture","knowledge"],"resource_urls":["https://luutru.gov.vn/luu-tru-tai-lieu-dien-tu-co-quan-nha-nuoc-gd-2021-2025/tim-kiem-va-doc-tai-lieu-tren-nen-tang-luu-tru-so-quoc-gia.htm","https://luutru.gov.vn/danh-sach-trien-lam.htm"],"source_family":"VIETNAM_STATE_ARCHIVES","scope_note":"Record-level access, archival identifier, historical jurisdiction, transcription and reuse review.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_vietphap_archives": {"id":"vn_vietphap_archives","base_url":"https://vietphap.luutru.gov.vn/","attribution":"Cục Văn thư và Lưu trữ nhà nước — tư liệu Việt–Pháp","data_types":["history","culture","knowledge"],"resource_urls":["https://vietphap.luutru.gov.vn/tructuyen/ttlt.aspx"],"source_family":"VIETNAM_STATE_ARCHIVES","scope_note":"Historical archival finding aid, not an independent publisher from state archives.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_national_history_museum": {"id":"vn_national_history_museum","base_url":"https://baotanglichsu.vn/","attribution":"Bảo tàng Lịch sử quốc gia","data_types":["history","heritage","culture","knowledge"],"resource_urls":["https://baotanglichsu.vn/vi/Articles/3085/Loi-gioi-thieu","https://baotanglichsu.vn/vi"],"source_family":"VIETNAM_NATIONAL_HISTORY_MUSEUM","scope_note":"Check collection inventory number, date range, provenance, publication and image rights.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_designated_monuments": {"id":"vn_designated_monuments","base_url":"https://dsvh.gov.vn/","attribution":"Cục Di sản văn hóa — danh mục di tích","data_types":["history","heritage","architecture","culture"],"resource_urls":["https://dsvh.gov.vn/danh-muc-di-tich-quoc-gia-dac-biet-1752","https://dsvh.gov.vn/danh-muc-di-tich-quoc-gia-1753"],"source_family":"VIETNAM_CULTURAL_HERITAGE_AUTHORITY","scope_note":"Check designation decision, effective date and historical place aliases; no inference of current opening status.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_intangible_heritage_inventory": {"id":"vn_intangible_heritage_inventory","base_url":"https://dsvhpvt.dsvh.gov.vn/","attribution":"Cục Di sản văn hóa — kiểm kê di sản phi vật thể","data_types":["heritage","culture","religion","knowledge"],"resource_urls":["https://dsvhpvt.dsvh.gov.vn/ListviewHeritageNational.aspx","https://dsvhpvt.dsvh.gov.vn/ListviewHeritageLocal.aspx"],"source_family":"VIETNAM_CULTURAL_HERITAGE_AUTHORITY","scope_note":"Distinguish national designation from local inventory; distinguish custom from annual event schedule.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_national_library": {"id":"vn_national_library","base_url":"https://nlv.gov.vn/","attribution":"Thư viện Quốc gia Việt Nam","data_types":["history","culture","knowledge","heritage"],"resource_urls":["https://nlv.gov.vn/gioi-thieu-chung/nguon-luc-thong-tin.html"],"source_family":"VIETNAM_NATIONAL_LIBRARY","scope_note":"Review catalogue record, edition, author, page and document-level copyright.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_hannom_library": {"id":"vn_hannom_library","base_url":"https://hannom.nlv.gov.vn/","attribution":"Thư viện Quốc gia Việt Nam — thư tịch Hán Nôm","data_types":["history","culture","knowledge","heritage","religion"],"resource_urls":["https://hannom.nlv.gov.vn/"],"source_family":"VIETNAM_NATIONAL_LIBRARY","scope_note":"Retain manuscript identifier, transcription and translation provenance; same institutional family as national library.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_institute_history": {"id":"vn_institute_history","base_url":"https://viensuhoc.vass.gov.vn/","attribution":"Viện Sử học","data_types":["history","culture","knowledge"],"resource_urls":["https://viensuhoc.vass.gov.vn/de-tai-du-an-hop-tac/hoat-dong-hop-tac-quoc-te-cua-vien-su-hoc-trong-70-nam-qua-1953-2023-561865"],"source_family":"VIETNAM_ACADEMY_SOCIAL_SCIENCES","scope_note":"Research publication leads; check author, method, primary references and disagreements.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vn_ethnology_religion_institute": {"id":"vn_ethnology_religion_institute","base_url":"https://iars.vass.gov.vn/","attribution":"Viện Dân tộc học và Tôn giáo học","data_types":["culture","religion","knowledge","history"],"resource_urls":["https://iars.vass.gov.vn/thanh-tuu/thanh-tuu-nghien-cuu-558951"],"source_family":"VIETNAM_ACADEMY_SOCIAL_SCIENCES","scope_note":"Community-specific and dated research, avoid stereotyping or inferring individual ethnicity or belief.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review document-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_heritage_database": {"id":"vietnam_heritage_database","base_url":"https://congdulieu.dsvh.gov.vn/","attribution":"Cục Di sản văn hóa","data_types":["heritage","history","culture","architecture","official_event"],"resource_urls":["https://congdulieu.dsvh.gov.vn/"],"source_family":"VIETNAM_CULTURAL_HERITAGE_AUTHORITY","scope_note":"Check record-specific designation, dates, rights and scope.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_statistics_yearbooks": {"id":"vietnam_statistics_yearbooks","base_url":"https://www.nso.gov.vn/nien-giam/","attribution":"Cục Thống kê","data_types":["statistics","geography","economy","demography","official_open_data"],"resource_urls":["https://www.nso.gov.vn/nien-giam/","https://www.nso.gov.vn/default/2026/07/nien-giam-thong-ke-2025/"],"source_family":"VIETNAM_STATISTICS_AUTHORITY","scope_note":"Retain reference year, statistical definition and administrative boundaries; do not combine old and new province totals.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_spatial_data_portal": {"id":"vietnam_spatial_data_portal","base_url":"https://vnsdi.mae.gov.vn/","attribution":"Cổng thông tin không gian địa lý Việt Nam","data_types":["geography","coordinates","official_open_data","route","tourism"],"resource_urls":["https://vnsdi.mae.gov.vn/","https://vnsdi.mae.gov.vn/resources"],"source_family":"VIETNAM_NATIONAL_GEOGRAPHIC_AUTHORITY","scope_note":"Review dataset version, civilian scope, rights, administrative effective date and actual service endpoint. Do not import restricted or sensitive layers.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_admin_boundary_portal": {"id":"vietnam_admin_boundary_portal","base_url":"https://thongtin.diagioi.gov.vn/","attribution":"Cục Đo đạc, Bản đồ và Thông tin địa lý Việt Nam","data_types":["geography","official_open_data","coordinates"],"resource_urls":["https://thongtin.diagioi.gov.vn/"],"source_family":"VIETNAM_NATIONAL_GEOGRAPHIC_AUTHORITY","scope_note":"Portal describes integration API; current administrative version and API permission not verified.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_basemap_portal": {"id":"vietnam_basemap_portal","base_url":"https://dosm.vnsdi.gov.vn/","attribution":"Cục Đo đạc, Bản đồ và Thông tin địa lý Việt Nam","data_types":["geography","coordinates","official_open_data"],"resource_urls":["https://dosm.vnsdi.gov.vn/"],"source_family":"VIETNAM_NATIONAL_GEOGRAPHIC_AUTHORITY","scope_note":"Review actual dataset licence, terms, administrative version and official cartographic representation before display.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_disaster_monitoring": {"id":"vietnam_disaster_monitoring","base_url":"https://vndms.gov.vn/","attribution":"Hệ thống giám sát thiên tai Việt Nam","data_types":["weather","safety"],"resource_urls":["https://vndms.gov.vn/"],"source_family":"VIETNAM_DISASTER_MONITORING_AUTHORITY","scope_note":"Public warning references only; validate exact locality, issue and expiry before use; absence of warning does not establish safety.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_landslide_flood_warning": {"id":"vietnam_landslide_flood_warning","base_url":"https://luquetsatlo.nchmf.gov.vn/","attribution":"Cục Khí tượng Thủy văn","data_types":["weather","safety"],"resource_urls":["https://luquetsatlo.nchmf.gov.vn/"],"source_family":"VIETNAM_METEOROLOGICAL_AUTHORITY","scope_note":"Civilian hazard warning reference only; review access terms, time and area; never infer safety from map absence.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_cultural_atlas": {"id":"vietnam_cultural_atlas","base_url":"https://cdt.gov.vn/","attribution":"Kho dữ liệu Văn hóa số Quốc gia","data_types":["culture","heritage","history","tourism","poi"],"resource_urls":["https://cdt.gov.vn/"],"source_family":"VIETNAM_NATIONAL_CULTURAL_DATA","scope_note":"Record-level dates, exact identity, provenance and asset rights require review.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review record-specific access and reuse terms; no automated collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "met_norway_locationforecast": {"id":"met_norway_locationforecast","base_url":"https://api.met.no/weatherapi/locationforecast/2.0/","attribution":"MET Norway","data_types":["weather","forecast"],"resource_urls":["https://api.met.no/weatherapi/locationforecast/2.0/documentation","https://docs.api.met.no/doc/TermsOfService","https://docs.api.met.no/doc/License.html"],"source_family":"MET_NORWAY","scope_note":"Human authority must accept service terms. Backend identification, shared cache with at least three hours and response expiry, conditional requests, attribution and no bulk traffic. No live execution granted.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"CC BY 4.0 / NLOD; separate service terms and human acceptance required","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "vietnam_official_weather_bulletins": {"id":"vietnam_official_weather_bulletins","base_url":"https://nchmf.gov.vn/","attribution":"Trung tâm Dự báo khí tượng thủy văn quốc gia","data_types":["weather","forecast","safety","marine"],"resource_urls":["https://nchmf.gov.vn/","https://vnmha.mae.gov.vn/"],"source_family":"VIETNAM_METEOROLOGICAL_AUTHORITY","scope_note":"Preferred Vietnamese forecast and official warning authority; require exact forecast location, issue time, valid dates, units and access/reuse review; no automatic live status from archive.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
    "unesco_world_heritage_list": {"id":"unesco_world_heritage_list","base_url":"https://whc.unesco.org/en/list","attribution":"UNESCO World Heritage Centre","data_types":["heritage","history","culture","architecture","tourism","geography"],"resource_urls":["https://whc.unesco.org/en/list"],"source_family":"UNESCO","scope_note":"Use property-specific record and inscription criteria; same family as UNESCO data, not independent corroboration.","kind":"OFFICIAL_PUBLIC_REFERENCE","policy":"DISCOVERY_ALLOWED_REVIEW_REQUIRED","license":"Review source-specific access and reuse terms; no automatic bulk collection or republication","access_class":"PUBLIC_READ_REVIEW_REQUIRED","trust":0.97},
}

BLOCKED_AUTO_HOSTS = {"vietravel.com", "saigontourist.net", "vietnam.travel", "booking.com", "agoda.com", "tripadvisor.com"}


def is_auto_blocked_host(host: str) -> bool:
    return any(host == blocked or host.endswith("." + blocked) for blocked in BLOCKED_AUTO_HOSTS)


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
    from source_reference_catalog import reference_locator

    source = get_source(source_id)
    endpoint = source.get("base_url")
    parsed = reference_locator(endpoint)
    return bool(source.get("policy") in {"ALLOWED_AUTO", "ALLOWED_WITH_LIMITS"}
                and source.get("access_class") != "PUBLIC_READ_REVIEW_REQUIRED"
                and parsed and endpoint.startswith("https://") and not parsed[2]
                and not is_auto_blocked_host(parsed[1]))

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
            and source.get("policy") == "ALLOWED_AUTO"
            and allowed_for_auto(source_id)):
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
    keys=[r["key"] for r in list_sources(domain=domain, configured_only=configured_only)]
    # The legacy Vietnamese Wikimedia entry and Wikipedia search share one
    # exact endpoint. Keep the historical registry ID for provenance but do
    # not plan a second connector for the same API when both are candidates.
    if ("wikipedia" in keys and "wikimedia_vi" in keys
            and SOURCES["wikipedia"]["base_url"]==SOURCES["wikimedia_vi"]["base_url"]
            and SOURCES["wikipedia"]["policy"]==SOURCES["wikimedia_vi"]["policy"]
            and free_reference_access("wikipedia")==free_reference_access("wikimedia_vi")=="FREE_REFERENCE_CANDIDATE"):
        keys.remove("wikimedia_vi")
    return keys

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


# Reviewed local discovery leads; never infer exact scope from a province name.
_LOCAL_HERITAGE_ROWS = (
    ("danang-museum", ("dst:da-nang",), "Đà Nẵng", "Bảo tàng Đà Nẵng", "https://baotangdanang.vn/bao-tang-da-nang/hien-vat-va-phim-tu-lieu/hien-vat", "DANANG_MUSEUM", "Hiện vật, khảo cổ, văn hóa xứ Quảng; kiểm tra địa điểm gốc của hiện vật."),
    ("danang-dienban-history", ("dst:da-nang",), "Điện Bàn, vùng Quảng Nam–Đà Nẵng", "Cổng thông tin Điện Bàn", "https://dienban.danang.gov.vn/chi-tiet-tin/group/130/nid/4434/so-luoc-da-nang-dat-va-nguoi", "DANANG_LOCAL_AUTHORITY", "Tư liệu giới thiệu vùng đất và con người; không suy diễn quê quán hay địa giới hiện hành từ tên lịch sử."),
    ("hoi-an-research", ("dst:hoi-an",), "Hội An", "Trung tâm bảo tồn di sản văn hóa Hội An", "https://hoianheritage.net/vi/trao-doi-chuyen-nganh/chuyen-de-nghien-cuu-trao-doi/bao-ton-va-phat-huy-gia-tri-di-san-tu-lieu-do-thi-co-hoi-an-1326.html", "HOI_AN_HERITAGE_AUTHORITY", "Địa bạ, châu bản, văn bia và di sản tư liệu; kiểm tra tác giả, bản dịch và niên đại."),
    ("hue-heritage", ("dst:hue",), "Huế", "Cổng thông tin thành phố Huế", "https://hue.gov.vn/Du-khach/Thong-tin-du-khach/Kham-pha-Hue/tb/Lang-mo-Nguyen-Cu-Trinh-Di-tich-lich-su-cap-Quoc-gia-731205", "HUE_LOCAL_AUTHORITY", "Hồ sơ di tích và nhân vật; phân biệt nhân vật với lăng mộ và địa chỉ lịch sử."),
    ("hcm-history-museum", ("adm:79",), "Thành phố Hồ Chí Minh", "Bảo tàng Lịch sử Thành phố Hồ Chí Minh", "https://www.baotanglichsutphcm.com.vn/gioi-thieu", "HCM_HISTORY_MUSEUM", "Lịch sử và văn hóa phía Nam; vị trí bảo quản không đồng nghĩa với nơi xuất xứ."),
    ("nghean-namdan-heritage", (), "Nam Đàn, Nghệ An", "Cổng du lịch Nam Đàn", "https://dulichnamdan.nghean.gov.vn/vi/nhathonguyensinh", "NGHEAN_LOCAL_AUTHORITY", "Đầu mối di tích, cần xác minh mã địa danh trước khi định tuyến nhiệm vụ."),
    ("quangngai-sahuynh-research", (), "Sa Huỳnh, Quảng Ngãi", "Hội Văn học Nghệ thuật tỉnh Quảng Ngãi", "https://vanhocnghethuat.quangngai.gov.vn/i679-quang-ngai-xay-dung-ho-so-di-tich-quoc-gia-dac-biet-van-hoa-sa-huinh.aspx", "QUANGNGAI_CULTURAL_ASSOCIATION", "Nguồn về đề án nghiên cứu; cần quyết định xếp hạng riêng và mã địa điểm chính xác."),
)

_HERITAGE_DOMAINS = {"HISTORY","CULTURE","PEOPLE","RELIGION","FESTIVAL","ARCHITECTURE","GUIDE","TOURISM","ENTITY_DISCOVERY"}

def local_heritage_reference_catalog():
    return [{"reference_id":rid,"scope_entity_ids":list(ids),"scope_label":label,
             "publisher":publisher,"url":url,"source_family":family,"scope_note":note,
             "status":"REVIEW_REQUIRED" if ids else "HOLD_EXACT_ENTITY_MAPPING",
             "required_record_fields":["exact_subject_id","historical_place_scope","document_id_or_url",
                    "author_or_publisher","date_or_period","claim_evidence","reuse_review"],
             "automatic_collection":False,"verified":False,"publication_authorized":False}
            for rid,ids,label,publisher,url,family,note in _LOCAL_HERITAGE_ROWS]

def local_heritage_reference_leads(entity_id, domain):
    if not entity_id or domain not in _HERITAGE_DOMAINS:
        return []
    return [r for r in local_heritage_reference_catalog() if entity_id in r["scope_entity_ids"]]


# Official directory links checked 2026-12-13 against the Government portal.
# Province codes come from the NSO administrative catalogue, not portal IDs.
# Discovery membership is preapproved; document evidence and access are not.
_VN_PROVINCIAL_PORTAL_ROWS = (
    ("01", "Hà Nội", 1157),
    ("79", "Hồ Chí Minh", 1158),
    ("31", "Hải Phòng", 1344),
    ("48", "Đà Nẵng", 1345),
    ("92", "Cần Thơ", 1342),
    ("46", "Huế", 3609),
    ("75", "Đồng Nai", 3684),
    ("22", "Quảng Ninh", 3685),
    ("24", "Bắc Ninh", 3686),
    ("91", "An Giang", 1159),
    ("04", "Cao Bằng", 1340),
    ("96", "Cà Mau", 1341),
    ("11", "Điện Biên", 1354),
    ("66", "Đắk Lắk", 1355),
    ("82", "Đồng Tháp", 1358),
    ("52", "Gia Lai", 1346),
    ("42", "Hà Tĩnh", 1350),
    ("33", "Hưng Yên", 1351),
    ("56", "Khánh Hòa", 1359),
    ("12", "Lai Châu", 1362),
    ("15", "Lào Cai", 1364),
    ("68", "Lâm Đồng", 1365),
    ("20", "Lạng Sơn", 1366),
    ("40", "Nghệ An", 1368),
    ("37", "Ninh Bình", 1369),
    ("25", "Phú Thọ", 1371),
    ("51", "Quảng Ngãi", 1375),
    ("44", "Quảng Trị", 1377),
    ("14", "Sơn La", 1379),
    ("38", "Thanh Hóa", 1380),
    ("19", "Thái Nguyên", 1382),
    ("08", "Tuyên Quang", 1386),
    ("80", "Tây Ninh", 1387),
    ("86", "Vĩnh Long", 1388),
)
_NATIONAL_HERITAGE_DISCOVERY_DOMAINS = {"HISTORY","CULTURE","PEOPLE","RELIGION","FESTIVAL","ARCHITECTURE","GUIDE","TOURISM","ENTITY_DISCOVERY","GEOGRAPHY","ADMIN","CURRENT","ECONOMY","FOOD","EVENT"}

def national_provincial_reference_catalog():
    return [{"reference_id":"gov-province-"+code,"scope_entity_id":"adm:"+code,
             "province_code":code,"province_name":name,
             "url":"https://chinhphu.vn/thong-tin-tinh-thanh?city="+str(city),
             "directory_url":"https://chinhphu.vn/thong-tin-tinh-thanh",
             "identity_reference_url":"https://danhmuchanhchinh.nso.gov.vn/TongHop.aspx",
             "source_family":"VIETNAM_GOVERNMENT_PORTAL",
             "checked_on":"2026-12-13","discovery_preapproved":True,
             "status":"OFFICIAL_DIRECTORY_DISCOVERY",
             "next_discovery_targets":["local_government","culture_department","museum","library","archive","heritage_center","commune_portal"],
             "required_record_fields":["exact_subject_id","historical_place_scope","document_id_or_url","author_or_publisher","date_or_period","claim_evidence","reuse_review"],
             "automatic_collection":False,"verified":False,"publication_authorized":False}
            for code,name,city in _VN_PROVINCIAL_PORTAL_ROWS]

def national_provincial_reference_leads(entity_id, domain):
    if not entity_id or domain not in _NATIONAL_HERITAGE_DISCOVERY_DOMAINS:
        return []
    return [r for r in national_provincial_reference_catalog() if r["scope_entity_id"]==entity_id]



def official_weather_reference(entity_id=None):
    """Return fixed official public-page pointers, not forecasts or permission.

    RSS terms are restricted to individuals/nonprofit organizations. The
    publisher's station pages are linked only for their own exact locality.
    No fetch, coverage assurance, weather values or authority escalation.
    """
    directory="https://nchmf.gov.vn/Kttvsite/vi-VN/1/homerss.html"
    local={"dst:hai-chau":("Hải Châu","https://nchmf.gov.vn/Kttv/vi-VN/1/da-nang-w55.html"),
           "dst:tam-ky":("Tam Kỳ","https://nchmf.gov.vn/kttvSite/vi-VN/1/tam-ky-tp-da-nang-w62.html")}
    match=local.get(entity_id)
    out={"publisher":"Trung tâm Dự báo khí tượng thủy văn quốc gia",
         "urls":["https://nchmf.gov.vn/","https://vnmha.mae.gov.vn/"],
         "rss_directory":directory,"rss_access":"NONCOMMERCIAL_SERVICE_ONLY",
         "commercial_permission_confirmed":False,
         "reference_reviewed_on":"2026-12-15",
         "automatic_collection":False,"forecast_values_verified":False,
         "publication_authorized":False}
    if match:
        out["station_reference"]={"label":match[0],"url":match[1],
             "scope_entity_id":entity_id,"issue_and_validity_review_required":True}
    return out


def alternative_reference_plan(task, *, blocked_families=()):
    """Prioritize independent publisher leads without granting network access."""
    from source_independence_engine import SourceIndependenceEngine
    domain=normalize_domain(task.get("domain"))
    blocked={str(x).strip().lower() for x in blocked_families}
    family=SourceIndependenceEngine().family
    authority="vietnam_official_weather_bulletins"
    rows=[]
    if domain in {"WEATHER","SAFETY","MARINE"}:
        # This is an authority reference, not a replacement forecast API.
        rows.append({"source_id":authority,"publisher":SOURCES[authority]["attribution"],
                     "urls":list(SOURCES[authority]["resource_urls"]),
                     "source_family":"VIETNAM_METEOROLOGICAL_AUTHORITY",
                     "priority":"PRIMARY_OFFICIAL","status":"HOLD_LIVE_DATA_ACCESS_REVIEW",
                     "automatic_collection":False,"verified":False})
        rows[0].update(official_weather_reference(task.get("entity_id")))
    # For an explicit craft facet, the ECONOMY intent also needs heritage
    # publisher leads. Do not broaden general economic/statistical questions.
    # These are review pointers only, not changes to executable source rights.
    reference_domains=[domain]
    if task.get("topic_id")=="topic:25" and domain=="ECONOMY":
        reference_domains.append("CULTURE")
    reference_rows={r["source_id"]:r for d in reference_domains for r in public_reference_leads(d)}
    for row in reference_rows.values():
        if row["source_id"]==authority or row["source_family"].lower() in blocked or family(row["source_id"]) in blocked:
            continue
        rows.append({**row,"priority":"INDEPENDENT_REVIEW"})
    # Preserve exact scoped provincial and local leads in the existing task.
    scoped=[]
    for key in ("national_provincial_reference_leads","local_heritage_reference_leads",
                "discovered_official_reference_leads","historical_province_reference_leads"):
        for row in task.get(key) or []:
            if isinstance(row,dict) and isinstance(row.get("url") or row.get("locator"),str):
                scoped.append({"url":row.get("url") or row["locator"],
                    "source_family":row.get("source_family"),"scope_entity_id":task.get("entity_id"),
                    "status":"REVIEW_REQUIRED","automatic_collection":False,"verified":False,
                    "publication_authorized":False})
    # The review cap previously cut a trust-sorted list, allowing several
    # portals of one authority to crowd out independent libraries/museums.
    # One per registered publisher family first; preserve the full candidate
    # count and unselected leads for a later review, not automatic fetching.
    from adaptive_research_policy import order_sources
    def balanced(items, key, family_for):
        indexed={key(r):r for r in items}
        order=order_sources({},list(indexed),family_for)
        return [indexed[k] for k in order]
    official_rows=balanced(rows,lambda r:r["source_id"],family)
    from urllib.parse import urlsplit
    scoped_by_url={}
    for r in scoped:
        if r["url"] not in scoped_by_url:
            scoped_by_url[r["url"]]=r
    scoped_order=balanced(list(scoped_by_url.values()),lambda r:r["url"],
        lambda url:str(scoped_by_url[url].get("source_family") or urlsplit(url).hostname or "").lower())
    return {"domain":domain,"blocked_families":sorted(blocked),
            "official_weather_primary":domain in {"WEATHER","SAFETY","MARINE"},
            "reference_candidates":official_rows[:12],"scoped_candidates":scoped_order[:12],
            "reference_candidate_total":len(official_rows),
            "scoped_candidate_total":len(scoped_order),
            "remaining_reference_candidates":official_rows[12:],
            "remaining_scoped_candidates":scoped_order[12:],
            "external_calls":0,"publication_authorized":False,
            "forecast_values_verified":False}
