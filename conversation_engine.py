"""HDVIA Conversation Intelligence Layer.

Deterministic, provider-neutral conversation understanding for Beta releases.
It does not invent facts: answers are synthesized from the curated knowledge
layer and live Journey Intelligence context, while unknowns are surfaced as such.
"""
from __future__ import annotations
import os, re
from typing import Any, Dict, List, Tuple

from knowledge_layer import search_knowledge
from knowledge_self_healing import KnowledgeSelfHealingEngine, reference_lines
from province_data import PROVINCES_2025
from destination_catalog import DESTINATIONS
from coverage_registry import CATEGORIES, resolve_known_place
from journey_engine.engine import haversine_km
from geo_temporal_intelligence import plan_stop, corridor_candidates, VERSION as GEO_TEMPORAL_VERSION
from entity_resolution import EntityResolver
from api_adapters import OPEN_API_ADAPTER

INTENTS = {
    "WEATHER": ("thời tiết", "mưa", "nhiệt độ", "nắng", "gió", "bão", "dông", "weather"),
    "HISTORY": ("lịch sử", "lịch sử hình thành", "vua", "triều đại", "chiến tranh"),
    "CULTURE": ("văn hóa", "phong tục", "truyền thống", "tập quán", "di sản"),
    "FOOD": ("ẩm thực", "món ăn", "đặc sản", "ăn gì", "quán ăn", "nhà hàng"),
    "GUIDE_SCRIPT": ("thuyết minh", "giới thiệu", "nói với khách", "HDV nên nói gì", "kinh nghiệm dẫn khách", "bài thuyết minh", "kịch bản"),
    "ROUTE": ("lộ trình", "đi bao lâu", "mất bao lâu", "bao lâu để đi", "bao xa", "khoảng cách", "quãng đường", "thời gian di chuyển", "di chuyển", "tuyến"),
    "ITINERARY": ("ngày 1", "ngày 2", "ngày 3", "ngày 4", "ngày 5", "lịch trình", "tour", "hành trình", "phân tích hành trình", "phân tích lịch trình", "đánh giá hành trình", "kiểm tra hành trình", "tối ưu hành trình"),
    "CURRENT_STATUS": ("hôm nay", "hiện tại", "bây giờ", "tình hình hôm nay", "đang mở cửa"),
    "RISK": ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn", "mưa bão", "đường xấu"),
    "PLAN_B": ("plan b", "phương án dự phòng", "thay thế", "nếu trời mưa", "nếu mưa"),
    "TOURIST_PROFILE": ("khách ấn", "khách hàn", "khách nhật", "khách trung", "khách quốc tế", "khách việt", "khách lớn tuổi", "trẻ em"),
    "EXPERIENCE": ("kinh nghiệm", "mẹo", "lưu ý", "nên làm gì", "gợi ý"),
    "DESTINATION": ("có gì", "nổi tiếng", "điểm đến", "tham quan"),
    "KNOWLEDGE_GAP": ("chưa có dữ liệu", "chưa biết", "có nguồn không", "nguồn chính thức", "kiểm chứng"),
    "ECONOMY": ("kinh tế", "ngành kinh tế", "thu nhập", "sản xuất", "làng nghề", "doanh nghiệp"),
    "PEOPLE": ("dân cư", "người dân", "dân số", "cộng đồng", "dân tộc"),
    "GEOGRAPHY": ("địa lý", "vị trí địa lý", "địa hình", "địa hình địa lý"),
    "GEOGRAPHY": ("ở đâu", "địa lý", "vị trí địa lý", "địa hình địa lý"),
    "TOURISM": ("trải nghiệm", "đi đâu", "tham quan gì", "hoạt động du lịch"),
    "ADMIN": ("tỉnh", "thành phố", "hành chính", "địa giới", "đơn vị hành chính", "thuộc vùng", "vùng nào"),
    "RELIGION": ("tôn giáo", "tín ngưỡng", "thờ", "đền", "chùa", "nhà thờ"),
    "NATURE": ("thiên nhiên", "hệ sinh thái", "địa chất", "cảnh quan", "rừng", "hang động", "sông", "núi"),
    "TRANSPORT": ("giao thông", "sân bay", "bến xe", "tàu", "xe", "đường"),
    "SHOPPING": ("mua sắm", "đặc sản mua", "quà", "quà lưu niệm", "chợ", "mua"),
    "FESTIVAL": ("lễ hội", "sự kiện", "sự kiện văn hóa", "festival", "ngày hội"),
    "SUSTAINABILITY": ("du lịch bền vững", "môi trường", "rác thải", "bảo tồn"),
    "ACCOMMODATION": ("khách sạn", "lưu trú", "homestay", "resort", "nghỉ ở đâu", "ở đâu qua đêm"),
    "PRICE": ("giá bao nhiêu", "chi phí", "giá vé", "vé bao nhiêu", "ngân sách", "tốn bao nhiêu"),
    "OPENING_HOURS": ("mở cửa", "đóng cửa", "giờ mở cửa", "giờ tham quan", "giờ hoạt động"),
    "ACCESSIBILITY": ("người cao tuổi", "xe lăn", "trẻ em", "khó đi", "tiếp cận", "accessibility"),
    "ENTRY": ("visa", "thị thực", "nhập cảnh", "xuất nhập cảnh", "hộ chiếu", "hải quan"),
    "SERVICE": ("dịch vụ", "nhà hàng", "restaurant", "hướng dẫn viên", "đón tiễn", "đặt xe", "đặt tour", "đặt vé"),
    "TOURISM_MANAGEMENT": ("quản lý du lịch", "quy định du lịch", "giấy phép", "quy định tham quan", "hạn chế tham quan"),
    "CURRENT_EVENTS": ("sự kiện hôm nay", "sự kiện ngày mai", "đang diễn ra", "diễn ra hôm nay", "lịch sự kiện"),
}

FOLLOWUPS = {
    "WEATHER": ["Ngày nào cần lưu ý nhất?", "Nếu trời mưa thì nên đổi lịch thế nào?", "Có điểm nào phù hợp làm Plan B không?"],
    "HISTORY": ["Có câu chuyện nào hay để kể cho khách?", "Tóm tắt thành bài thuyết minh 3 phút được không?", "Khách quốc tế thường hỏi gì về nơi này?"],
    "CULTURE": ["Có phong tục nào HDV cần lưu ý?", "Điểm văn hóa nào đáng giới thiệu cho khách?", "Có điều gì không nên nói sai khi thuyết minh?"],
    "FOOD": ["Món nào nên giới thiệu cho khách quốc tế?", "Nên kết hợp ẩm thực với lịch trình thế nào?", "Có câu chuyện văn hóa nào gắn với món ăn không?"],
    "GUIDE_SCRIPT": ["Viết bài thuyết minh 3 phút cho điểm này.", "Cho tôi phiên bản dễ nói với khách quốc tế.", "Những câu hỏi khách thường hỏi là gì?"],
    "ROUTE": ["Chặng nào nên ưu tiên?", "Có cần chừa thêm thời gian dự phòng không?", "Nếu có sự cố giao thông thì phương án nào phù hợp?"],
    "ITINERARY": ["Thời tiết 7 ngày ở từng điểm thế nào?", "Lịch trình có điểm nào nên đổi thứ tự không?", "Plan B cho lịch trình này là gì?"],
    "RISK": ["Rủi ro này ảnh hưởng ngày nào?", "HDV nên chuẩn bị gì?", "Phương án thay thế là gì?"],
    "PLAN_B": ["Điểm trong nhà nào có thể thay thế?", "Nếu mưa cả ngày thì nên điều chỉnh ra sao?", "Có phương án ít di chuyển hơn không?"],
    "TOURIST_PROFILE": ["Khách này thường quan tâm điều gì?", "Nên thuyết minh theo cách nào?", "Có lưu ý văn hóa nào cho HDV không?"],
    "EXPERIENCE": ["Lưu ý quan trọng nhất cho HDV là gì?", "Có lỗi thường gặp nào cần tránh?", "Có thể áp dụng vào lịch trình hiện tại thế nào?"],
    "DESTINATION": ["Điểm nổi bật nhất để giới thiệu là gì?", "Có câu chuyện nào hay để thuyết minh về điểm này?", "Món ăn và trải nghiệm nào nên kết hợp?"],
    "ECONOMY": ["Ngành kinh tế nào nổi bật ở địa phương này?", "Thông tin kinh tế nào HDV có thể giới thiệu an toàn cho khách?"],
    "PEOPLE": ["Cộng đồng nào sinh sống và tạo nên bản sắc địa phương?", "Có lưu ý văn hóa nào khi giới thiệu về cộng đồng này?"],
    "ADMIN": ["Địa phương này thuộc vùng nào?", "Có thông tin hành chính nào cần xác minh trước khi thuyết minh?"],
    "RELIGION": ["Địa điểm tín ngưỡng này có ý nghĩa gì?", "HDV cần lưu ý gì khi giới thiệu không gian tôn giáo?"],
    "NATURE": ["Giá trị tự nhiên nổi bật là gì?", "Có yếu tố bảo tồn nào HDV cần lưu ý?"],
    "TRANSPORT": ["Có những cách di chuyển nào phù hợp?", "Thông tin giao thông nào cần dữ liệu LIVE trước khi tư vấn?"],
    "SHOPPING": ["Đặc sản nào có thể giới thiệu?", "Khi tư vấn mua sắm cần xác minh giá và nguồn gốc thế nào?"],
    "FESTIVAL": ["Lễ hội hoặc sự kiện nào nổi bật?", "Thông tin thời gian tổ chức cần xác minh từ nguồn nào?"],
    "CURRENT_EVENTS": ["Sự kiện nào đang diễn ra tại địa phương?", "Thông báo mới nhất từ ban tổ chức là gì?", "Sự kiện có ảnh hưởng đến giao thông hoặc lịch tham quan không?"],
    "SUSTAINABILITY": ["HDV nên hướng dẫn khách du lịch có trách nhiệm thế nào?", "Có điểm nào cần lưu ý về bảo tồn và môi trường?"],
}


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\wÀ-ỹĐđ→>\- ]+", " ", (s or "").lower()).split())


