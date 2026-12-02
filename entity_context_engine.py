"""HDVIA 2.4 semantic context/entity disambiguation layer."""
from __future__ import annotations
import re
from typing import Any, Dict, List

VERSION = "2.4.2.3"

TYPE_HINTS = {
    "ADMINISTRATIVE_AREA": ["xã", "phường", "đặc khu", "huyện", "quận", "thành phố", "tp ", "tỉnh", "thị xã", "thị trấn"],
    "RESERVOIR": ["hồ", "hồ chứa", "reservoir"],
    "MOUNTAIN_PEAK": ["đỉnh", "núi", "peak", "summit"],
    "CABLE_CAR": ["cáp treo", "cable car", "gondola"],
    "TOURISM_COMPLEX": ["khu du lịch", "khu nghỉ dưỡng", "quần thể du lịch", "sun world", "hills"],
    "FOOD": ["mỳ quảng", "mì quảng", "cao lầu", "phở", "bún", "bánh", "cơm"],
    "RESTAURANT": ["quán", "nhà hàng", "restaurant", "cafe", "cà phê"],
    "HISTORICAL_PERSON": ["ông hoàng", "nguyễn du", "trương định", "phạm văn đồng", "danh nhân", "nhân vật lịch sử", "nhà thơ"],
    "HISTORICAL_SITE": ["đền thờ", "đền", "di tích", "lăng", "từ đường", "nhà thờ", "khu di tích", "thánh địa"],
    "EVENT": ["lễ hội", "festival", "sự kiện"],
}

RELATION_HINTS = [
    ("cáp treo", "serves", "tourism_access"),
    ("đền thờ", "worships", "historical_person"),
    ("quán", "serves", "food"),
    ("khu du lịch", "located_in", "administrative_area"),
    ("hồ", "located_in", "administrative_area"),
    ("đỉnh", "located_in", "mountain_region"),
]


def norm(s: str) -> str:
    return " ".join(re.findall(r"[\wÀ-ỹĐđ]+", str(s or "").lower(), flags=re.UNICODE))

class EntityContextEngine:
    VERSION = VERSION

    def classify(self, entity: str, question: str = "", entity_type: str | None = None, description: str = "") -> Dict[str, Any]:
        raw = norm(f"{entity} {question} {description}")
        typ = (entity_type or "").upper().strip()
        if not typ:
            # Explicit administrative/site/infrastructure markers win over generic words.
            order = ["ADMINISTRATIVE_AREA","CABLE_CAR","HISTORICAL_SITE","TOURISM_COMPLEX","RESERVOIR","MOUNTAIN_PEAK","RESTAURANT","FOOD","EVENT","HISTORICAL_PERSON"]
            for candidate in order:
                if any(norm(k) in raw for k in TYPE_HINTS[candidate]):
                    typ = candidate
                    break
        amb=self._ambiguity(entity, raw); typ=self._resolve_ambiguous(typ, amb, raw); return {"version": self.VERSION, "entity": entity, "entity_type": typ or "UNKNOWN", "context": self._context(raw), "ambiguity": amb}

    def _resolve_ambiguous(self, typ: str, amb: Dict[str,Any], raw: str) -> str:
        if not amb.get("is_ambiguous"):
            return typ
        if "LIVE_WEATHER" in self._context(raw) or "tour" in raw or "du lịch" in raw or "tham quan" in raw:
            if "TOURISM_COMPLEX" in amb.get("candidate_types",[]): return "TOURISM_COMPLEX"
        if any(x in raw for x in ["xã", "phường", "đặc khu", "huyện", "quận", "tỉnh"]):
            if "ADMINISTRATIVE_AREA" in amb.get("candidate_types",[]): return "ADMINISTRATIVE_AREA"
        if any(x in raw for x in ["lịch sử", "ngày xưa", "trước đây", "thời kỳ", "khác nhau"]):
            if "HISTORICAL_NAME" in amb.get("candidate_types",[]): return "HISTORICAL_NAME"
        return typ

    def _context(self, raw: str) -> List[str]:
        out=[]
        if any(x in raw for x in ["hôm nay","hiện tại","đang mở","đang hoạt động","giờ mở cửa"]): out.append("CURRENT_STATUS")
        if any(x in raw for x in ["thời tiết","mưa","nhiệt độ","dự báo"]): out.append("LIVE_WEATHER")
        if any(x in raw for x in ["lịch sử","ngày xưa","trước đây","thời kỳ","triều","xưa"]): out.append("HISTORICAL")
        if any(x in raw for x in ["đường đi","khoảng cách","di chuyển","từ ","đến "]): out.append("ROUTE")
        if any(x in raw for x in ["ăn","món","ẩm thực","quán"]): out.append("FOOD_OR_DINING")
        return out or ["GENERAL"]

    def _ambiguity(self, entity: str, raw: str) -> Dict[str, Any]:
        # Common names whose interpretation depends on context.
        ambiguous = {"bà nà":["TOURISM_COMPLEX","ADMINISTRATIVE_AREA"],"phú ninh":["RESERVOIR","ADMINISTRATIVE_AREA"],"sài gòn":["HISTORICAL_NAME","ADMINISTRATIVE_AREA"],"huế":["HISTORICAL_NAME","ADMINISTRATIVE_AREA"],"đà nẵng":["HISTORICAL_NAME","ADMINISTRATIVE_AREA"]}
        n=norm(entity)
        opts=ambiguous.get(n)
        return {"is_ambiguous": bool(opts), "candidate_types": opts or [], "resolution_basis": "question_context" if opts else "explicit_or_unambiguous"}
