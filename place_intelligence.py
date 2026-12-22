"""HDVIA Place Intelligence: point -> local commune -> live weather -> guide actions."""
from __future__ import annotations
from provider_budget import bounded_timeout
import json, os, urllib.parse, urllib.request
from typing import Any, Dict, Optional
from api_adapters import OPEN_API_ADAPTER
from weather_tour_analysis import complete_planning_metrics, has_forecast_values, planning_metric

VERSION = "1.30.1-hdv-giau-kinh-nghiem"


def _http_json(url: str, timeout: int = 8) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": os.getenv("HDVIA_API_USER_AGENT", "HDVIA-PlaceIntelligence/1.25.8")})
    try:
        with urllib.request.urlopen(req, timeout=bounded_timeout(timeout)) as r:
            raw = r.read(2_000_001)
            if len(raw)>2_000_000:
                return {}
            return json.loads(raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace"))
    except Exception:
        return {}


def reverse_admin(lat: float, lon: float) -> Dict[str, Any]:
    """Best-effort reverse administrative context from OSM/Nominatim.

    We deliberately retain the raw address fields and a confidence marker because
    Vietnamese administrative naming can vary across providers and reorganizations.
    """
    result = OPEN_API_ADAPTER.reverse_admin(lat, lon)
    data = result.get("data") if result.get("ok") else {}
    if not isinstance(data, dict):
        data = {}
    addr = data.get("address") or {}
    commune = (addr.get("village") or addr.get("town") or addr.get("municipality") or
               addr.get("suburb") or addr.get("city_district"))
    district = addr.get("county") or addr.get("district") or addr.get("city_district")
    province = addr.get("state") or addr.get("province") or addr.get("city")
    return {
        "commune": commune,
        "district": district,
        "province": province,
        "display_name": data.get("display_name"),
        "osm_type": data.get("osm_type"),
        "osm_id": data.get("osm_id"),
        "raw_address": addr,
        "source": "OpenStreetMap/Nominatim",
        "confidence": "MEDIUM" if commune else "LOW",
    }


def guide_actions(place_name: str, forecast: list, admin: Dict[str, Any], text: str = "") -> list:
    q = (place_name + " " + text).lower()
    rows = [row for row in forecast if has_forecast_values(row)]
    rain = max((value for row in rows if (value := planning_metric(row, "rain")) is not None), default=-1)
    wind = max((value for row in rows if (value := planning_metric(row, "wind")) is not None), default=-1)
    hot = any((value := planning_metric(row, "tmax")) is not None and value >= 35 for row in rows)
    severe = any(planning_metric(row, "code") in {95, 96, 99} for row in rows)
    water = any(k in q for k in ("hồ", "ho ", "sông", "biển", "bãi", "thuyền", "cano", "tàu", "phú ninh"))
    outdoor = any(k in q for k in ("hồ", "ho ", "sông", "biển", "núi", "đồi", "vườn", "tham quan", "check-in", "ngoài trời", "phú ninh"))
    actions = []
    if outdoor:
        actions.append("Chuẩn bị trang phục gọn, đẹp và phù hợp hoạt động ngoài trời; mang giày dễ di chuyển.")
    if rain >= 45:
        actions.append("Khả năng mưa đáng lưu ý: HDV nên chuẩn bị áo mưa/ô, túi chống nước cho điện thoại và giấy tờ; nhắc khách trước khi đi.")
    if rain >= 70:
        actions.append("Mưa có xác suất cao: cần chuẩn bị Plan B trong nhà và rà lại thời gian tham quan.")
    if wind >= 30:
        actions.append("Gió mạnh: rà lại các hoạt động trên cao, ven hồ/sông/biển và phương án di chuyển; theo dõi cập nhật trước giờ khởi hành.")
    if water and wind >= 30:
        actions.append("Có hoạt động mặt nước và gió đáng chú ý: không tự ý cho khách lên thuyền/cano khi đơn vị vận hành hoặc cảnh báo an toàn không cho phép.")
    if severe:
        actions.append("Có tín hiệu dông mạnh: ưu tiên an toàn, tránh khu vực trống trải/mặt nước và sẵn sàng dừng hoạt động ngoài trời theo cảnh báo địa phương.")
    if hot:
        actions.append("Nắng nóng: chuẩn bị nước uống, mũ/nón, kem chống nắng và thời gian nghỉ phù hợp.")
    if not rows:
        actions.append("Chưa có dữ liệu dự báo đủ tin cậy; không thể kết luận an toàn. Cần kiểm tra cảnh báo chính thức trước khi khởi hành.")
    elif not all(complete_planning_metrics(row) for row in forecast):
        actions.append("Một số chỉ số hoặc ngày còn thiếu. Kiểm tra lại dự báo và cảnh báo chính thức trước khi khởi hành.")
    elif not actions:
        actions.append("Dữ liệu dự báo hiện có chưa cho thấy tín hiệu rủi ro lớn theo ngưỡng HDVIA; vẫn kiểm tra lại trước giờ khởi hành.")
    return actions


def build_place_intelligence(place: Dict[str, Any], weather: list, text: str = "") -> Dict[str, Any]:
    lat, lon = place.get("lat"), place.get("lon")
    admin = reverse_admin(float(lat), float(lon)) if lat is not None and lon is not None else {"confidence": "UNKNOWN"}
    rows = [row for row in (weather or []) if has_forecast_values(row)]
    updated_at = min((row["fetched_at"] for row in rows if isinstance(row.get("fetched_at"), str)), default=None)
    return {
        "version": VERSION,
        "point": {"name": place.get("name"), "lat": lat, "lon": lon},
        "local_admin": admin,
        "weather_anchor": {"level": "POINT", "fallback_level": "COMMUNE" if admin.get("commune") else None,
                            "label": admin.get("commune") or place.get("name"),
                            "updated_at": updated_at, "refresh_policy": "on_query + scheduled_watch"},
        "guide_actions": guide_actions(str(place.get("name") or ""), weather or [], admin, text),
        "disaster_watch": {
            "status": "DERIVED_WEATHER_RISK" if rows else "UNKNOWN",
            "note": "Kiểm tra cảnh báo thiên tai chính thức từ cơ quan có thẩm quyền trước khi khởi hành.",
        },
    }
