"""HDVIA 1.90 Journey Planning Engine."""
from __future__ import annotations
from typing import Any, Dict, List
class PlanningEngine:
    VERSION="1.90"
    def plan(self, query: str, *, weather: Dict[str, Any] | None=None, route: Dict[str, Any] | None=None, constraints: Dict[str, Any] | None=None) -> Dict[str, Any]:
        weather=weather or {}; route=route or {}; constraints=constraints or {}
        risks=[]; backups=[]
        rain=weather.get("max_rain_probability"); wind=weather.get("max_wind_kmh"); severe=weather.get("severe_weather_codes") or []
        if isinstance(rain,(int,float)) and rain>=70: risks.append("RAIN_HIGH"); backups.append("Ưu tiên hoạt động trong nhà hoặc đổi thứ tự điểm tham quan.")
        if isinstance(wind,(int,float)) and wind>=30: risks.append("WIND_HIGH"); backups.append("Kiểm tra điều kiện an toàn trước hoạt động ngoài trời/trên nước.")
        if severe: risks.append("SEVERE_WEATHER"); backups.append("Theo dõi cảnh báo chính thức và không ép lịch trình khi điều kiện không an toàn.")
        return {"version":self.VERSION,"strategy":"constraint_aware","constraints":constraints,"route":route,"weather":weather,"risks":risks,"backup_plans":list(dict.fromkeys(backups)),"decision":"ADJUST" if risks else "KEEP","reason":"; ".join(risks) if risks else "Chưa phát hiện rủi ro từ dữ liệu thời tiết được cung cấp."}