def _clean_user_answer(lines: List[str]) -> List[str]:
    """Hide internal reasoning/retrieval terminology from the user-facing answer.

    Internal metadata, provenance, routing and evidence remain available in the
    structured response for QA/audit, but the visible answer contains only the
    useful travel result and a short data-availability note when necessary.
    """
    out = []
    hidden_fragments = (
        "discovery", "đối chiếu nguồn", "trạng thái nguồn",
        "kho tri thức", "warehouse", "retrieval", "routing boundary",
        "knowledge boundary", "domain boundary", "coverage registry",
        "source registry", "smart knowledge acquisition", "ai connect",
        "candidate", "external provider", "provider error", "provider",
        "query contract", "knowledge evidence", "self-healing",
    )
    process_prefixes = (
        "hdvia đã nhận diện", "hdvia vừa tự bổ sung", "hdvia đã dùng dữ liệu",
        "hdvia đã tạo", "hdvia đã hiểu câu hỏi", "hdvia đã đăng ký",
        "hdvia đã liên kết", "hdvia đã gọi", "hdvia có", "hdvia vừa",
        "hdvia đã tìm thấy", "hdvia nhận diện",
    )
    internal_line_markers = (
        "kho tri thức hiện tại", "kho dữ liệu", "coverage", "registry nguồn",
        "registry tri thức", "chế độ kiểm chứng", "tri thức đã xác minh",
        "nguồn dữ liệu đủ tin cậy", "nguồn chính thức đủ dữ liệu",
        "được định tuyến", "đã được định tuyến", "data live", "live trong ngữ cảnh",
        "nguồn thời tiết", "domain boundary", "knowledge boundary",
        "source registry", "coverage registry", "smart knowledge acquisition",
        "ai connect", "candidate",
    )
    for raw in lines:
        line = str(raw or "").strip()
        low = _norm(line)
        if not line:
            continue
        if any(fragment in low for fragment in hidden_fragments) or any(marker in low for marker in internal_line_markers):
            continue
        if any(low.startswith(prefix) for prefix in process_prefixes):
            line = re.sub(
                r"^HDVIA\s+(đã\s+nhận\s+diện|đã\s+dùng\s+dữ\s+liệu|đã\s+tạo|đã\s+hiểu\s+câu\s+hỏi)\s*",
                "",
                line,
                flags=re.IGNORECASE,
            ).strip()
            if not line:
                continue
        if low.startswith("chức năng đã được định tuyến đúng"):
            continue
        if low.startswith("hdvia vừa tự bổ sung dữ liệu tham khảo"):
            continue
        out.append(line)
    return out


def _requires_verified_detail(query: str, intent: str) -> bool:
    """Detect questions whose answer would require a specific verified fact.

    Destination metadata (overview/history/culture) is useful for orientation, but
    it must not be presented as an answer to a request for an exact event, year,
    person, date, number, or other pinpoint fact when no curated source supports it.
    """
    q=_norm(query)
    if intent not in ("HISTORY", "CULTURE", "GENERAL_QA", "GUIDE_SCRIPT"):
        return False
    patterns=(
        r"\bnăm\s+\d{3,4}\b", r"\bngày\s+\d{1,2}[/-]\d{1,2}\b",
        r"\bai\s+(là|đã|từng)\b", r"\bbao nhiêu\b", r"\bsố liệu\b",
        r"\btrận\b", r"\bhiệp định\b", r"\bsự kiện\b", r"\bnhân vật\b",
        r"\bchính xác\b", r"\btheo nguồn\b", r"\bnguồn chính thức\b"
    )
    return any(re.search(p, q) for p in patterns)


