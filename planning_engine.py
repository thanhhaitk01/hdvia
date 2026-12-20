"""HDVIA 1.90 Journey Planning Engine."""
from __future__ import annotations
from typing import Any, Dict
import math
import re
import unicodedata


def _metric(value, upper=None):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0
            and (upper is None or value <= upper))


class PlanningEngine:
    VERSION="1.90"
    def plan(self, query: str, *, weather: Dict[str, Any] | None=None, route: Dict[str, Any] | None=None, constraints: Dict[str, Any] | None=None) -> Dict[str, Any]:
        weather=weather or {}; route=route or {}; constraints=constraints or {}
        risks=[]; backups=[]; alternatives=[]
        rain=weather.get("max_rain_probability"); wind=weather.get("max_wind_kmh"); severe=weather.get("severe_weather_codes") or []
        valid_rain, valid_wind = _metric(rain, 100), _metric(wind)
        q = unicodedata.normalize("NFC", str(query or "")).casefold()
        weather_requested = bool(re.search(r"\b(?:thời tiết|dự báo|mưa|gió|bão|dông|giông)\b", q))
        if valid_rain and rain>=70: risks.append("RAIN_HIGH"); backups.append("Ưu tiên hoạt động trong nhà hoặc đổi thứ tự điểm tham quan.")
        if valid_wind and wind>=30: risks.append("WIND_HIGH"); backups.append("Kiểm tra điều kiện an toàn trước hoạt động ngoài trời/trên nước.")
        if severe: risks.append("SEVERE_WEATHER"); backups.append("Theo dõi cảnh báo chính thức và không ép lịch trình khi điều kiện không an toàn.")
        if (weather_requested or weather.get("days") or valid_rain or valid_wind) and not (valid_rain and valid_wind):
            risks.append("WEATHER_UNCONFIRMED")
            backups.append("Cập nhật dự báo đúng ngày, đúng điểm và kiểm tra cảnh báo chính thức trước khi quyết định.")
        guest = constraints.get("guest_profile")
        guest = guest if isinstance(guest, dict) else {}
        checks = ["Xác nhận giờ mở cửa, khả năng tiếp nhận đoàn và thời gian di chuyển."]
        if guest.get("elderly") is True or guest.get("mobility_limit") is True:
            checks.append("Xác nhận lối tiếp cận, bậc thang, chỗ nghỉ và quãng đi bộ phù hợp với nhu cầu thực tế của khách.")
        if guest.get("children") is True:
            checks.append("Xác nhận điều kiện phù hợp với trẻ em và thời gian nghỉ của đoàn.")
        objectives = constraints.get("guide_objectives") or []
        if risks or (isinstance(objectives, list) and any(x in objectives for x in ("backup", "optimize"))):
            # Options are conditional suggestions, not confirmed venues or safe routes.
            alternatives.append({"option":"INDOOR", "condition":"Có điểm trong nhà phù hợp, tiếp cận được và di chuyển an toàn.", "benefit":"Giảm thời gian ngoài trời.", "tradeoff":"Có thể thay đổi trải nghiệm và phát sinh thời gian hoặc chi phí.", "checks":list(checks)})
            alternatives.append({"option":"RESCHEDULE", "condition":"Điều kiện và cảnh báo hiện hành cho phép, lịch dịch vụ còn phù hợp.", "benefit":"Có thể giữ nội dung tham quan.", "tradeoff":"Có thể ảnh hưởng các dịch vụ và chặng kế tiếp.", "checks":list(checks)})
            alternatives.append({"option":"DEFER", "condition":"Không xác minh được điều kiện an toàn hoặc có khuyến cáo hoãn.", "benefit":"Ưu tiên an toàn và tránh ép lịch.", "tradeoff":"Có thể phải bỏ hoặc chuyển điểm và xác nhận lại dịch vụ.", "checks":list(checks)})
        decision = "ADJUST" if any(r != "WEATHER_UNCONFIRMED" for r in risks) else ("CHECK" if risks else "KEEP")
        reason = "; ".join(risks) if risks else ("Chưa phát hiện rủi ro từ các chỉ số được cung cấp; không phải xác nhận an toàn." if valid_rain and valid_wind else "Chưa đánh giá điều kiện thời tiết; không phải xác nhận an toàn.")
        return {"version":self.VERSION,"strategy":"constraint_aware","constraints":constraints,"route":route,"weather":weather,"risks":risks,"backup_plans":list(dict.fromkeys(backups)),"decision":decision,"reason":reason,"alternatives":alternatives,"safety_confirmed":False}