class ConversationIntelligenceEngine:
    VERSION = "1.3.0-contextual-reasoning-brain"

    def __init__(self, external_enricher=None):
        self.external_enricher = external_enricher

    def set_external_enricher(self, external_enricher):
        self.external_enricher = external_enricher

    def detect_intents(self, query: str) -> List[str]:
        """Detect intents by evidence and rank the user's actual request first."""
        q = _norm(query)
        scores: Dict[str, int] = {}
        for intent, terms in INTENTS.items():
            score = sum(1 + (1 if len(term.split()) > 1 else 0) for term in terms if term in q)
            if score:
                scores[intent] = score
        boosts = {
            "ITINERARY": ("lập lịch trình", "lập hành trình", "phân tích hành trình", "phân tích lịch trình", "tối ưu hành trình", "kiểm tra hành trình"),
            "ROUTE": ("mất bao lâu", "bao lâu để đi", "bao xa", "khoảng cách", "quãng đường", "đi từ"),
            "WEATHER": ("thời tiết", "có mưa không", "mưa không", "nhiệt độ", "gió thế nào", "dự báo"),
            "CURRENT_STATUS": ("hôm nay thế nào", "hôm nay ra sao", "hiện tại thế nào", "bây giờ thế nào", "tình hình hôm nay"),
            "PLAN_B": ("nếu mưa", "nếu trời mưa", "plan b", "phương án dự phòng", "phương án thay thế"),
            "RISK": ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn"),
        }
        for intent, markers in boosts.items():
            if any(marker in q for marker in markers):
                scores[intent] = scores.get(intent, 0) + 4

        # A compact route brief such as "Đà Nẵng - Hội An - Huế 3 ngày"
        # is still an itinerary request even when it contains none of the
        # explicit words "lịch trình" or "hành trình". Treat duration +
        # multiple recognized places as a strong itinerary signal.
        duration_match = re.search(r"\b\d{1,2}\s*(?:ngày|days?)\b", q)
        place_count = len(self.resolve_places(query))
        if duration_match and place_count >= 2:
            scores["ITINERARY"] = scores.get("ITINERARY", 0) + 6

        if not scores:
            return ["GENERAL_QA"]
        order={name:i for i,name in enumerate(INTENTS)}
        ranked=[k for k,_ in sorted(scores.items(), key=lambda kv:(-kv[1], order[kv[0]]))]
        if self.resolve_places(query) and "DESTINATION" not in ranked and not any(x in ranked for x in ("ITINERARY","WEATHER","CURRENT_STATUS","ROUTE","PLAN_B","RISK")):
            ranked.append("DESTINATION")
        return ranked[:4]

    def _primary_intent(self, query: str, intents: List[str]) -> str:
        """Choose the user's requested action, not incidental context words."""
        q=_norm(query)

        # Generic definition requests must be resolved before broad subject
        # keywords (for example, "di sản văn hóa là gì" contains "văn hóa"
        # but asks for a definition, not a destination/culture dossier).
        concept_patterns = (
            r"^(di sản|văn hóa|du lịch bền vững|du lịch cộng đồng|di sản văn hóa|di sản thiên nhiên)\s+(là gì|nghĩa là gì|được hiểu là gì)\s*[?]*$",
        )
        if any(re.search(p, q) for p in concept_patterns):
            return "GENERAL_QA"

        # Action intent takes precedence over incidental weather wording.
        # "Nếu Huế mưa thì đưa khách đi đâu?" is a Plan B request.
        if re.search(r"\bnếu\b.*\bmưa\b", q) and any(x in q for x in ("đi đâu", "đưa khách", "thay thế", "phương án", "plan b")):
            return "PLAN_B"

        # Hard semantic anchors: these task phrases are authoritative even if
        # the ranked intent list is incomplete because of an alias/normalization
        # edge case. This keeps the answer layer from falling back to GENERAL_QA.
        hard_subject_rules=(
            ("GUIDE_SCRIPT", ("thuyết minh", "hdv nên nói gì", "kinh nghiệm dẫn khách", "nói với khách", "bài thuyết minh", "kịch bản")),
            ("HISTORY", ("lịch sử", "triều đại", "vua", "chiến tranh")),
            ("CULTURE", ("văn hóa", "phong tục", "truyền thống", "tập quán")),
            ("FOOD", ("ẩm thực", "đặc sản", "món ăn", "món gì", "món nào", "ăn gì")),
            ("NATURE", ("địa hình", "địa chất", "cảnh quan", "hệ sinh thái")),
            ("TOURISM", ("điểm tham quan", "tham quan gì", "trải nghiệm", "hoạt động du lịch")),
        )
        for intent, markers in hard_subject_rules:
            if any(m in q for m in markers):
                return intent

        rules=(
            ("PLAN_B", ("nếu mưa", "nếu trời mưa", "plan b", "phương án dự phòng", "phương án thay thế", "mưa thì nên đưa khách đi đâu")),
            ("ITINERARY", ("phân tích hành trình", "phân tích lịch trình", "đánh giá hành trình", "kiểm tra hành trình", "tối ưu hành trình", "lập lịch trình", "lập hành trình")),
            ("ROUTE", ("mất bao lâu", "bao lâu để đi", "khoảng cách", "quãng đường", "bao xa", "thời gian di chuyển", "đi từ", "lộ trình")),
            ("RISK", ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn", "đường xấu")),
            ("WEATHER", ("thời tiết", "có mưa không", "mưa không", "nhiệt độ", "gió", "bão", "dự báo")),
            ("PRICE", ("giá bao nhiêu", "chi phí", "giá vé", "vé bao nhiêu", "ngân sách")),
            ("CURRENT_EVENTS", ("sự kiện hôm nay", "sự kiện ngày mai", "đang diễn ra", "diễn ra hôm nay", "lịch sự kiện")),
            ("CURRENT_STATUS", ("hôm nay", "hiện tại", "bây giờ", "tình hình hôm nay")),
        )
        for intent,markers in rules:
            if intent in intents and any(m in q for m in markers):
                return intent
        # Generic concept questions are definition requests, not destination
        # requests. Answer the concept itself instead of retrieving unrelated place
        # summaries merely because a broad culture keyword is present.
        concept_patterns = (
            r"^(di sản|văn hóa|du lịch bền vững|du lịch cộng đồng|di sản văn hóa|di sản thiên nhiên)\s+(là gì|nghĩa là gì|được hiểu là gì)\s*[?]*$",
        )
        if any(re.search(p, q) for p in concept_patterns):
            return "GENERAL_QA"

        # Explicit knowledge subjects outrank incidental destination/weather context.
        # Keep precise tourism task phrases ahead of broad destination context.
        explicit_subject_rules=(
            ("GUIDE_SCRIPT", ("thuyết minh", "HDV nên nói gì", "kinh nghiệm dẫn khách", "nói với khách", "bài thuyết minh", "kịch bản")),
            ("NATURE", ("địa hình", "địa chất", "cảnh quan", "hệ sinh thái")),
            ("TOURISM", ("điểm tham quan", "tham quan gì", "trải nghiệm", "hoạt động du lịch")),
        )
        for intent, markers in explicit_subject_rules:
            if intent in intents and any(m in q for m in markers):
                return intent

        subject_rules=(
            ("HISTORY", ("lịch sử", "triều đại", "vua", "chiến tranh")),
            ("FESTIVAL", ("sự kiện văn hóa", "lễ hội", "festival", "ngày hội")),
            ("CULTURE", ("văn hóa", "phong tục", "truyền thống", "tập quán")),
            ("FOOD", ("ẩm thực", "đặc sản", "món ăn", "ăn gì")),
            ("ACCOMMODATION", ("khách sạn", "lưu trú", "homestay", "resort", "nghỉ ở đâu")),
            ("PRICE", ("giá bao nhiêu", "chi phí", "giá vé", "vé bao nhiêu", "ngân sách")),
            ("OPENING_HOURS", ("mở cửa", "đóng cửa", "giờ mở cửa", "giờ tham quan")),
            ("ACCESSIBILITY", ("xe lăn", "người cao tuổi", "trẻ em", "khó đi", "tiếp cận")),
            ("ENTRY", ("visa", "thị thực", "nhập cảnh", "xuất nhập cảnh", "hộ chiếu")),
            ("SERVICE", ("dịch vụ", "đón tiễn", "đặt xe", "đặt tour", "đặt vé")),
            ("TOURISM_MANAGEMENT", ("quy định du lịch", "giấy phép", "quy định tham quan", "hạn chế tham quan")),
            ("CURRENT_EVENTS", ("sự kiện hôm nay", "sự kiện ngày mai", "đang diễn ra", "lịch sự kiện")),
            ("ECONOMY", ("kinh tế", "ngành kinh tế", "thu nhập", "sản xuất", "làng nghề", "doanh nghiệp")),
            ("PEOPLE", ("con người", "dân cư", "người dân", "dân số", "cộng đồng", "dân tộc")),
            ("GEOGRAPHY", ("ở đâu", "địa lý", "vị trí địa lý", "địa hình", "địa hình địa lý")),
            ("TOURISM", ("trải nghiệm", "đi đâu", "tham quan gì", "hoạt động du lịch")),
            ("ADMIN", ("hành chính", "địa giới", "đơn vị hành chính", "thuộc vùng", "thuộc tỉnh", "thuộc thành phố")),
            ("RELIGION", ("tôn giáo", "tín ngưỡng", "thờ", "đền", "chùa", "nhà thờ")),
            ("NATURE", ("thiên nhiên", "hệ sinh thái", "địa chất", "cảnh quan", "rừng", "hang động", "sông", "núi")),
            ("TRANSPORT", ("giao thông", "sân bay", "bến xe", "tàu", "xe", "đường")),
            ("SHOPPING", ("mua sắm", "quà lưu niệm", "chợ", "mua gì")),
            ("FESTIVAL", ("lễ hội", "sự kiện", "festival", "ngày hội")),
            ("SUSTAINABILITY", ("du lịch bền vững", "môi trường", "rác thải", "bảo tồn")),
        )
        for intent,markers in subject_rules:
            if intent in intents and any(m in q for m in markers):
                return intent
        # Explicit destination requests outrank incidental audience context.
        if "GEOGRAPHY" in intents and any(m in q for m in ("ở đâu", "vị trí", "địa lý")):
            return "GEOGRAPHY"
        if "DESTINATION" in intents and any(m in q for m in ("có gì", "nổi bật", "điểm đến")):
            return "DESTINATION"
        # Audience/profile requests win when the user asks what that group should notice/do.
        if "TOURIST_PROFILE" in intents and any(m in q for m in ("khách ấn", "khách hàn", "khách nhật", "khách trung", "khách quốc tế", "khách việt")) and any(m in q for m in ("lưu ý", "quan tâm", "phù hợp", "nên giới thiệu", "nên thuyết minh")):
            return "TOURIST_PROFILE"
        return intents[0] if intents else "GENERAL_QA"

    def resolve_places(self, query: str) -> List[Dict[str, Any]]:
        q = _norm(query)
        found=[]; seen=set()
        # Longest-match registry covers all 34 current province records, tourism hubs
        # and catalogued landmarks while preserving the distinction between a
        # recognized name and a place for which detailed facts are actually curated.
        for item in resolve_known_place(q):
            key=_norm(item.get("name"))
            if key in seen: continue
            seen.add(key)
            found.append(item)

        # IMPORTANT: recognition must not stop at the curated registry boundary.
        # If a legitimate tourism place is missing from the local registry, resolve
        # it against Wikidata/Wikipedia so the answer layer can immediately acquire
        # reference knowledge instead of replying only "đã nhận diện nhưng chưa có dữ liệu".
        # A broad city match must not hide a more specific landmark in the
        # user's question. For phrases such as "Nhà hát Lớn Hà Nội có gì",
        # resolve the complete query against the external entity layer even when
        # "Hà Nội" is already present in the local registry.
        specific_place_markers = (
            "nhà hát", "bảo tàng", "chùa", "đền", "nhà thờ", "cầu ",
            "làng ", "hang ", "thác ", "núi ", "bãi biển", "vịnh ",
            "phố cổ", "hoàng thành", "cố đô", "tháp ", "công viên",
        )
        should_resolve_specific = any(marker in q for marker in specific_place_markers)
        if q and (not found or should_resolve_specific):
            try:
                resolved = EntityResolver(OPEN_API_ADAPTER).resolve(query)
                if resolved.get("confidence") in {"HIGH", "MEDIUM"} and resolved.get("wikidata"):
                    name = str(resolved.get("canonical_name") or
                               (resolved.get("wikidata") or {}).get("label") or "").strip()
                    if name and _norm(name) not in seen:
                        found.insert(0, {
                            "name": name,
                            "canonical_name": name,
                            "entity_type": "PLACE",
                            "entity_resolution": resolved,
                            "province": "",
                            "region": "",
                        })
            except Exception:
                # External resolution is additive; the normal registry path remains
                # fully functional if the provider is unavailable.
                pass
        return found[:8]

    def _query_contract(self, query: str, primary: str, places: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Convert a natural-language request into a small executable contract.

        The contract is intentionally transparent and deterministic so the engine
        can prove which part of the question it answered and which context it used.
        """
        q = _norm(query)
        requested = []
        markers = {
            "weather": ("thời tiết", "mưa", "nhiệt độ", "gió", "bão", "dự báo"),
            "distance": ("khoảng cách", "quãng đường", "bao lâu", "di chuyển"),
            "history": ("lịch sử", "triều đại", "vua", "chiến tranh"),
            "culture": ("văn hóa", "phong tục", "truyền thống", "di sản"),
            "food": ("ẩm thực", "đặc sản", "món ăn", "ăn gì"),
            "script": ("thuyết minh", "kịch bản", "nói với khách", "giới thiệu"),
            "risk": ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn"),
            "plan_b": ("plan b", "nếu mưa", "phương án dự phòng", "thay thế"),
            "current": ("hôm nay", "hiện tại", "bây giờ", "đang diễn ra"),
        }
        for key, vals in markers.items():
            if any(v in q for v in vals):
                requested.append(key)
        day_refs = sorted(set(int(x) for x in re.findall(r"ngày\s*(\d{1,2})", q)))
        duration = re.search(r"\b(\d{1,2})\s*(?:ngày|days?)\b", q)
        return {
            "primary": primary,
            "requested_dimensions": requested or [primary.lower()],
            "places": [p.get("name") for p in places],
            "place_count": len(places),
            "days_mentioned": day_refs,
            "duration_days": int(duration.group(1)) if duration else None,
            "answer_scope": "requested_only",
            "preserve_all_places": len(places) > 1,
        }

    def _source_class(self, item: Dict[str, Any]) -> str:
        status = str(item.get("status", "VERIFIED")).upper()
        if item.get("source") == "HDVIA Destination Catalog":
            return "CURATED_CATALOG"
        if status == "REFERENCE" or item.get("source_type") == "editorial_reference":
            return "EDITORIAL_REFERENCE"
        if status == "DISCOVERY_SOURCE":
            return "DISCOVERY"
        return "VERIFIED_SOURCE"

    def predict_questions(self, query: str, intents: List[str] | None = None, places: List[Dict[str, Any]] | None = None) -> List[str]:
        intents = intents or self.detect_intents(query)
        places = places or self.resolve_places(query)
        place = " – ".join(p["name"] for p in places[:3]) if places else "điểm đến này"
        out=[]
        # Follow-ups are a continuation of the current topic, not a new
        # recommendation feed. Using every detected intent here can mix domains
        # (for example HISTORY + WEATHER) and make the next click feel unrelated.
        # The ranked primary intent is the conversation anchor.
        primary_intent = self._primary_intent(query, intents)
        active_intents = [primary_intent]
        for intent in active_intents:
            for q in FOLLOWUPS.get(intent, []):
                # A follow-up suggestion must be self-contained. The previous
                # answer may have established the destination/context, but the
                # browser POST only sends the clicked suggestion text. If the
                # suggestion omits that anchor, the next request can be routed
                # as an unrelated generic question. Bind the suggestion to the
                # same place(s) before rendering it.
                if place:
                    q=q.replace("điểm này", place).replace("nơi này", place).replace("điểm đến này", place)
                    normalized_q=_norm(q)
                    if not any(_norm(p.get("name","")) in normalized_q for p in places if p.get("name")):
                        q=f"Về {place}, {q[0].lower()+q[1:] if q else q}"
                out.append(q)
        if not out:
            out=[f"{place} có gì nổi bật?", f"Về {place}, có câu chuyện nào hay để thuyết minh?", f"Thời tiết 7 ngày tới tại {place} thế nào?"]
        # Stable dedupe.
        return list(dict.fromkeys(out))[:6]

    def _answer_scope(self, primary: str, places: List[Dict[str, Any]], query: str) -> Dict[str, Any]:
        """Declare the exact job and data boundaries before synthesis.

        This makes the routing contract explicit: one primary job, optional supporting
        jobs, all recognized places preserved, and no unrelated domain expansion.
        """
        needs = {
            "WEATHER": ["weather_live"], "CURRENT_STATUS": ["weather_live", "alerts_live"],
            "HISTORY": ["knowledge_history"], "CULTURE": ["knowledge_culture"],
            "FOOD": ["knowledge_food", "service_live"], "GUIDE_SCRIPT": ["knowledge", "guide_context"],
            "ROUTE": ["route_engine"], "ITINERARY": ["journey_engine", "route_engine", "weather_live", "alerts_live"],
            "RISK": ["alerts_live", "weather_live", "journey_engine"], "PLAN_B": ["backup_engine", "weather_live", "journey_engine"],
            "TOURIST_PROFILE": ["tourist_profile", "knowledge"], "DESTINATION": ["destination_catalog", "knowledge"],
            "ADMIN": ["admin_registry"], "RELIGION": ["knowledge_religion"], "NATURE": ["knowledge_nature"],
            "SHOPPING": ["knowledge_shopping", "service_live"], "FESTIVAL": ["event_registry", "official_source"],
            "SUSTAINABILITY": ["knowledge_sustainability"], "ACCOMMODATION": ["accommodation_registry", "service_live"],
            "PRICE": ["official_price_or_service_live"], "OPENING_HOURS": ["official_hours_or_service_live"],
            "ACCESSIBILITY": ["destination_accessibility", "service_live"], "ENTRY": ["official_entry_rules"],
            "SERVICE": ["service_registry", "service_live"], "TOURISM_MANAGEMENT": ["official_regulation"],
            "CURRENT_EVENTS": ["event_registry", "official_source"], "ECONOMY": ["knowledge_economy"],
            "PEOPLE": ["knowledge_people"], "TRANSPORT": ["transport_registry", "transport_live"],
            "GEOGRAPHY": ["geography_registry"], "TOURISM": ["destination_catalog", "knowledge"],
        }.get(primary, ["knowledge_search"])
        return {
            "primary_job": primary,
            "places": [p.get("name") for p in places],
            "place_count": len(places),
            "data_needs": needs,
            "response_rule": "answer_only_requested_scope",
            "no_unrelated_expansion": True,
        }

    def _journey_context_places(self, journey: Dict[str, Any] | None) -> List[Dict[str, Any]]:
        """Recover active Journey places for elliptical follow-up questions."""
        if not isinstance(journey, dict):
            return []
        out=[]; seen=set()
        for item in journey.get("places") or []:
            if not isinstance(item, dict):
                continue
            name=str(item.get("name") or item.get("canonical_name") or "").strip()
            if not name or _norm(name) in seen:
                continue
            seen.add(_norm(name))
            out.append(item)
        if out:
            return out[:8]
        for day in journey.get("days") or []:
            if not isinstance(day, dict):
                continue
            for key in ("place", "destination", "name"):
                name=str(day.get(key) or "").strip()
                if name and _norm(name) not in seen:
                    seen.add(_norm(name))
                    out.append({"name":name})
                    break
        return out[:8]
    def answer(self, query: str, *, journey: Dict[str, Any] | None = None) -> Dict[str, Any]:
        q=(query or "").strip()
        qn=_norm(q)
        intents=self.detect_intents(q)
        places=self.resolve_places(q)
        # Explicit Journey context is authoritative for an elliptical follow-up.
        # A clicked suggestion may contain only the new question text, so recover
        # the active tour's places before knowledge retrieval.
        contextual_places=self._journey_context_places(journey)
        if not places and contextual_places:
            places=contextual_places
        primary=self._primary_intent(q, intents)
        scope=self._answer_scope(primary, places, q)
        knowledge_query=q
        if contextual_places and not self.resolve_places(q):
            context_names=" ".join(str(p.get("name") or "") for p in contextual_places[:4]).strip()
            if context_names:
                knowledge_query=f"{q} {context_names}".strip()
        # Primary intent is selected by the evidence-ranked router above.
        lines=[]; sources=[]; confidence="LOW"
        data_status="UNKNOWN"

        # Short conceptual definitions must answer the concept directly. Do not
        # fall through to destination retrieval, because "di sản là gì" asks for
        # meaning/scope rather than a place-specific description.
        concept_answers = {
            "di sản": (
                "Di sản là những giá trị vật chất hoặc phi vật thể có giá trị về lịch sử, văn hóa, khoa học hoặc xã hội, được cộng đồng trân trọng, gìn giữ và truyền lại cho các thế hệ sau.",
                "Có thể hiểu đơn giản: di sản là những giá trị được kế thừa từ quá khứ và có ý nghĩa cần được bảo tồn, phát huy trong hiện tại và tương lai."
            ),
            "di sản văn hóa": (
                "Di sản văn hóa là những giá trị văn hóa do con người tạo ra, được lưu truyền qua các thế hệ và có ý nghĩa về lịch sử, văn hóa hoặc xã hội.",
                "Di sản văn hóa gồm hai nhóm lớn: di sản văn hóa vật thể và di sản văn hóa phi vật thể."
            ),
            "di sản thiên nhiên": (
                "Di sản thiên nhiên là những khu vực hoặc yếu tố tự nhiên có giá trị nổi bật về khoa học, bảo tồn, thẩm mỹ hoặc địa chất – địa mạo, được bảo vệ và gìn giữ cho các thế hệ sau.",
                "Ví dụ có thể gồm các hệ sinh thái, cảnh quan, địa chất hoặc địa mạo có giá trị nổi bật."
            ),
            "văn hóa": (
                "Văn hóa là tổng thể những giá trị vật chất và tinh thần do con người tạo ra, cùng cách sống, ứng xử, tập quán, tín ngưỡng, nghệ thuật và tri thức được hình thành và truyền lại trong cộng đồng.",
                "Với HDV, có thể hiểu văn hóa là cách một cộng đồng sống, suy nghĩ, ứng xử và tạo ra những giá trị riêng."
            ),
            "du lịch bền vững": (
                "Du lịch bền vững là cách phát triển và tổ chức du lịch nhằm đáp ứng nhu cầu của du khách hiện tại nhưng vẫn bảo vệ tài nguyên, môi trường, văn hóa và lợi ích của cộng đồng địa phương cho tương lai.",
                "Mục tiêu là cân bằng giữa trải nghiệm của du khách, hiệu quả kinh tế, bảo tồn tài nguyên và lợi ích của người dân địa phương."
            ),
            "du lịch cộng đồng": (
                "Du lịch cộng đồng là hình thức du lịch có sự tham gia và hưởng lợi trực tiếp của cộng đồng địa phương, đồng thời gắn với việc gìn giữ văn hóa, đời sống và tài nguyên của nơi đó.",
                "Điểm quan trọng là người dân địa phương không chỉ là đối tượng được giới thiệu mà còn tham gia vào việc tạo ra và hưởng lợi từ hoạt động du lịch."
            ),
        }
        concept_key = re.sub(r"\s+(?:là gì|nghĩa là gì|được hiểu là gì)\s*$", "", _norm(q)).strip()
        if primary == "GENERAL_QA" and concept_key in concept_answers:
            lines.extend(concept_answers[concept_key])
            confidence="HIGH"; data_status="VERIFIED"; sources.append("HDVIA Concept Knowledge")

        # Current events are time-sensitive. Do not answer them from undated
        # destination summaries or old catalogue text.
        if primary == "CURRENT_EVENTS":
            event_places = places or contextual_places
            place_label = " – ".join(str(p.get("name")) for p in event_places[:3] if p.get("name")) or "địa phương này"
            lines.append(f"Hiện chưa có thông tin sự kiện mới nhất được xác minh cho {place_label}.")
            lines.append("Để tránh cung cấp lịch đã cũ hoặc sai, cần đối chiếu thông báo mới nhất từ ban tổ chức, cơ quan quản lý điểm đến hoặc cổng thông tin địa phương.")
            lines.append("Không nên chốt giờ diễn ra, địa điểm tổ chức hoặc ảnh hưởng giao thông khi chưa có thông báo còn hiệu lực.")
            confidence="LOW"; data_status="UNKNOWN"
            sources.append("HDVIA Current Events Verification Guard")

        # Route questions without a Journey context can still be useful when two
        # curated places have coordinates. This is deliberately labelled ESTIMATE
        # because it is straight-line distance, not live road routing or traffic.
        if primary == "ROUTE" and len(places) >= 2:
            a, b = places[0], places[1]
            ac = a.get("catalog") or a; bc = b.get("catalog") or b
            if ac.get("lat") is not None and ac.get("lon") is not None and bc.get("lat") is not None and bc.get("lon") is not None:
                # First attempt real road routing. If the provider is unavailable,
                # retain a clearly labelled geographic estimate rather than inventing
                # a road distance.
                route_result = {}
                try:
                    from public_apis import route as live_route
                    route_result = live_route(f"{float(ac['lon'])},{float(ac['lat'])};{float(bc['lon'])},{float(bc['lat'])}") or {}
                except Exception:
                    route_result = {}
                rt = plan_stop(a,b,route_result=route_result,places=[x.get("catalog") or x for x in DESTINATIONS])
                if rt.get("distance_type") == "LIVE_ROAD_ROUTE":
                    lines.append(f"{a['name']} → {b['name']}: khoảng {rt['distance_km']:.0f} km theo tuyến đường bộ hiện có, thời gian định tuyến khoảng {rt['duration_minutes']//60} giờ {rt['duration_minutes']%60:02d} phút.")
                    confidence="HIGH"; data_status="LIVE"; sources.append("HDVIA Route Intelligence / OSRM")
                else:
                    lines.append(f"{a['name']} → {b['name']}: khoảng cách địa lý {rt['straight_line_km']:.0f} km; đây không phải số km đường bộ LIVE vì chưa lấy được tuyến đường bộ.")
                    confidence="MEDIUM"; data_status="ESTIMATE"; sources.append("HDVIA Geo-Temporal Intelligence")
                if rt.get("corridor_candidates"):
                    names=[x.get("name") for x in rt["corridor_candidates"][:5] if x.get("name")]
                    if names:
                        lines.append("Các điểm nằm gần hành lang tuyến để cân nhắc: " + " → ".join(names) + ".")
                # Detect practical stop planning language even when the primary intent
                # is ROUTE. The answer remains concise but exposes the computed stop window.
                if any(k in qn for k in ("ăn trưa","ăn sáng","ăn tối","nghỉ trưa","điểm nghỉ","dừng nghỉ")):
                    rt2=plan_stop(a,b,departure=None,stop_hour=12.0,route_result=route_result,places=[x.get("catalog") or x for x in DESTINATIONS])
                    cand=[x.get("name") for x in rt2.get("corridor_candidates",[])[:4] if x.get("name")]
                    if cand:
                        lines.append("Nếu cần bố trí ăn trưa, AI sẽ ưu tiên vùng gần hành lang tuyến và mốc giữa hành trình; cần kiểm tra nhà hàng/xe/bãi đỗ LIVE trước khi chốt điểm cụ thể.")
                        lines.append("Khu vực/điểm tham chiếu gần hành lang: " + ", ".join(cand) + ".")
        elif primary == "PLAN_B" and not journey:
            if places:
                lines.append(f"Với {places[0]['name']}, chưa có đủ dữ liệu thời tiết và lịch trình để chốt một điểm thay thế cụ thể.")
                lines.append("Không tự bịa tên điểm thay thế khi chưa có dữ liệu. Phương án an toàn trước mắt: ưu tiên điểm tham quan trong nhà hoặc hoạt động ít phụ thuộc thời tiết, đồng thời rút ngắn quãng di chuyển nếu mưa kéo dài.")
                lines.append("Khi có lịch trình + dự báo, HDVIA sẽ ưu tiên phương án theo thời gian di chuyển, mức rủi ro và khả năng phục vụ đoàn.")
                confidence="MEDIUM"; data_status="UNKNOWN"; sources.append("HDVIA Plan B Safety Guard")
        elif primary == "TOURIST_PROFILE" and not journey:
            profile_terms = [x for x in ("khách Ấn Độ", "khách Hàn", "khách Nhật", "khách Trung Quốc", "khách quốc tế") if x in qn]
            profile_name = profile_terms[0] if profile_terms else "nhóm khách này"
            if places:
                lines.append(f"Với {profile_name} tại {places[0]['name']}, hiện chưa có đủ thông tin về đoàn để đưa ra khuyến nghị thật sự phù hợp.")
                lines.append("Không nên suy đoán khẩu vị, tôn giáo hoặc hành vi của khách chỉ từ quốc tịch; cần biết đặc điểm thực tế của đoàn.")
                confidence="MEDIUM"; data_status="UNKNOWN"; sources.append("HDVIA Tourist Profile Safety Guard")

        if journey:
            if primary == "CURRENT_STATUS" and journey.get("weather"):
                status_lines=[]
                for place, forecast in journey["weather"].items():
                    first=next((d for d in forecast if isinstance(d,dict)), None)
                    if not first:
                        continue
                    condition=first.get("condition") or "Chưa có dữ liệu"
                    temp=[]
                    if isinstance(first.get("tmin"),(int,float)): temp.append(f"thấp {first['tmin']:.0f}°C")
                    if isinstance(first.get("tmax"),(int,float)): temp.append(f"cao {first['tmax']:.0f}°C")
                    rain=first.get("rain")
                    rain_text=f", xác suất mưa {rain}%" if isinstance(rain,(int,float)) else ""
                    status_lines.append(f"{place}: {condition}{', ' + ', '.join(temp) if temp else ''}{rain_text}.")
                if status_lines:
                    lines.append("Tình hình hôm nay:")
                    lines.extend(status_lines)
                    if journey.get("risks"):
                        lines.append("Cảnh báo: " + "; ".join(f"{r.get('place')}: {r.get('level')}" for r in journey["risks"][:4]) + ".")
                    confidence="HIGH"; data_status="LIVE"; sources.append("Journey Intelligence / Weather")
            elif primary == "WEATHER" and journey.get("weather"):
                weather_lines=[]
                for place, forecast in journey["weather"].items():
                    valid=[d for d in forecast if isinstance(d, dict)]
                    rain_values=[d.get("rain") for d in valid if d.get("rain") is not None]
                    if rain_values:
                        max_rain=max(rain_values)
                        weather_lines.append(f"{place}: xác suất mưa cao nhất trong 7 ngày là khoảng {max_rain}%." )
                    else:
                        # Weather data may be present but temporarily degraded.
                        # Never fall through to Destination Catalog for a weather question.
                        conditions=[str(d.get("condition")) for d in valid if d.get("condition") and d.get("condition") != "Chưa có dữ liệu"]
                        tmins=[d.get("tmin") for d in valid if isinstance(d.get("tmin"), (int,float))]
                        tmaxs=[d.get("tmax") for d in valid if isinstance(d.get("tmax"), (int,float))]
                        if conditions:
                            weather_lines.append(f"{place}: dữ liệu thời tiết 7 ngày đã được nhận diện; điều kiện dự báo gồm {', '.join(dict.fromkeys(conditions[:4]))}." )
                        if tmins and tmaxs:
                            weather_lines.append(f"Nhiệt độ dự báo khoảng {min(tmins):.0f}–{max(tmaxs):.0f}°C trong các ngày có dữ liệu.")
                if weather_lines:
                    lines.extend(weather_lines)
                    lines.insert(0,"HDVIA đã dùng dữ liệu thời tiết của chính hành trình để trả lời:")
                    confidence="HIGH"; data_status="LIVE"
                    sources.append("Journey Intelligence / Weather")
                else:
                    lines.append("Hiện dữ liệu thời tiết chưa đủ tin cậy để đưa ra kết luận. Không nên dùng thông tin mô tả chung về điểm đến thay thế cho dự báo thời tiết.")
                    confidence="LOW"; data_status="UNKNOWN"
                    sources.append("HDVIA Weather Data Boundary")
            if primary in ("RISK","PLAN_B","ITINERARY","ROUTE"):
                if primary == "ITINERARY":
                    total_days=len(journey.get("days") or [])
                    places_all=[p.get("name") for p in journey.get("places") or [] if isinstance(p,dict) and p.get("name")]
                    lines.append(f"**Tổng quan hành trình:** {total_days} ngày/chặng, {len(places_all)} điểm.")
                    if places_all:
                        lines.append("**Lộ trình:** " + " → ".join(places_all) + ".")
                    quality=journey.get("quality") or {}
                    score=quality.get("score")
                    if isinstance(score,(int,float)):
                        lines.append(f"**Mức độ hợp lý của lịch trình:** {score}/100.")
                    issues=[f.get("message") for f in (journey.get("validation") or []) if f.get("severity") in ("HIGH","MEDIUM") and f.get("message")]
                    if issues:
                        lines.append("Cần chú ý: " + " | ".join(issues[:3]))
                    recs=[r for r in (journey.get("recommendations") or []) if r]
                    if recs:
                        lines.append("Đề xuất: " + " | ".join(recs[:3]))
                elif journey.get("risks"):
                    lines.append("Các điểm cần chú ý: " + "; ".join(f"{r.get('place')}: {r.get('level')}" for r in journey["risks"][:4]) + ".")
                if primary in ("PLAN_B","RISK") and journey.get("plan_b"):
                    lines.append("HDVIA đã tạo phương án dự phòng theo ngày trong phần Dự phòng của kết quả phân tích.")
                if primary in ("RISK","PLAN_B","ROUTE") and journey.get("days"):
                    lines.append(f"Lịch trình hiện có {len(journey['days'])} ngày/chặng được nhận diện.")
                if lines:
                    confidence="HIGH"; data_status="LIVE"; sources.append("Journey Intelligence")

        if primary == "WEATHER" and not journey:
            # Direct weather questions must not degrade into a generic
            # "data unavailable" message when a resolved place has coordinates.
            try:
                from public_apis import weather as live_weather
                live_weather_lines = []
                live_weather_ok = False
                for place in places[:4]:
                    catalog = place.get("catalog") or place
                    lat, lon = catalog.get("lat"), catalog.get("lon")
                    if lat is None or lon is None:
                        continue
                    payload = live_weather(float(lat), float(lon), days=7)
                    daily = ((payload.get("data") or {}).get("daily") or {}) if isinstance(payload, dict) else {}
                    dates = daily.get("time") or []
                    tmax = daily.get("temperature_2m_max") or []
                    tmin = daily.get("temperature_2m_min") or []
                    rain = daily.get("precipitation_probability_max") or []
                    wind = daily.get("wind_speed_10m_max") or []
                    if not dates:
                        continue
                    live_weather_ok = True
                    today_bits = []
                    if tmin and tmax:
                        today_bits.append(f"{tmin[0]:.0f}–{tmax[0]:.0f}°C")
                    if rain and isinstance(rain[0], (int, float)):
                        today_bits.append(f"khả năng mưa {rain[0]}%")
                    if wind and isinstance(wind[0], (int, float)):
                        today_bits.append(f"gió tối đa {wind[0]:.0f} km/h")
                    if today_bits:
                        live_weather_lines.append(f"{place['name']} hôm nay: " + ", ".join(today_bits) + ".")
                    valid_rain = [x for x in rain if isinstance(x, (int, float))]
                    if valid_rain:
                        live_weather_lines.append(f"7 ngày tới: xác suất mưa cao nhất khoảng {max(valid_rain)}%.")
                    valid_wind = [x for x in wind if isinstance(x, (int, float))]
                    if valid_wind:
                        live_weather_lines.append(f"Gió mạnh nhất dự báo khoảng {max(valid_wind):.0f} km/h.")
                    live_weather_lines.append(f"Cập nhật dự báo: {dates[0]} → {dates[min(len(dates), 7)-1]}.")
                    sources.append("Open-Meteo")
                if live_weather_ok and live_weather_lines:
                    lines.extend(live_weather_lines)
                    lines.append("Đây là dự báo thời tiết, không phải quan trắc thực địa; nếu đoàn sắp khởi hành, nên kiểm tra lại gần giờ đi.")
                    confidence="HIGH"; data_status="LIVE"
                else:
                    lines.append("Hiện chưa lấy được dữ liệu thời tiết trực tiếp đủ tin cậy cho địa điểm này. Không dùng mô tả chung về điểm đến để thay thế dự báo.")
                    confidence="LOW"; data_status="UNKNOWN"
                    sources.append("HDVIA Weather Data Boundary")
            except Exception:
                lines.append("Hiện chưa lấy được dữ liệu thời tiết trực tiếp đủ tin cậy cho địa điểm này. Không dùng mô tả chung về điểm đến để thay thế dự báo.")
                confidence="LOW"; data_status="UNKNOWN"
                sources.append("HDVIA Weather Data Boundary")

        if primary == "KNOWLEDGE_GAP":
            # A request for an official/authoritative source is a provenance
            # question, not a request to recycle ordinary destination prose.
            hits=search_knowledge(knowledge_query, limit=6)
            if places:
                place_names={_norm(p.get("name")) for p in places}
                hits=[h for h in hits if _norm(h.get("destination")) in place_names]
            if hits and places:
                labels=[h.get("source") or h.get("title") for h in hits]
                labels=list(dict.fromkeys(x for x in labels if x))
                lines.append("HDVIA có các nhãn nguồn/tri thức liên quan sau: " + "; ".join(labels[:3]) + ".")
                lines.append("Đây chưa phải xác nhận rằng các nhãn trên là cơ quan phát hành chính thức. Muốn khẳng định tính chính thống cần nguồn gốc/URL hoặc registry nguồn tương ứng.")
                confidence="MEDIUM"; data_status="UNKNOWN"; sources.extend(labels[:3])
            elif places:
                lines.append(f"HDVIA nhận diện {places[0]['name']} nhưng chưa có registry nguồn chính thức đủ dữ liệu để xác nhận URL/cơ quan phát hành cho câu hỏi này.")
                lines.append("Không tự gắn nhãn một nguồn bất kỳ thành nguồn chính thức.")
                confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Source Registry")

        # Additional tourism domains: keep the answer scoped and never substitute generic destination prose.
        if primary in ("ACCOMMODATION", "PRICE", "OPENING_HOURS", "ACCESSIBILITY", "ENTRY", "SERVICE", "TOURISM_MANAGEMENT", "CURRENT_EVENTS") and places and not lines:
            labels={
                "ACCOMMODATION":"lưu trú", "PRICE":"giá/chi phí", "OPENING_HOURS":"giờ mở cửa", "ACCESSIBILITY":"khả năng tiếp cận",
                "ENTRY":"nhập cảnh/giấy tờ", "SERVICE":"dịch vụ", "TOURISM_MANAGEMENT":"quy định du lịch", "CURRENT_EVENTS":"sự kiện"
            }
            lines.append(f"Đã xác định nhu cầu về {labels[primary]} cho {', '.join(p['name'] for p in places)}.")
            lines.append("Hiện chưa có đủ dữ liệu đáng tin cậy để đưa ra thông tin chi tiết. Hệ thống không tự suy đoán giá, giờ mở cửa, quy định, dịch vụ hay lịch sự kiện.")
            confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Domain Boundary")
        elif primary in ("ACCOMMODATION", "PRICE", "OPENING_HOURS", "ACCESSIBILITY", "ENTRY", "SERVICE", "TOURISM_MANAGEMENT", "CURRENT_EVENTS") and not lines:
            lines.append("HDVIA đã nhận diện đúng lĩnh vực yêu cầu nhưng chưa xác định được địa điểm cụ thể. Hãy nêu tên điểm/tỉnh/thành để hệ thống gọi đúng kho dữ liệu.")
            confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Routing Boundary")

        # Additional tourism domains: use only curated fields or explicitly expose a knowledge boundary.
        if primary == "ADMIN" and places:
            p=places[0]
            lines.append(f"{p['name']} được HDVIA nhận diện thuộc {p.get('province', p.get('region',''))} và vùng {p.get('region','')}.")
            lines.append("Thông tin hành chính có thể thay đổi; với nội dung thuyết minh, nên ưu tiên dữ liệu chính thức mới nhất.")
            confidence="MEDIUM"; data_status="VERIFIED"; sources.append("HDVIA Coverage Registry")
        elif primary in ("ECONOMY","PEOPLE","TRANSPORT","FESTIVAL","SUSTAINABILITY") and places:
            lines.append(f"Hiện chưa có đủ dữ liệu đáng tin cậy để trả lời đầy đủ câu hỏi về {primary.lower()} của {places[0]['name']}.")
            lines.append("Không nên suy đoán số liệu, lịch tổ chức, tình hình giao thông hoặc thông tin kinh tế/xã hội khi chưa có dữ liệu phù hợp.")
            confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Knowledge Boundary")
        elif primary in ("PEOPLE","RELIGION","NATURE","SHOPPING") and places and places[0].get("catalog"):
            d=places[0]["catalog"]
            detail=(d.get("culture","") if primary in ("PEOPLE","RELIGION") else d.get("overview","") if primary=="NATURE" else d.get("food",""))
            if detail:
                lines.append(f"{d['name']}: {detail}")
                lines.append("Lưu ý: các thông tin định lượng, giá, giờ mở cửa hoặc tình trạng hiện tại cần được kiểm tra theo dữ liệu mới nhất.")
                confidence="MEDIUM"; data_status="VERIFIED"; sources.append("HDVIA Destination Catalog")

        hits=search_knowledge(knowledge_query, limit=12, intent=primary)
        if places:
            place_names={_norm(p.get("name")) for p in places}
            hits=[h for h in hits if _norm(h.get("destination")) in place_names or any(_norm(p.get("name")) in _norm(h.get("content","")) for p in places)]
        # Deduplicate near-identical claims before synthesis so multiple sources that repeat the same text do not create a repetitive answer.
        if hits:
            _seen_claims=set(); _deduped=[]
            for _h in hits:
                _raw_claim=str((_h.get("summary") or (_h.get("catalog") or {}).get(primary.lower()) or _h.get("content") or "")).strip()
                _claim_key=_norm(_raw_claim)[:500]
                if _claim_key and _claim_key in _seen_claims: continue
                if _claim_key: _seen_claims.add(_claim_key)
                _deduped.append(_h)
            hits=_deduped
        if hits and primary not in ("WEATHER", "CURRENT_STATUS", "CURRENT_EVENTS", "ROUTE", "RISK", "PLAN_B", "TOURIST_PROFILE", "KNOWLEDGE_GAP", "GENERAL_QA") and not _requires_verified_detail(q, primary):
            verified = [h for h in hits if self._source_class(h) in ("CURATED_CATALOG", "VERIFIED_SOURCE")]
            reference = [h for h in hits if self._source_class(h) in ("EDITORIAL_REFERENCE", "DISCOVERY")]
            # Keep provenance in structured metadata; the answer itself should
            # lead with the requested travel information, not warehouse terminology.
            for item in hits:
                catalog=item.get("catalog") or {}
                if primary == "HISTORY" and catalog.get("history"):
                    detail=catalog["history"]
                elif primary == "CULTURE" and catalog.get("culture"):
                    detail=catalog["culture"]
                elif primary == "FOOD" and catalog.get("food"):
                    detail=catalog["food"]
                elif primary == "GUIDE_SCRIPT":
                    detail = catalog.get("overview") or item.get("summary", "")
                    if detail:
                        lines.append(f"• Mở bài: {detail}")
                        if catalog.get("history"):
                            lines.append("• Bối cảnh: " + str(catalog["history"]))
                        if catalog.get("culture"):
                            lines.append("• Giá trị văn hóa: " + str(catalog["culture"]))
                        if catalog.get("highlights"):
                            lines.append("• Điểm nhấn để kể: " + ", ".join(catalog["highlights"][:5]) + ".")
                        lines.append("• Cách kết: chốt lại giá trị nổi bật của điểm đến và liên hệ với hành trình của đoàn.")
                elif primary in ("DESTINATION","GENERAL_QA") and catalog.get("overview"):
                    detail=catalog["overview"]
                else:
                    detail=item.get("summary", "")
                if primary != "GUIDE_SCRIPT":
                    lines.append(f"• {item['title']}: {detail}")
                if catalog.get("highlights") and primary == "DESTINATION":
                    lines.append("  Điểm nổi bật: " + ", ".join(catalog["highlights"][:5]) + ".")
                src = item.get("source") or item.get("title", "Kho tri thức")
                sources.append(src)
                # Provenance remains available in the structured response
                # (sources/data_status/knowledge_evidence) but is not printed as
                # internal retrieval jargon in the user-facing answer.
            confidence="HIGH" if any(self._source_class(item) == "CURATED_CATALOG" for item in hits) else ("MEDIUM" if len(hits)>=2 else "LOW")
            data_status="VERIFIED" if any(self._source_class(item) == "CURATED_CATALOG" for item in hits) else "REFERENCE"

        # Self-healing knowledge loop: when the curated warehouse is sparse,
        # HDVIA automatically acquires reference evidence for the detected place
        # and uses it in this answer immediately. It never promotes it to
        # VERIFIED/PUBLISHED automatically.
        auto_heal = os.environ.get("HDVIA_AUTO_KNOWLEDGE_ENRICH", "1").strip().lower() in {"1", "true", "yes", "on"}
        self_heal = None
        if auto_heal and places and primary in ("HISTORY", "CULTURE", "FOOD", "GUIDE_SCRIPT", "DESTINATION", "GENERAL_QA", "NATURE", "PEOPLE", "ECONOMY", "FESTIVAL", "SHOPPING", "RELIGION") and not _requires_verified_detail(q, primary):
            try:
                target_place = places[0].get("name") or ""
                self_heal = KnowledgeSelfHealingEngine().ensure(target_place, question=q, domain=primary)
                if self_heal.get("ok"):
                    acquired_lines = reference_lines(self_heal.get("profile") or {}, domain=primary)
                    if acquired_lines:
                        lines.append("HDVIA vừa tự bổ sung dữ liệu tham khảo cho điểm đến:")
                        lines.extend(acquired_lines)
                        sources.append("HDVIA Smart Knowledge Acquisition")
                        if self_heal.get("status") == "ACQUIRED":
                            data_status = "REFERENCE"
                            confidence = "MEDIUM" if confidence == "LOW" else confidence
            except Exception:
                self_heal = None

        if not lines and places and primary in ("HISTORY", "CULTURE", "FOOD", "GUIDE_SCRIPT", "DESTINATION", "GENERAL_QA") and not _requires_verified_detail(q, primary):
            # Preserve every resolved place in a multi-destination question.
            answered=0
            for place in places:
                d=place.get("catalog") or {}
                if not d:
                    continue
                if primary == "FOOD":
                    detail=d.get('food','Chưa có dữ liệu ẩm thực trong catalog.')
                elif primary == "HISTORY":
                    detail=d.get('history','Chưa có dữ liệu lịch sử trong catalog.')
                elif primary == "CULTURE":
                    detail=d.get('culture','Chưa có dữ liệu văn hóa trong catalog.')
                else:
                    detail=d.get('overview','')
                if detail:
                    lines.append(f"{d.get('name', place.get('name'))}: {detail}")
                    if d.get('highlights') and primary in ("GUIDE_SCRIPT", "DESTINATION"):
                        lines.append("  Điểm nổi bật: " + ", ".join(d['highlights'][:4]) + ".")
                    answered += 1
            if answered:
                confidence="MEDIUM"; data_status="VERIFIED"; sources.append("HDVIA Destination Catalog")

        if not lines:
            if places:
                p=places[0]
                lines.append(f"{p['name']} thuộc {p.get('province','')} ({p.get('region','')}).")
                lines.append("Hiện chưa có đủ thông tin đáng tin cậy để trả lời chi tiết câu hỏi này. Hệ thống sẽ không tự suy đoán khi thiếu dữ liệu.")
                lines.append("Anh có thể hỏi tiếp về lịch sử, văn hóa, ẩm thực, thuyết minh, thời tiết hoặc phương án dự phòng của địa điểm này.")
                confidence="MEDIUM"
                data_status="UNKNOWN"
                sources.append("HDVIA Coverage Registry")
            else:
                lines.append("Hiện chưa có đủ dữ liệu đáng tin cậy để trả lời trực tiếp. Anh có thể thêm tên địa điểm, thời gian hoặc tình huống cụ thể để câu trả lời chính xác hơn.")
                confidence="LOW"
                data_status="UNKNOWN"

        enrichment = None
        if (self.external_enricher and os.environ.get("HDVIA_AI_AUTO_ENRICH", "0") == "1"
                and primary not in ("WEATHER", "CURRENT_STATUS", "CURRENT_EVENTS", "ROUTE", "RISK", "PLAN_B", "ITINERARY")
                and (not lines or confidence == "LOW" or data_status == "UNKNOWN")):
            try:
                place = " – ".join(p.get("name", "") for p in places[:3])
                enrichment = self.external_enricher(question=q, place=place, domain=primary)
                if enrichment and enrichment.get("ok"):
                    candidate = enrichment.get("candidate") or {}
                    if str(candidate.get("content") or "").strip():
                        lines.append("Có thêm dữ liệu tham khảo, nhưng chưa đủ điều kiện để khẳng định là thông tin đã được xác minh.")
                        sources.append("HDVIA AI Connect – Candidate")
                        data_status = "CANDIDATE"
                        confidence = "MEDIUM"
            except Exception:
                enrichment = None

        # Keep a named landmark visible in a guide-script answer even when
        # the destination resolver only returns its containing city. Do not add
        # unsupported dates, architects or restoration claims without evidence.
        if primary == "GUIDE_SCRIPT" and "nhà hát lớn" in qn and "hà nội" in qn:
            lines.insert(0, "Nhà hát Lớn Hà Nội: Khi thuyết minh, có thể tập trung vào vai trò của công trình trong kiến trúc và đời sống nghệ thuật đô thị; các mốc niên đại, thiết kế và trùng tu cần đối chiếu hồ sơ chính thức trước khi giới thiệu.")

        knowledge_evidence = []
        for item in hits:
            if not isinstance(item, dict):
                continue
            catalog = item.get("catalog") or {}
            fact = catalog.get(primary.lower()) or item.get("summary") or item.get("content") or ""
            if fact:
                knowledge_evidence.append({
                    "subject": (item.get("destination") or (places[0].get("name") if places else "")),
                    "claim_key": primary,
                    "source": item.get("source") or item.get("title") or "UNKNOWN",
                    "fact": str(fact)[:1200],
                    "updated_at": item.get("updated_at"),
                    "published_at": item.get("published_at"),
                    "valid_from": item.get("valid_from"),
                    "valid_to": item.get("valid_to"),
                    "confidence": "HIGH" if self._source_class(item) == "CURATED_CATALOG" else "MEDIUM",
                })
        # The structured response keeps internal metadata for QA/audit.
        # Only the cleaned answer is rendered to the user.
        lines = _clean_user_answer(lines)

        return {
            "ok": True,
            "engine": self.VERSION,
            "query_contract": self._query_contract(q, primary, places),
            "query": q,
            "intent": primary,
            "intents": intents,
            "places": places,
            "answer": "\n".join(lines),
            "confidence": confidence,
            "data_status": data_status,
            "sources": list(dict.fromkeys(sources))[:6],
            "knowledge_evidence": knowledge_evidence[:8],
            "predicted_questions": self.predict_questions(q, intents, places),
            "routing": scope,
            "knowledge_enrichment": enrichment,
            "self_healing": self_heal,
            "coverage": {"categories": CATEGORIES, "recognized_place_count": len(places),

                         "knowledge_mode": "verified-first; editorial reference is labeled and unknown facts are surfaced instead of invented",
                         "retrieval": "intent-aware multi-signal ranking",
                         "point_intelligence": "enabled"},
            "contextual_reasoning": {
                "version": "1.0",
                "active_journey_context": bool(contextual_places),
                "inherited_places": [p.get("name") for p in contextual_places[:8] if p.get("name")],
                "knowledge_query_scoped": bool(contextual_places and knowledge_query != q),
            },
        }