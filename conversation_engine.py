"""HDVIA Conversation Intelligence Layer.

Deterministic, provider-neutral conversation understanding for Beta releases.
It does not invent facts: answers are synthesized from the curated knowledge
layer and live Journey Intelligence context, while unknowns are surfaced as such.
"""
from __future__ import annotations
from request_timing import timed_phase
import os, re, unicodedata, math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps

from knowledge_layer import search_knowledge, catalog_entries, exact_place_claims, knowledge_read_scope, eligible_verified_row, shared_knowledge_authority
from knowledge_claims import claim_source_urls
from answer_focus import (FOOD_MENU_CUES, food_serving_request, local_topic_waived, mark_food_requirements, mark_food_serving_details,
                          prepared_phrase_matcher, request_phrase, required_food_checks, route_request_cue,
                          route_request_fields, split_food_request)
from knowledge_recognition import normalize as normalize_recognition, recognize
from knowledge_self_healing import KnowledgeSelfHealingEngine
from province_data import PROVINCES_CURRENT
from destination_catalog import DESTINATIONS
from coverage_registry import CATEGORIES
from journey_engine.engine import haversine_km
from geo_temporal_intelligence import (plan_stop, corridor_candidates, route_payload,
                                      alternative_route_options, VERSION as GEO_TEMPORAL_VERSION)
from entity_resolution import EntityResolver
from api_adapters import OPEN_API_ADAPTER
from entity_geography_guard import has_unqualified_person, non_geographic, known_person_name
from weather_tour_analysis import (
    FORECAST_DAYS, LOCAL, complete_planning_metrics, context_forecast_state, has_forecast_values, planning_metric,
)

def _reviewed_group_question(question, rows):
    """Resolve a whole reviewed question without aliasing an island to its group."""
    import unicodedata
    from learning_recheck import reviewed_answer, traceable

    def key(value):
        return " ".join(unicodedata.normalize("NFC", value or "").casefold().split()).removesuffix("?")

    query = key(question)
    if not query.startswith("quần đảo "):
        return None
    matches = [row for row in rows if key(row.get("question")) == query]
    if len(matches) != 1:
        return None
    row = matches[0]
    island = key(row.get("entity"))
    group = "quần " + island
    if not (island.startswith("đảo ") and query.startswith(group + " ")
            and key(row.get("scope")) == "đảo và " + group
            and key(row.get("value")).startswith(group + " ")
            and row.get("domain") == "GEOGRAPHY" and row.get("topic_id") == "topic:01"
            and row.get("publication_authorized") is True
            and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
            and row.get("curator_approved_for_publication") is True
            and row.get("identity_resolution_status") == "SAME_ENTITY_CONFIRMED"):
        return None
    result = reviewed_answer(row)
    return result if result and traceable(result, row) else None


def _published_cognition_enabled():
    """Use the same reviewed answer path in production and guarded shared QA.

    The isolated QA ledger rejects the production environment. Only approved
    QA review scopes and the existing disposable CI setup may use this path.
    """
    if os.environ.get("HDVIA_PUBLISHED_COGNITION", "1") != "1":
        return False
    if os.environ.get("VERCEL_ENV") == "production":
        return True
    if os.environ.get("VERCEL_ENV") == "qa":
        from qa.frozen_answer_scope import manual_review_enabled, clean_review_enabled, stopped_review_enabled
        if manual_review_enabled() or clean_review_enabled() or stopped_review_enabled():
            return True
    required = {
        "VERCEL_ENV": "qa",
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "thanhhaitk01/hdvia",
        "GITHUB_EVENT_NAME": "pull_request",
        "GITHUB_HEAD_REF": "qa/issue-59-release-gate",
        "GITHUB_RUN_ATTEMPT": "1",
        "HDVIA_INTEGRATED_LIVE_QA": "1",
        "HDVIA_INTEGRATED_SHARED_QA": "1",
        "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "postgres",
        "HDVIA_TASK_CHECKPOINT_BACKEND": "postgres",
        "HDVIA_BETA3_COGNITION_PREVIEW": "0",
        "HDVIA_PREVIEW_TYPED_SEED": "0",
    }
    if not (all(os.environ.get(key) == value for key, value in required.items())
            and os.environ.get("HDVIA_AUTOMATION_STOP", "0") == "0"
            and not any(os.environ.get(key) for key in
                        ("VERCEL", "DATABASE_URL", "POSTGRES_URL",
                         "NEON_DATABASE_URL", "NEON_POSTGRES_URL"))):
        return False
    from qa.integrated_internet_qa import disposable_qa_dsn
    try:
        disposable_qa_dsn(os.environ)
    except RuntimeError:
        return False
    return True


# Cache only within one synchronous analysis, never across user requests.
_place_resolution_cache = ContextVar('hdvia_place_resolution_cache', default=None)


def reuse_place_resolution(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        if _place_resolution_cache.get() is not None:
            return func(*args, **kwargs)
        token = _place_resolution_cache.set({})
        try:
            with knowledge_read_scope():
                result = func(*args, **kwargs)
                from knowledge_layer import request_knowledge_diagnostic
                from answer_presentation import present_answer
                if isinstance(result, dict):
                    result["knowledge_input_diagnostics"] = request_knowledge_diagnostic()
                    return present_answer(result)
                # The unified application adapter returns (result, error).
                # Apply the same final language policy once at that boundary.
                if isinstance(result, tuple) and len(result)==2 and isinstance(result[0],dict):
                    answer, error = result
                    answer["knowledge_input_diagnostics"] = request_knowledge_diagnostic()
                    return present_answer(answer), error
                return result
        finally:
            _place_resolution_cache.reset(token)
    return wrapped


INTENTS = {
    "WEATHER": ("thời tiết", "mưa", "nhiệt độ", "nắng", "gió", "bão", "dông", "weather", "rủi ro mưa", "mưa bão", "nắng nóng"),
    "HISTORY": ("lịch sử", "lịch sử hình thành", "mốc hình thành", "quá trình hình thành", "biến đổi", "giai đoạn", "vua", "triều đại", "chiến tranh"),
    "CULTURE": ("văn hóa", "phong tục", "truyền thống", "tập quán", "di sản"),
    "FOOD": ("ẩm thực", "món ăn", "món gì đặc trưng", "đặc sản", "quán ăn", "nhà hàng", "cách thưởng thức", "nguồn gốc món", "món đặc trưng", *FOOD_MENU_CUES),
    "GUIDE_SCRIPT": ("thuyết minh", "giới thiệu", "nói với khách", "HDV nên nói gì", "kinh nghiệm dẫn khách", "bài thuyết minh", "kịch bản", "du khách thường hỏi", "câu hỏi du khách", "HDV giải thích"),
    "ROUTE": ("lộ trình", "đi bao lâu", "mất bao lâu", "bao lâu để đi", "bao xa", "mất bao xa", "khoảng cách", "quãng đường", "thời gian di chuyển", "di chuyển", "tuyến", "tuyến thay thế"),
    "ITINERARY": ("ngày 1", "ngày 2", "ngày 3", "ngày 4", "ngày 5", "lịch trình", "tour", "hành trình", "phân tích hành trình", "phân tích lịch trình", "đánh giá hành trình", "kiểm tra hành trình", "tối ưu hành trình"),
    "CURRENT_STATUS": ("hôm nay", "hiện tại", "bây giờ", "tình hình hôm nay", "đang mở cửa", "thay đổi gần đây", "cần cập nhật", "xác minh lại", "thông tin mới", "điểm mới", "quy định mới"),
    "RISK": ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn", "mưa bão", "đường xấu"),
    "PLAN_B": ("plan b", "phương án dự phòng", "thay thế", "nếu trời mưa", "nếu mưa"),
    "TOURIST_PROFILE": ("khách ấn", "khách hàn", "khách nhật", "khách trung", "khách quốc tế", "khách việt", "khách lớn tuổi", "trẻ em"),
    "EXPERIENCE": ("kinh nghiệm", "mẹo", "lưu ý", "nên làm gì", "gợi ý"),
    "DESTINATION": ("có gì", "nổi tiếng", "nổi bật", "giới thiệu", "điểm đến", "tham quan", "nên tham quan", "thời điểm tham quan"),
    "KNOWLEDGE_GAP": ("chưa có dữ liệu", "chưa biết", "có nguồn không", "nguồn chính thức", "kiểm chứng"),
    "ECONOMY": ("kinh tế", "ngành kinh tế", "thu nhập", "sản xuất", "làng nghề", "doanh nghiệp"),
    "PEOPLE": ("dân cư", "người dân", "dân số", "cộng đồng", "dân tộc"),
    "GEOGRAPHY": ("ở đâu", "địa lý", "vị trí địa lý", "địa hình", "địa hình địa lý", "địa danh", "poi", "lân cận"),
    "TOURISM": ("trải nghiệm", "đi đâu", "tham quan gì", "hoạt động du lịch", "nên tham quan", "thời điểm tham quan"),
    "ADMIN": ("tỉnh", "thành phố", "hành chính", "địa giới", "đơn vị hành chính", "thuộc vùng", "vùng nào"),
    "RELIGION": ("tôn giáo", "tín ngưỡng", "thờ", "đền", "chùa", "nhà thờ"),
    "NATURE": ("thiên nhiên", "hệ sinh thái", "địa chất", "cảnh quan", "rừng", "hang động", "sông", "núi"),
    "ARCHITECTURE": ("kiến trúc", "công trình", "phong cách kiến trúc"),
    "TRANSPORT": ("giao thông", "sân bay", "bến xe", "tàu", "xe", "đường"),
    "SHOPPING": ("mua sắm", "đặc sản mua", "quà", "quà lưu niệm", "chợ", "mua"),
    "FESTIVAL": ("lễ hội", "sự kiện", "sự kiện văn hóa", "festival", "ngày hội", "sự kiện sắp tới", "thời gian tổ chức", "hoạt động của các sự kiện"),
    "SUSTAINABILITY": ("du lịch bền vững", "môi trường", "rác thải", "bảo tồn"),
    "ACCOMMODATION": ("khách sạn", "lưu trú", "homestay", "resort", "nghỉ ở đâu", "ở đâu qua đêm"),
    "PRICE": ("giá bao nhiêu", "chi phí", "giá vé", "vé bao nhiêu", "ngân sách", "tốn bao nhiêu"),
    "OPENING_HOURS": ("mở cửa", "đóng cửa", "giờ mở cửa", "giờ tham quan", "giờ hoạt động"),
    "ACCESSIBILITY": ("người cao tuổi", "xe lăn", "trẻ em", "khó đi", "tiếp cận", "accessibility"),
    "ENTRY": ("visa", "thị thực", "nhập cảnh", "xuất nhập cảnh", "hộ chiếu", "hải quan"),
    "SERVICE": ("dịch vụ", "nhà hàng", "restaurant", "hướng dẫn viên", "đón tiễn", "đặt xe", "đặt tour", "đặt vé", "dịch vụ thiết yếu"),
    "TOURISM_MANAGEMENT": ("quản lý du lịch", "quy định du lịch", "giấy phép", "quy định tham quan", "hạn chế tham quan", "hạn chế", "quy định", "thay đổi vận hành", "kiểm tra trước chuyến đi"),
    "MEDIA": ("ảnh nào", "ảnh chụp", "ảnh đại diện", "ảnh/video", "kho ảnh", "video", "hình ảnh", "tư liệu truyền thông", "gắn sai địa điểm"),
    "RELATIONSHIPS": ("liên hệ", "mối liên hệ", "liên quan", "kết nối với"),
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
    "SUSTAINABILITY": ["HDV nên hướng dẫn khách du lịch có trách nhiệm thế nào?", "Có điểm nào cần lưu ý về bảo tồn và môi trường?"],
}


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\wÀ-ỹĐđ→>\- ]+", " ", (s or "").lower()).split())


def _vehicle_access(text: str) -> bool:
    """A vehicle access question needs current restrictions, not POI history."""
    vehicle = re.search(r"\b(?:xe (?:du lịch |khách |ô tô |bus )?\d{1,2} chỗ|xe khách|xe du lịch|ô tô|xe buýt)\b", text)
    access = re.search(r"\b(?:được phép vào|được vào|có thể vào|vào tận|vào được|đỗ ở đâu|đậu ở đâu|bãi đỗ|điểm đón|điểm trả|cấm xe|cấm vào|hạn chế xe|được đỗ|được dừng)\b", text)
    return bool(vehicle and access)


def _sovereignty_subjects(query: str) -> List[str]:
    """Recognize the two Vietnamese archipelagos without relying on image metadata."""
    raw = unicodedata.normalize("NFD", str(query or "").casefold())
    normalized = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn").replace("đ", "d")
    normalized = " ".join(re.findall(r"[a-z0-9]+", normalized))
    subjects = []
    if re.search(r"(?<!\w)(hoang sa|paracel(?: islands)?)(?!\w)", normalized):
        subjects.append("Hoàng Sa")
    if re.search(r"(?<!\w)(truong sa|spratly(?: islands)?)(?!\w)", normalized):
        subjects.append("Trường Sa")
    return subjects


def _has_term(text: str, term: str) -> bool:
    # Match whole Vietnamese words/phrases to avoid substring collisions
    # such as "thờ" being found inside "thời".
    literal = str(term)
    return literal in text and bool(re.search(r"(?<!\w)" + re.escape(literal) + r"(?!\w)", text))



def _stored_image_request(request: str) -> tuple[bool, bool]:
    """Return whether images are allowed and whether video is also required."""
    count = r"(?:(?:\d+|một|hai|ba|vài|một vài) )?"
    verified = r"(?: (?:đã |được )?(?:kiểm chứng|xác minh))?"
    photo = rf"{count}(?:(?:tấm|bức|hình) )?ảnh(?: chụp)?(?: đại diện| minh họa)?{verified}"
    video = rf"{count}(?:đoạn )?video(?: đại diện| giới thiệu| minh họa)?{verified}"
    choice = r"(?:hoặc|hay)(?: là)?"
    both = r"(?:và(?: cả)?|lẫn|cùng với)"
    declined = (r"\b(?:không(?: cần| muốn| phải| được| nhận)?|đừng|chớ|khỏi|bỏ qua|loại bỏ) "
                r"(?:(?:sử dụng|cho xem|hiển thị|dùng|gửi|lấy|xem|kèm) )?")
    only = r"(?<!không )\bchỉ (?:(?:cần|muốn|nhận|dùng|gửi|lấy|xem) )?"
    correction = r"\b(?:đính chính|sửa lại|nói lại|đổi ý|ý tôi là|thay vào đó)\b"
    formats = {"photo": photo, "video": video}
    seen = set()
    selected = set()
    alternative = False
    for clause in re.split(correction, request):
        mentioned = {kind for kind, pattern in formats.items() if re.search(rf"\b{pattern}\b", clause)}
        seen.update(mentioned)
        excluded = {kind for kind, pattern in formats.items() if re.search(rf"{declined}{pattern}\b", clause)}
        if re.search(rf"{declined}(?:{photo} {choice} {video}|{video} {choice} {photo})\b", clause):
            excluded.update(formats)

        # An explicit late restatement of both media can refer to the earlier
        # pair without naming them again. A bare slash keeps the existing gap.
        refers_to_pair = (len(seen) == 2
                          and re.search(r"\bcả hai (?:loại|định dạng|thứ)\b", clause)
                          and not re.search(rf"{declined}(?:đủ )?cả hai\b", clause))
        if refers_to_pair:
            selected = seen - excluded
            alternative = False
            continue
        if mentioned - excluded:
            selected = mentioned - excluded
            alternative = bool(re.search(rf"\b(?:{photo} {choice} {video}|{video} {choice} {photo})\b", clause))
            if re.search(rf"\b(?:{photo} {both} {video}|{video} {both} {photo})\b", clause):
                alternative = False
            if re.search(rf"\b(?:bắt buộc|nhất thiết|phải) (?:phải )?(?:có|kèm|gửi|thêm|cung cấp) {video}\b", clause):
                alternative = False
            for kind, pattern in formats.items():
                restriction = re.search(rf"{only}{pattern}\b", clause)
                if (restriction and kind not in excluded
                        and not re.match(rf" {choice} (?:{photo}|{video})\b", clause[restriction.end():])):
                    selected = {kind}
                    break
        elif excluded:
            selected -= excluded
    return "photo" in selected, "video" in selected and (len(selected) == 1 or not alternative)


def _image_recency_request(request: str) -> str:
    """Distinguish a newest-image claim from a requested capture period."""
    number = r"(?:\d{1,3}|(?:(?:một|hai|ba|bốn|tư|năm|sáu|bảy|tám|chín|mười|mươi) ){1,4})"
    units = r"(?:phút|giờ|tiếng|ngày|tuần)"
    period = (rf"(?:{number}\s*{units} (?:qua|vừa qua|gần nhất|trở lại đây)|"
              r"(?:sáng|trưa|chiều|tối|đêm) (?:nay|qua)|hôm (?:nay|qua)|vừa chụp|mới chụp)")
    newest = r"(?:mới nhất|cập nhật nhất|gần đây|hiện tại|hiện nay)"
    result = ""
    for match in re.finditer(rf"\b(?:(?P<period>{period})|{newest})\b", request):
        declined = re.search(
            r"\b(?:không (?:cần|yêu cầu|đòi hỏi|nhất thiết)|bỏ (?:qua|điều kiện)) "
            r"(?:(?:phải|là|ảnh|chụp|trong) ){0,3}$", request[:match.start()],
        )
        result = "" if declined else ("capture_period" if match["period"] else "newest")
    return result


def _knowledge_fact_for_domain(item: Dict[str, Any], domain: str) -> str:
    """Return only evidence whose curated field or category matches the requested domain."""
    catalog = item.get("catalog") or {}
    field_map = {
        "HISTORY": "history", "CULTURE": "culture", "FOOD": "food",
        "DESTINATION": "overview", "TOURISM": "overview", "GENERAL_QA": "overview",
        "ARCHITECTURE": "architecture", "PEOPLE": "people", "RELIGION": "religion",
        "NATURE": "nature", "FESTIVAL": "festival", "EVENT": "events",
        "SERVICE": "services", "MEDIA": "media", "RELATIONSHIPS": "relationships",
        "CURRENT_STATUS": "current_status", "RISK": "risk", "SAFETY": "safety",
        "TRANSPORT": "transport", "ECONOMY": "economy",
    }
    field = field_map.get(domain)
    if field and catalog.get(field):
        value = catalog[field]
        if not isinstance(value, str) or _norm(value).startswith(("chưa có", "không có dữ liệu")):
            return ""
        return value.strip()

    summary = str(item.get("summary") or item.get("content") or "").strip()
    if not summary:
        return ""
    # Official claims must have an explicit subject tag. An untagged claim
    # cannot fall through to incidental keywords in titles or prose.
    explicit_domain = str(item.get("domain") or "").strip().upper()
    if item.get("source_type") in {"curated_official_reference", "curated_publisher_reference"}:
        use_in_overview = (domain in {"DESTINATION", "TOURISM"} and item.get("overview_eligible") is True
                           and bool(_published_source_urls(item)))
        return summary if explicit_domain == domain or use_in_overview else ""
    category = _norm(" ".join([
        str(item.get("category") or ""),
        str(item.get("topic") or ""),
        str(item.get("title") or ""),
    ]))
    category_hints = {
        "HISTORY": ("lịch sử",), "CULTURE": ("văn hóa",),
        "FOOD": ("ẩm thực",), "DESTINATION": ("tổng quan", "điểm đến"),
        "TOURISM": ("tổng quan", "điểm đến"), "GENERAL_QA": ("tổng quan", "khái niệm"),
        "GUIDE_SCRIPT": ("tổng quan", "lịch sử", "văn hóa", "ẩm thực", "di sản"),
        "FESTIVAL": ("lễ hội", "sự kiện"), "EVENT": ("lễ hội", "sự kiện"),
        "ARCHITECTURE": ("kiến trúc", "công trình"),
        "RELIGION": ("tôn giáo", "tín ngưỡng"), "PEOPLE": ("nhân vật", "cộng đồng"),
        "SERVICE": ("dịch vụ", "lưu trú", "nhà hàng"),
        "MEDIA": ("hình ảnh", "media"), "RELATIONSHIPS": ("liên hệ", "liên quan"),
        "CURRENT_STATUS": ("cập nhật", "hiện tại"),
        "RISK": ("an toàn", "rủi ro"), "SAFETY": ("an toàn", "rủi ro"),
        "TRANSPORT": ("giao thông", "vận tải"), "ECONOMY": ("kinh tế",),
    }
    if any(_norm(hint) in category for hint in category_hints.get(domain, ())):
        return summary

    # Explicit topical labels take precedence over broad summaries.
    if domain == "NATURE":
        nature_text = _norm(" ".join([str(catalog.get("type") or ""), summary]))
        if any(term in nature_text for term in ("thiên nhiên", "hệ sinh thái", "núi đá", "biển đảo", "cảnh quan")):
            return str(catalog.get("overview") or summary).strip()
    if domain == "ARCHITECTURE":
        architecture_text = _norm(" ".join([summary, str(catalog.get("culture") or "")]))
        if any(term in architecture_text for term in ("kiến trúc", "công trình", "đền tháp", "nhà cổ")):
            return summary
    if domain == "PEOPLE":
        people_text = _norm(" ".join([summary, str(catalog.get("culture") or "")]))
        if any(term in people_text for term in ("cộng đồng", "người dân", "dân cư", "cư dân", "dân tộc", "nhân vật")):
            return str(catalog.get("culture") or summary).strip()
    if domain == "RELIGION":
        religion_text = _norm(" ".join([summary, str(catalog.get("culture") or "")]))
        if any(term in religion_text for term in ("tín ngưỡng", "tôn giáo", "thờ tự", "chùa", "đền")):
            return str(catalog.get("culture") or summary).strip()
    return ""


def _published_source_urls(item):
    if item.get("source_type") in {"curated_official_reference", "curated_publisher_reference"}:
        return claim_source_urls({**item, "sources": item.get("source_urls")},
                                 reviewed_official_excerpt=item["source_type"] == "curated_official_reference")
    return claim_source_urls(item)


def _clean_user_answer(lines: List[str], *, protected_lines=()) -> List[str]:
    """Hide internal reasoning/retrieval terminology from the user-facing answer.

    Internal metadata, provenance, routing and evidence remain available in the
    structured response for QA/audit, but the visible answer contains only the
    useful travel result and a short data-availability note when necessary.
    """
    out = []
    hidden_fragments = (
        "discovery", "lớp discovery", "đối chiếu nguồn", "trạng thái nguồn",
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
    # Render known operational notices directly, without narrating system actions.
    operational_notices = {
        "HDVIA đã dùng dữ liệu thời tiết của chính hành trình để trả lời:": "Thời tiết theo hành trình:",
        "HDVIA đã tạo phương án dự phòng theo ngày trong phần Dự phòng của kết quả phân tích.": "Xem phương án dự phòng theo từng ngày ở phần Dự phòng.",
    }
    protected = set(protected_lines)
    for raw in lines:
        line = str(raw or "").strip()
        # Reviewed content is already gated upstream. Do not erase a fact
        # just because its prose contains a word also used in internal logs.
        if line and line in protected:
            out.append(line)
            continue
        line = operational_notices.get(line, line)
        # Hide editorial source branding in visitor-facing answers while keeping
        # provenance URLs and attribution in structured internal metadata.
        line = re.sub(r"(?i)khám\s+phá\s+di\s+sản", "tài liệu tham khảo", line)
        line = re.sub(r"(?i)tài liệu tham khảo\s+công bố hơn\s*3\s*000\s+bài viết", "Danh mục tham khảo ghi nhận hơn 3.000 bài viết", line)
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
    from answer_presentation import polish_answer_lines
    return polish_answer_lines(out)


def _compose_guide_script(place_name: str, catalog: Dict[str, Any], fallback_detail: str = "") -> List[str]:
    """Shape approved destination facts into a speakable, guide-ready mini script.

    The structure improves oral delivery without inventing anecdotes, dates,
    people, quotations or causal links that are absent from the approved record.
    """
    catalog = catalog if isinstance(catalog, dict) else {}
    overview = str(catalog.get("overview") or fallback_detail or "").strip()
    history = str(catalog.get("history") or "").strip()
    culture = str(catalog.get("culture") or "").strip()
    highlights = catalog.get("highlights") or []
    highlights = [str(x).strip() for x in highlights if str(x).strip()][:3]
    name = str(place_name or catalog.get("name") or "điểm đến").strip()

    paragraphs = []
    if overview:
        paragraphs.append(
            f"Trước khi bắt đầu tham quan {name}, quý khách có thể hình dung nơi đây qua một nét chính: {overview}"
        )
    if history:
        paragraphs.append(
            f"Để hiểu rõ hơn giá trị của địa điểm, chúng ta cùng nhìn vào bối cảnh lịch sử: {history}"
        )
    if culture:
        paragraphs.append(
            f"Bên cạnh giá trị lịch sử, bản sắc văn hóa cũng là điều đáng chú ý: {culture}"
        )
    if highlights:
        joined = "; ".join(highlights)
        paragraphs.append(
            f"Trong lúc tham quan, xin mời quý khách chú ý đến những điểm nổi bật sau: {joined}."
        )
    if paragraphs:
        paragraphs.append(
            "HDV có thể kết nối phần giới thiệu này với trải nghiệm thực tế của đoàn bằng cách mời khách quan sát, đặt câu hỏi và chia sẻ cảm nhận tại điểm."
        )
    return paragraphs


def _route_alternative_requested(query: str) -> bool:
    q = _norm(query)
    return (route_request_cue(query) and "alternative" in route_request_fields(query)) or any(_has_term(q, term) for term in (
        "tuyến thay thế", "tuyến đường thay thế", "đường đi thay thế",
        "tuyến đường khác", "đường đi khác", "lộ trình thay thế",
    ))


def _route_schedule_gap(result, fields):
    """A road provider's elapsed minutes never certify a scheduled clock time."""
    labels = [label for role, label in (("departure", "giờ khởi hành"), ("arrival", "giờ đến nơi"))
              if role in fields]
    if not labels or result.get("operational_evidence"):
        return result
    subject = " → ".join(p["name"] for p in result.get("places", []))
    prefix = (result.get("answer") or "").strip()
    notice = "Chưa xác nhận được " + " và ".join(labels)
    if not prefix and subject:
        notice += " cho tuyến " + subject
    notice += ". Cần đối chiếu lịch chạy theo ngày đi, đơn vị vận chuyển và điểm đón trả."
    status = result.get("data_status", "UNKNOWN")
    return {**result, "answer": "\n".join(filter(None, (prefix, notice))),
            "data_status": "PARTIAL" if status in {"LIVE", "REFERENCE", "VERIFIED"} else status,
            "confidence": "LOW", "scope_incomplete": True,
            "answer_scope_gaps": list(dict.fromkeys([*(result.get("answer_scope_gaps") or []), *labels]))}


def _legacy_detail_gaps(query: str, intent: str) -> List[str]:
    """A general catalog paragraph cannot certify these specific requests.

    Exact typed cognition can answer before this legacy fallback is reached.
    """
    q = _norm(query)
    gaps = []
    if intent == "FOOD":
        if _has_term(q, "nguồn gốc"):
            gaps.append("nguồn gốc từng món")
        if _has_term(q, "cách thưởng thức"):
            gaps.append("cách thưởng thức từng món")
    if intent == "HISTORY" and any(_has_term(q, term) for term in (
            "mốc hình thành", "các giai đoạn hình thành", "dòng thời gian", "quá trình hình thành và biến đổi")):
        gaps.append("các mốc hình thành và biến đổi theo trình tự thời gian")
    return gaps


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


def _missing_subject_lines(place: Dict[str, Any], primary: str, query: str) -> List[str]:
    """Keep missing knowledge replies specific without recycling geography.

    Administrative location is useful only for an administrative/geographic
    request. An exact name is not evidence for a specialist topic.
    """
    name = str(place.get("name") or "địa điểm này")
    lines = []
    province = place.get("province")
    region = place.get("region")
    if primary in {"ADMIN", "GEOGRAPHY"} and province and region:
        if _norm(name) != _norm(str(province)):
            lines.append(f"{name} thuộc {province} ({region}).")
        else:
            lines.append(f"{name} thuộc vùng {region}.")
    if _requires_verified_detail(query, primary):
        lines.append(f"Chưa có đủ dữ kiện đúng chủ đề để trả lời cụ thể về {name}.")
    else:
        labels = {"HISTORY": "lịch sử", "FOOD": "ẩm thực", "CULTURE": "văn hóa",
                  "RELIGION": "tôn giáo và tín ngưỡng", "NATURE": "thiên nhiên",
                  "PEOPLE": "nhân vật và cộng đồng", "ECONOMY": "kinh tế",
                  "ARCHITECTURE": "kiến trúc", "FESTIVAL": "lễ hội",
                  "GUIDE_SCRIPT": "nội dung thuyết minh", "TRANSPORT": "giao thông",
                  "SERVICE": "dịch vụ du lịch"}
        topic = labels.get(primary)
        subject = f"{topic} tại {name}" if topic else name
        lines.append(f"Chưa có thông tin chi tiết về nội dung bạn hỏi: {subject}.")
    return lines


def _uncovered_subjects(places, facts):
    """An exact entity ID takes precedence over names for coverage accounting."""
    missing = []
    for place in places:
        names = {_norm(name) for name in (place.get("name"), (place.get("catalog") or {}).get("name")) if name}
        def matches(fact):
            if fact.get("entity_id"):
                return bool(place.get("entity_id") and fact["entity_id"] == place["entity_id"])
            candidates = (fact.get("destination"), fact.get("place"), (fact.get("catalog") or {}).get("name"))
            return any(_norm(name) in names for name in candidates if name)
        if not any(matches(fact) for fact in facts):
            missing.append(place)
    return missing


def _catalog_background_lines(places: List[Dict[str, Any]], primary: str, query: str):
    """Render only available topical background; keep missing destinations explicit."""
    if shared_knowledge_authority():
        return [], "UNKNOWN"
    field = {"FOOD": "food", "HISTORY": "history", "CULTURE": "culture"}.get(primary, "overview")
    lines, missing = [], []
    for place in places:
        catalog = place.get("catalog") or {}
        detail = catalog.get(field)
        if not isinstance(detail, str) or not detail.strip() or _norm(detail).startswith(("chưa có", "không có dữ liệu")):
            missing.append(place)
            continue
        lines.append(f"{place.get('name') or catalog.get('name')}: {detail.strip()}")
        if catalog.get("highlights") and primary in ("GUIDE_SCRIPT", "DESTINATION"):
            lines.append("  Điểm nổi bật: " + ", ".join(catalog["highlights"][:4]) + ".")
    if not lines:
        return [], "UNKNOWN"
    for place in missing:
        lines.extend(_missing_subject_lines(place, primary, query))
    return lines, "PARTIAL" if missing else "REFERENCE"


def _retain_cultural_background(result, plan):
    """Retain scoped, previously usable curated evidence as background only.

    No inferred subtopic, claim revision, complete coverage or verified
    answer is created. Exact typed evidence remains authoritative.
    """
    if (plan.get("action") != "LOOKUP" or plan.get("year")
            or plan.get("time_unresolved") or plan.get("excluded_topics")
            or result.get("cognition", {}).get("complete") is not False):
        return result
    jobs = plan.get("jobs") or []
    entities = {j["entity"]["entity_id"]: j["entity"] for j in jobs}
    if len(entities) != 1:
        return result
    eid, entity = next(iter(entities.items()))
    name = entity["name"]
    coverage = result["cognition"].get("coverage") or []
    allowed = {"topic:18": "CULTURE", "topic:20": "RELIGION"}
    wanted = {allowed[row["topic_id"]]: row["topic_id"] for row in coverage
              if row.get("entity_id") == eid and row.get("topic_id") in allowed
              and row.get("status") in {"MISSING", "REFERENCE"}
              and not row.get("conflict_count") and not row.get("unconfirmed_fact_count")}
    if not wanted:
        return result
    evidence = result.get("knowledge_evidence") or []
    seen = {str(row.get("fact") or "").strip() for row in evidence}
    facts = []
    for item in exact_place_claims([name], entity_ids=[eid]):
        if len(facts) >= 4:
            break
        if (item.get("status") != "VERIFIED"
                or item.get("source_type") not in {"curated_official_reference", "curated_publisher_reference"}
                or item.get("entity_id") not in (None, eid)
                or item.get("related_entity_id") or item.get("valid_to")
                or item.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION")
                or item.get("catalog") or item.get("domain") not in wanted):
            continue
        # A name-only legacy record must still be the exact resolved name.
        if not item.get("entity_id") and _norm(item.get("destination") or item.get("place") or "") != _norm(name):
            continue
        from source_freshness import temporal_status
        if temporal_status(item) != "CURRENT_OR_UNDATED":
            continue
        fact = _knowledge_fact_for_domain(item, item["domain"])
        urls = _published_source_urls(item)
        if not fact or fact in seen or not urls:
            continue
        seen.add(fact)
        facts.append({"entity_id": eid, "subject": name,
                      "claim_key": wanted[item["domain"]], "fact": fact,
                      "source": item.get("source") or "Tài liệu đã thẩm định",
                      "source_urls": urls, "status": "REFERENCE",
                      "background_only": True})
    if not facts:
        return result
    # Explicit reference background is not an exact answer to customs,
    # crafts or belief subfacets, and must not change the coverage matrix.
    result["answer"] += "\n\nThông tin nền tham khảo về " + name + ":\n" + "\n".join(
        "• " + row["fact"] for row in facts)
    result["knowledge_evidence"] = [*evidence, *facts]
    result["sources"] = list(dict.fromkeys([*(result.get("sources") or []),
                                           *(row["source"] for row in facts)]))
    if result.get("data_status") == "UNKNOWN":
        result["data_status"] = "REFERENCE"
        result["confidence"] = "MEDIUM"
    return result


def _retain_regional_culture_context(result, plan):
    """Read already public exact provincial facets as labelled context only.

    The destination and its containing administrative unit are distinct
    identities. Never substitute a province claim for a local claim.
    """
    if (plan.get("action") != "LOOKUP" or plan.get("year")
            or plan.get("time_unresolved") or plan.get("excluded_topics")
            or plan.get("causal_scope_gap") or plan.get("response_focus_gap")
            or result.get("cognition", {}).get("complete") is not False):
        return result
    jobs = plan.get("jobs") or []
    entities = {job["entity"]["entity_id"]: job["entity"] for job in jobs}
    if len(entities) != 1:
        return result
    eid, entity = next(iter(entities.items()))
    if (entity.get("entity_type") != "DESTINATION"
            or entity.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE"}
            or not entity.get("is_geographic")
            or entity.get("parent_destination")):
        return result
    name = entity.get("name") or ""
    unit = entity.get("admin_unit") or ""
    from province_data import PROVINCES_CURRENT
    matches = [p for p in PROVINCES_CURRENT if _norm(p["name"]) == _norm(unit)]
    if len(matches) != 1:
        return result
    province = matches[0]
    # Only a same-name destination/administrative pair; never generalize
    # from its containing province to a differently named town or site.
    short = re.sub(r"(?i)^(?:tỉnh|thành phố)\s+", "", province["name"])
    if _norm(short) != _norm(name):
        return result
    parent_id = "adm:" + str(province["code"])
    if parent_id == eid:
        return result
    allowed = {"topic:18", "topic:18/customs", "topic:20", "topic:25"}
    missing = {row["topic_id"] for row in result["cognition"].get("coverage", [])
               if row.get("entity_id") == eid and row.get("topic_id") in allowed
               and row.get("status") in {"MISSING", "REFERENCE"}
               and not row.get("conflict_count") and not row.get("unconfirmed_fact_count")}
    if not missing:
        return result
    from knowledge_cognition import synthesize, BY_ID
    regional = {"entity_id": parent_id, "name": province["name"],
                "entity_type": "PROVINCE", "is_geographic": True}
    # Use the ordinary public snapshot and exact selection confirmation,
    # not the candidate seed or a review packet. Never broaden the lookup.
    regional_plan = {"action": "LOOKUP", "topics": sorted(missing),
                     "excluded_topics": [], "scope_mode": "SHARED",
                     "duration_minutes": None,
                     "jobs": [{"entity": regional, "facet": f, "label": BY_ID[f][1],
                               "strict": True} for f in sorted(missing)]}
    regional_result = synthesize(regional_plan)
    available = {row["topic_id"] for row in regional_result["cognition"]["coverage"]
                 if row.get("entity_id") == parent_id and row.get("status") == "AVAILABLE"
                 and not row.get("conflict_count") and not row.get("unconfirmed_fact_count")}
    evidence = result.get("knowledge_evidence") or []
    seen = {row.get("fact") for row in evidence if isinstance(row.get("fact"), str)}
    references = []
    for row in regional_result.get("knowledge_evidence") or []:
        if len(references) >= 4:
            break
        if (row.get("entity_id") != parent_id or row.get("claim_key") not in available
                or row.get("status") != "VERIFIED" or not row.get("claim_ids")
                or not row.get("source_urls") or not isinstance(row.get("fact"), str)
                or not row["fact"].strip() or row["fact"] in seen):
            continue
        seen.add(row["fact"])
        references.append({**row, "status": "REFERENCE", "background_only": True,
                           "regional_context_only": True})
    if not references:
        return result
    result["answer"] += ("\n\nBối cảnh tham khảo ở phạm vi " + province["name"]
                         + " (không thay cho dữ kiện riêng của " + name + "):\n"
                         + "\n".join("• " + row["fact"] for row in references))
    result["knowledge_evidence"] = [*evidence, *references]
    result["sources"] = list(dict.fromkeys([*(result.get("sources") or []),
                                           *(row["source"] for row in references)]))
    if not evidence:
        result["answer"] += f"\n\nBạn muốn hỏi về điểm đến {name} hay phạm vi {province['name']}?"
        result["scope_resolution"] = {"state": "UNRESOLVED_IDENTITY", "candidate_entity_ids": [eid, parent_id]}
    if result.get("data_status") == "UNKNOWN":
        result["data_status"] = "REFERENCE"
        result["confidence"] = "MEDIUM"
    return result


def _legacy_evidence_identity(item, fact, urls):
    """Keep approved ledger lineage only for the actual rendered claim."""
    from knowledge_claims import explicit_topic_id
    ids = item.get("claim_ids")
    entity = item.get("entity_id")
    topic = explicit_topic_id(item.get("topic_id"))
    if (item.get("source_type") != "verified_knowledge" or item.get("status") != "VERIFIED"
            or not isinstance(entity, str) or not entity.strip() or not topic
            or not isinstance(ids, list) or not ids
            or not all(isinstance(i, str) and i.strip() for i in ids)
            or not urls or item.get("catalog")
            or fact != str(item.get("summary") or item.get("content") or "").strip()):
        return {}
    return {"entity_id": entity, "topic_id": topic, "claim_ids": list(dict.fromkeys(ids))}


def _can_skip_inline_reference_research(query, primary, places, facts, status):
    """Avoid blocking on unused reference acquisition for an exact sourced lookup.

    This is deliberately narrow: missing, multi-place, causal, operational,
    and detailed requests remain on their existing review path.
    """
    if (status != "VERIFIED" or len(places) != 1 or not facts
            or primary not in {"HISTORY", "CULTURE", "FOOD", "ARCHITECTURE", "RELIGION", "NATURE", "ECONOMY"}
            or _requires_verified_detail(query, primary) or _legacy_detail_gaps(query, primary)
            or re.search(r"\b(?:vì sao|tại sao|nguyên nhân|ảnh hưởng|ý nghĩa|so sánh|quá trình|nguồn gốc|chi tiết)\b", _norm(query))):
        return False
    entity = places[0].get("entity_id")
    return bool(entity) and all(
        item.get("entity_id") == entity
        and _legacy_evidence_identity(item, _knowledge_fact_for_domain(item, primary),
                                      _published_source_urls(item))
        for item in facts)


def _weather_reference_steps(places, status):
    """Directions for manual checking only. No data or source evidence is added."""
    from source_registry import official_weather_reference
    official = official_weather_reference()
    steps = [f'Mở {official["urls"][0]} của {official["publisher"]}, chọn địa phương cần đến '
             'và đối chiếu bản tin mưa, gió cùng cảnh báo với khung giờ đưa đoàn đi.']
    if status == "UNKNOWN":
        for place in places:
            station = official_weather_reference(place.get("entity_id")).get("station_reference")
            if station:
                steps.append(f'Trang tham khảo cho {station["label"]}: {station["url"]}. '
                             'Hãy kiểm tra thời điểm phát hành và ngày dự báo.')
    return list(dict.fromkeys(steps))


def _missing_weather_checks(question):
    """Preserve the guide's actual question even when the provider is unavailable."""
    from answer_focus import operational_focus
    focuses = operational_focus(question, "WEATHER")
    checks = []
    if "FORECAST" in focuses:
        checks.append("Khi tra bản tin, kiểm tra đúng địa điểm, ngày áp dụng và giờ phát hành trước khi dùng số liệu cho đoàn.")
    if "HAZARDS" in focuses:
        checks.append("Chưa thể đánh giá rủi ro từ dự báo. Hãy kiểm tra cảnh báo tại điểm và xác nhận phương án dự phòng với điều hành trước khi đưa đoàn đi.")
    return checks


def _reviewed_weather_alerts(places, target_date):
    """Read one reviewed snapshot independently of forecast provider success."""
    from official_hazard_alerts import active_alerts, read_reviewed_snapshot
    snapshot = read_reviewed_snapshot()
    messages, sources = [], []
    for place in places:
        official = active_alerts(place, dates=[target_date] if target_date else None, snapshot=snapshot)
        messages.extend(official["messages"])
        sources.extend(official["sources"])
    return list(dict.fromkeys(messages)), list(dict.fromkeys(sources))


def _journey_weather_details(question, by_place, state, today, *, dated=False):
    """Reuse provider analysis only for fresh, in-window journey receipts."""
    if state not in {"LIVE", "CACHE", "PARTIAL"}:
        return []
    from answer_focus import operational_focus
    from weather_tour_analysis import align_forecast_slots, describe_impact, focused_forecast_details
    focuses = operational_focus(question, "WEATHER")
    forecast = "FORECAST" in focuses and not dated  # Dated answers already display the measurements.
    hazards = "HAZARDS" in focuses
    if not (forecast or hazards):
        return []
    lines, assessed = [], []
    for name, values in by_place.items():
        # Reject malformed dates and conflicting slots. The impact renderer
        # expects the same validated weather codes as direct provider answers.
        rows = [dict(row, code=planning_metric(row, "code"))
                for row in align_forecast_slots(values, today) if has_forecast_values(row)]
        if not rows:
            continue
        details = focused_forecast_details(rows, ["FORECAST"]) if forecast else []
        if hazards:
            assessed.extend(rows)
            details.extend(describe_impact(rows))
        if details:
            lines.append(name + " – " + " ".join(details))
    if assessed:
        lines.extend(focused_forecast_details(assessed, ["HAZARDS"]))
    return lines


def _registry_scope_answer(places, primary, *, focuses=()):
    """Render exact administrative scope; related POIs are not measured proximity."""
    from coverage_registry import current_province_for_place
    from province_data import PROVINCE_CATALOG_CURRENT
    lines, sources, missing = [], [], []
    supported = 0
    for place in places:
        name = str(place.get("name") or "Địa điểm này")
        province = current_province_for_place(place) or {}
        unit = province.get("name")
        kind = province.get("type")
        region = province.get("region") or place.get("region")
        parent = str(place.get("parent_destination") or "").strip()
        covered = bool(unit and kind)
        if unit:
            prefix = (f"{name} là địa danh thuộc khu vực {parent}; đơn vị hành chính cấp tỉnh hiện hành: "
                      if parent else f"{name} thuộc đơn vị hành chính cấp tỉnh: ")
            if not parent and _norm(name) == _norm(unit):
                prefix = f"{name} là đơn vị hành chính cấp tỉnh: "
            lines.append(prefix + unit + (f" (loại đơn vị: {kind})" if kind else "")
                         + (f", vùng {region}." if region else "."))
            sources.append("Vietnam Province Catalog " + str(PROVINCE_CATALOG_CURRENT["version"]))
        elif region:
            lines.append(f"{name} được ghi nhận trong vùng {region}; đơn vị hành chính cấp tỉnh hiện hành chưa được xác minh trong hồ sơ.")
            sources.append("HDVIA Coverage Registry")
        else:
            lines.append(f"Chưa xác định được đơn vị hành chính cấp tỉnh của {name} từ hồ sơ hiện có.")
        if primary == "GEOGRAPHY" and (not focuses or "NEARBY_POI" in focuses):
            catalog = place.get("catalog") or {}
            highlights = [str(x) for x in (catalog.get("highlights") or []) if str(x).strip()]
            if highlights:
                lines.append(f"Các địa danh/POI liên quan đến {name} được liên kết trong hồ sơ: "
                             + "; ".join(highlights[:8]) + ".")
                if "NEARBY_POI" in focuses:
                    lines.append("Các điểm trên là địa danh liên quan trong hồ sơ; khoảng cách thực tế từ " + name + " cần kiểm tra riêng.")
            elif any(item.get("domain") == "GEOGRAPHY"
                     and item.get("source_type") == "curated_official_reference"
                     and _knowledge_fact_for_domain(item, "GEOGRAPHY")
                     for item in exact_place_claims([name])):
                pass
            else:
                lines.append(f"Hồ sơ hiện chưa có danh sách POI lân cận đã xác minh cho {name}.")
                # Administrative identity or catalogue metadata alone does
                # not establish the requested nearby-POI coverage.
                covered = False
        if covered:
            supported += 1
        else:
            missing.append(name)
    status = ("VERIFIED" if supported == len(places) and supported else
              "PARTIAL" if supported else "UNKNOWN")
    return lines, status, list(dict.fromkeys(sources)), missing


class ConversationIntelligenceEngine:
    VERSION = "1.2.0-smart-reasoning-point-intelligence"

    def __init__(self, external_enricher=None):
        self.external_enricher = external_enricher

    def set_external_enricher(self, external_enricher):
        self.external_enricher = external_enricher

    def _coordinates_for_place(self, place: Dict[str, Any]):
        from geo_temporal_intelligence import _point, exact_vietnam_geocode
        point=_point(place)
        if point is not None:
            return point["lat"],point["lon"]
        name=str(place.get("name") or "").strip()
        if not name:
            return None,None
        try:
            # Share the bounded adapter cache and provider-budget guard with
            # Journey AI. The old per-engine cache never expired and bypassed
            # the configured live-geocoding switch and request coalescing.
            # Reapply exact Vietnam identity checks even on a cache hit.
            coords=exact_vietnam_geocode(name,OPEN_API_ADAPTER.geocode_exact(name, entity_id=place.get("entity_id")))
        except Exception:
            coords=None
        return coords if coords is not None else (None,None)

    def detect_intents(self, query: str) -> List[str]:
        """Detect intents by evidence and rank the user's actual request first."""
        q = _norm(query)
        if self._historic_safety_name_rank(query):
            return ["HISTORY"]
        from festival_outcomes import an_vinh_reading_request
        if an_vinh_reading_request(query):
            return ["FESTIVAL"]
        historical_object = (request_phrase(query, "ngày trước", "trước kia", "thời xưa", "đầu tiên")
                             and request_phrase(query, "tuyến phố", "tuyến xe", "con đường")
                             and not request_phrase(query, "đi từ", "chỉ đường", "bao xa"))
        if historical_object:
            return "HISTORY"

        if _vehicle_access(q):
            return ["ROUTE"]
        scores: Dict[str, int] = {}
        if q.startswith(("thoi tiet ", "du bao ")):
            scores["WEATHER"] = 8
        food_request, _ = split_food_request(query)
        food_request = _norm(food_request)
        phrase_matches = prepared_phrase_matcher(q)
        architecture = phrase_matches(*INTENTS["ARCHITECTURE"])
        for intent, terms in INTENTS.items():
            subject = food_request if intent == "FOOD" else q
            accent_variants = intent == "ARCHITECTURE" or (
                architecture and intent in {"PRICE", "OPENING_HOURS", "CURRENT_STATUS"})
            matches = (term for term in terms if phrase_matches(term)) if accent_variants else (
                term for term in terms if _has_term(subject, term)
                or (intent == "FESTIVAL" and term != "sự kiện" and phrase_matches(term))
                or (intent == "HISTORY" and term == "lịch sử" and phrase_matches(term)))
            score = sum(1 + (len(term.split()) > 1) for term in matches)
            if score:
                scores[intent] = scores.get(intent, 0) + score
        boosts = {
            "ITINERARY": ("lập lịch trình", "lập hành trình", "phân tích hành trình", "phân tích lịch trình", "tối ưu hành trình", "kiểm tra hành trình"),
            "ROUTE": ("mất bao lâu", "bao lâu để đi", "khoảng cách", "quãng đường", "đi từ"),
            "WEATHER": ("thời tiết", "có mưa không", "mưa không", "nhiệt độ", "gió thế nào", "dự báo"),
            "CURRENT_STATUS": ("hôm nay thế nào", "hôm nay ra sao", "hiện tại thế nào", "bây giờ thế nào", "tình hình hôm nay"),
            "PLAN_B": ("nếu mưa", "nếu trời mưa", "plan b", "phương án dự phòng", "phương án thay thế"),
            "RISK": ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn"),
        }
        for intent, markers in boosts.items():
            if any(_has_term(q, marker) for marker in markers):
                scores[intent] = scores.get(intent, 0) + 4
        from guide_request_policy import explicit_intro_script, explicit_route_script
        if explicit_intro_script(query):
            scores.setdefault("GUIDE_SCRIPT", 2)

        # A compact route brief such as "Đà Nẵng - Hội An - Huế 3 ngày"
        # is still an itinerary request even when it contains none of the
        # explicit words "lịch trình" or "hành trình". Treat duration +
        # multiple recognized places as a strong itinerary signal.
        duration_match = re.search(r"\b\d{1,2}\s*(?:ngày|days?)\b", q)
        local_places = None
        if duration_match and not any(key in scores for key in ("WEATHER", "CURRENT_STATUS")) and not re.search(r"\b(?:so sánh|so sanh)\b", q):
            local_places = self._local_geographic_places(query) or []
            if len(local_places) >= 2:
                scores["ITINERARY"] = scores.get("ITINERARY", 0) + 6

        # Unit and timetable questions can lack the existing "bao xa"/"mất bao lâu"
        # phrases. Require an unambiguous geographic pair for this extra cue.
        if ("ROUTE" not in scores and "ITINERARY" not in scores
                and route_request_cue(query)):
            local_places = self._local_geographic_places(query)
            if local_places and len(local_places) == 2:
                scores["ROUTE"] = 4

        if "ROUTE" in scores or "ITINERARY" in scores:
            if explicit_route_script(query):
                scores.setdefault("GUIDE_SCRIPT", 2)
                # A route in a narration request supplies the subject scope.
                # Fetch travel context only for an explicit operational ask.
                route_requirements = ("lộ trình", "chỉ đường", "đi bao lâu", "mất bao lâu", "bao lâu để đi",
                                      "bao xa", "khoảng cách", "quãng đường", "thời gian di chuyển", "tuyến thay thế")
                if not any(_has_term(q, term) for term in route_requirements):
                    scores.pop("ROUTE", None)
                if not any(_has_term(q, term) for term in boosts["ITINERARY"] + ("lập tour",)):
                    scores.pop("ITINERARY", None)

        if not scores:
            return ["GENERAL_QA"]
        order={name:i for i,name in enumerate(INTENTS)}
        ranked=[k for k,_ in sorted(scores.items(), key=lambda kv:(-kv[1], order[kv[0]]))]
        if "DESTINATION" not in ranked and not any(x in ranked for x in ("ITINERARY","WEATHER","CURRENT_STATUS","ROUTE","PLAN_B","RISK")):
            if local_places is None:
                local_places = self._local_geographic_places(query)
            if local_places:
                ranked.append("DESTINATION")
        return ranked

    def _primary_intent(self, query: str, intents: List[str]) -> str:
        """Choose the user's requested action, not incidental context words."""
        q=_norm(query)
        # In this exact place name "Gió" is not a weather request. Keep all
        # forecast, sea, risk and multi-site queries on the operational path.
        site = re.fullmatch(r"(giới thiệu|thuyết minh|tổng quan)(?: về)? eo gió(?: nhơn lý)?[?.!]?", q)
        if site:
            return "GUIDE_SCRIPT" if site[1] == "thuyết minh" else "DESTINATION"
        if self._historic_safety_name_rank(query):
            return "HISTORY"

        # An edition's programme and actual outcomes require different evidence
        # from an account of the recurring festival.
        from festival_outcomes import (an_vinh_reading_request, commemoration_request, edition_detail,
                                       festival_outcome_request, ritual_profile_request)
        if commemoration_request(query) or an_vinh_reading_request(query) or ritual_profile_request(query):
            return "FESTIVAL"
        if edition_detail(query, today=datetime.now(LOCAL).date()):
            return "CURRENT_EVENTS"
        event = request_phrase(query, "sự kiện")
        festival = request_phrase(query, "lễ hội", "festival")
        historic_event = (request_phrase(query, "sự kiện lịch sử", "sự kiện trong lịch sử")
                          or event and not festival and (
                              request_phrase(query, "trong lịch sử")
                              or request_phrase(query, "đã diễn ra", "đã xảy ra")
                              and bool(re.search(r"\b(?:năm|nam) \d{3,4}\b", q))
                          ))
        if not historic_event and festival_outcome_request(query):
            return "CURRENT_EVENTS"
        # An explicit itinerary request retains its structure even when weather or
        # distance is requested as a supporting analysis.
        if any(_has_term(q, m) for m in ("lập hành trình", "lập lịch trình", "lập tour", "phân tích hành trình", "tối ưu hành trình", "kiểm tra hành trình")):
            return "ITINERARY"

        if _vehicle_access(q):
            return "ROUTE"
        if _route_alternative_requested(query):
            return "ROUTE"

        if (re.search(r"\bnếu\b[^.!?]{0,65}\b(?:mưa|bão)\b[^.!?]{0,25}\bthì\b", q)
                and any(_has_term(q, marker) for marker in ("đi đâu", "làm gì", "đổi lịch", "phương án"))):
            return "PLAN_B"

        if not historic_event and request_phrase(query, "lễ hội", "sự kiện", "festival"):
            from tourism_temporal_policy import festival_request
            stage = festival_request(query, explicit_programme_only=True)
            if stage in {"ACTUAL_OUTCOME", "IN_PROGRESS", "ANNOUNCED_PROGRAMME"}:
                return "CURRENT_EVENTS"

        if re.fullmatch(r".{1,90} (?:ở đâu|o dau)", q) and not any(
                intent in intents for intent in ("FOOD", "SERVICE", "ACCOMMODATION", "ROUTE")):
            return "GEOGRAPHY"

        # A request for multiple service categories must not collapse to lodging.
        from answer_focus import SERVICE_GROUPS
        if sum(any(_has_term(q, m) for m in group) for group in SERVICE_GROUPS) >= 2:
            return "SERVICE"

        # Guide FAQ is a task, not a geographic definition or lookup.
        if "du khách" in q or "hdv" in q:
            from knowledge_cognition import guide_faq_subject
            if guide_faq_subject(query, self.recognition(query)):
                return "GUIDE_SCRIPT"

        # Prioritize explicit guide drafts before transportation cue matching.
        # Typed synthesis uses the same request helpers.
        from guide_request_policy import explicit_intro_script, explicit_route_script
        if explicit_intro_script(query) or explicit_route_script(query):
            return "GUIDE_SCRIPT"

        # Hard semantic anchors: these task phrases are authoritative even if
        # the ranked intent list is incomplete because of an alias/normalization
        # edge case. This keeps the answer layer from falling back to GENERAL_QA.
        # Interpret symbolic imagery only for a verified explanation key.
        if re.match(r"^(?:phân tích |giải thích )?ý nghĩa (?:của )?hình ảnh ", q):
            from knowledge_cognition import plan_query
            plan = plan_query(query, self.recognition(query), "GENERAL_QA")
            if plan and plan.get("action") == "EXPLAIN":
                return "GENERAL_QA"
        if any(term in q for term in ("ưu tiên", "uu tien", "trải nghiệm nổi bật", "trai nghiem noi bat")):
            from knowledge_cognition import visit_preference
            if visit_preference(query, self.recognition(query)):
                return "TOURISM"
        hard_subject_rules=(
            ("ROUTE", ("tuyến từ", "lộ trình", "tuyến thay thế", "khoảng cách", "bao xa", "đi từ")),
            ("WEATHER", ("thời tiết", "dự báo", "nhiệt độ", "mưa bão", "nắng nóng", "gió")),
            ("MEDIA", ("ảnh nào", "ảnh chụp", "ảnh đại diện", "ảnh minh họa", "ảnh đã kiểm chứng", "xem ảnh", "ảnh/video", "kho ảnh", "video", "hình ảnh", "tư liệu truyền thông", "gắn sai địa điểm")),
            ("RELATIONSHIPS", ("liên hệ", "mối liên hệ", "liên quan", "kết nối với")),
            ("GUIDE_SCRIPT", ("thuyết minh", "hdv nên nói gì", "kinh nghiệm dẫn khách", "nói với khách", "bài thuyết minh", "kịch bản")),
            ("ARCHITECTURE", ("kiến trúc", "công trình", "phong cách kiến trúc")),
            ("NATURE", ("địa hình", "địa chất", "cảnh quan", "hệ sinh thái")),
            ("TOURISM", ("điểm tham quan", "tham quan gì", "trải nghiệm", "hoạt động du lịch")),
        )
        for intent, markers in hard_subject_rules:
            if (request_phrase(q, *markers) if intent == "ARCHITECTURE"
                    else any(_has_term(q, m) for m in markers)):
                return intent

        if historic_event:
            return "HISTORY"
        visit_intents = {"GENERAL_QA", "DESTINATION", "SERVICE", "ACCESSIBILITY", "SHOPPING",
                         "PRICE", "TOURISM", "CURRENT_STATUS"}
        sheltered_seating = (request_phrase(query, "chỗ ngồi", "ghế ngồi", "ghế nghỉ")
                             and request_phrase(query, "tránh mưa", "ngày mưa", "trời mưa", "khi mưa")
                             and not request_phrase(query, "dự báo", "nhiệt độ"))
        if set(intents) <= (visit_intents | ({"WEATHER"} if sheltered_seating else set())):
            from answer_focus import visitor_detail
            detail = visitor_detail(query)
            if detail:
                return "SERVICE" if detail == "PAYMENT" else "ACCESSIBILITY"
        if ("làng chài" in q or "lang chai" in q) and len(q) <= 180:
            from answer_recovery import coastal_community_target
            if coastal_community_target(query, self.recognition(query)):
                return "PEOPLE"
        if set(intents) <= {"GENERAL_QA", "DESTINATION", "PEOPLE", "FOOD", "ECONOMY"}:
            from answer_recovery import coastal_production_request
            if coastal_production_request(query):
                return "PEOPLE"

        food_request, _ = split_food_request(query)
        if food_serving_request(food_request):
            return "FOOD"

        # Price and opening hours are separate operational needs. The
        # current qualifier applies to both rather than becoming weather.
        if {"PRICE","OPENING_HOURS"} <= set(intents):
            dimensions=set(self._query_contract(query,"CURRENT_STATUS",[])["requested_dimensions"])
            if {"price","opening_hours"} <= dimensions <= {"price","opening_hours","current"}:
                return "CURRENT_STATUS" if "current" in dimensions else "PRICE"

        rules=(
            ("PLAN_B", ("nếu mưa", "nếu trời mưa", "plan b", "phương án dự phòng", "phương án thay thế")),
            ("ITINERARY", ("phân tích hành trình", "phân tích lịch trình", "đánh giá hành trình", "kiểm tra hành trình", "tối ưu hành trình", "lập lịch trình", "lập hành trình")),
            ("ROUTE", ("mất bao lâu", "bao lâu để đi", "bao xa", "mất bao xa", "khoảng cách", "quãng đường", "thời gian di chuyển", "đi từ", "lộ trình", "tuyến thay thế")),
            ("WEATHER", ("thời tiết", "có mưa không", "mưa không", "nhiệt độ", "gió", "bão", "dự báo", "rủi ro mưa", "mưa bão", "nắng nóng")),
            ("RISK", ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn", "đường xấu")),
            ("PRICE", ("giá bao nhiêu", "chi phí", "giá vé", "vé bao nhiêu", "ngân sách")),
            ("CURRENT_STATUS", ("hôm nay", "hiện tại", "bây giờ", "tình hình hôm nay", "thay đổi gần đây", "cần cập nhật", "xác minh lại", "thông tin mới", "điểm mới", "quy định mới")),
        )
        for intent,markers in rules:
            if intent in intents and any(_has_term(q, m) for m in markers):
                return intent
        if _has_term(q, "có gì mới") or _has_term(q, "có thay đổi gì gần đây"):
            from reviewed_operational_changes import is_recent_change_request
            recognition = self.recognition(query)
            entities = recognition.get("entities", [])
            if (len(entities) == 1 and entities[0].get("is_geographic")
                    and not recognition.get("ambiguities") and not recognition.get("unresolved_specific")
                    and is_recent_change_request(query, entities[0]["name"])):
                return "CURRENT_STATUS"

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
            if intent in intents and any(_has_term(q, m) for m in markers):
                return intent

        subject_rules=(
            ("HISTORY", ("lịch sử", "triều đại", "vua", "chiến tranh", "mốc hình thành", "quá trình hình thành", "biến đổi", "giai đoạn")),
            ("FESTIVAL", ("sự kiện văn hóa", "lễ hội", "festival", "ngày hội", "sự kiện sắp tới", "thời gian tổ chức", "hoạt động của các sự kiện")),
            ("CULTURE", ("văn hóa", "phong tục", "truyền thống", "tập quán")),
            ("FOOD", ("ẩm thực", "đặc sản", "món ăn", "món gì đặc trưng", "cách thưởng thức", "nguồn gốc món", "món đặc trưng", *FOOD_MENU_CUES)),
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
            ("TOURISM", ("trải nghiệm", "đi đâu", "tham quan gì", "hoạt động du lịch", "nên tham quan", "thời điểm tham quan")),
            ("GEOGRAPHY", ("địa lý", "vị trí địa lý", "địa hình địa lý")),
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
            subject = _norm(food_request) if intent == "FOOD" else q
            matched = any(_has_term(subject, marker) for marker in markers)
            if intent == "FESTIVAL":
                matched |= request_phrase(query, *(marker for marker in markers if marker != "sự kiện"))
            if intent in intents and matched:
                # Vehicle words supply context for a two-endpoint route request.
                # Keep general transport, fares and single-place questions intact.
                if (intent == "TRANSPORT" and "ROUTE" in intents and route_request_cue(query)
                        and len(self._local_geographic_places(query) or []) == 2):
                    return "ROUTE"
                return intent
        # Explicit destination requests outrank incidental audience context.
        if "GEOGRAPHY" in intents and any(_has_term(q, m) for m in ("ở đâu", "vị trí", "địa lý")):
            return "GEOGRAPHY"
        if "DESTINATION" in intents and any(_has_term(q, m) for m in ("có gì", "nổi bật", "điểm đến", "giới thiệu")):
            return "DESTINATION"
        # A locality title is not an administrative request about a named craft.
        if ("ADMIN" in intents and re.fullmatch(r"nghề sơn mài (?:ở|tại|của) .+", q.rstrip("?.!"))):
            from knowledge_cognition import _without_names
            rec = self.recognition(query)
            if (len(rec.get("entities", ())) == 1 and not rec.get("ambiguities")
                    and not rec.get("unresolved_specific") and rec.get("purpose") == "LOOKUP"
                    and re.fullmatch(r"nghề sơn mài (?:ở|tại|của)(?: zzsubjectboundaryzz)+",
                                     _without_names(query, rec))):
                return "CULTURE"
        # The province/city title can be part of the recognized name.
        # A registry question or any extra constraint fails the full match.
        if (intents and intents[0] in {"ADMIN", "GENERAL_QA"}
                and set(intents) <= {"ADMIN", "DESTINATION", "GENERAL_QA"}):
            from knowledge_cognition import is_place_overview
            if is_place_overview(query, self.recognition(query)):
                return "DESTINATION"
        # Audience/profile requests win when the user asks what that group should notice/do.
        if "TOURIST_PROFILE" in intents and any(_has_term(q, m) for m in ("khách ấn", "khách hàn", "khách nhật", "khách trung", "khách quốc tế", "khách việt")) and any(_has_term(q, m) for m in ("lưu ý", "quan tâm", "phù hợp", "nên giới thiệu", "nên thuyết minh")):
            return "TOURIST_PROFILE"
        # Narrow semantic aliases only when the existing intent route has no
        # specific task and one geographical identity has been resolved.
        if (not intents or intents[0] in {"GENERAL_QA", "DESTINATION"}) and any(
                _has_term(q, term) for term in ("hình thành và phát triển", "phát triển qua các thời kỳ")):
            recognized = self.recognition(query)
            if (recognized.get("purpose") == "LOOKUP" and not recognized.get("ambiguities")
                    and not recognized.get("unresolved_specific") and len(recognized.get("entities", [])) == 1
                    and recognized["entities"][0].get("is_geographic")):
                return "HISTORY"
        return intents[0] if intents else "GENERAL_QA"

    @timed_phase("resolve_ms")
    def resolve_places(self, query: str) -> List[Dict[str, Any]]:
        cache = _place_resolution_cache.get()
        if cache is None:
            return self._resolve_places_uncached(query)
        # Exact query text matters for external entity resolution. Distinct
        # rewritten queries and engine instances retain their own resolution.
        key = (self, query)
        if key not in cache:
            result = self._resolve_places_uncached(query)
            cache[key] = deepcopy(result)
            return result
        return deepcopy(cache[key])

    @timed_phase("recognition_ms")
    def recognition(self, query: str) -> Dict[str, Any]:
        cache = _place_resolution_cache.get()
        if cache is None:
            return recognize(query)
        key = ("recognition", query)
        if key not in cache:
            cache[key] = recognize(query)
        return deepcopy(cache[key])

    def _local_geographic_places(self, query: str) -> List[Dict[str, Any]] | None:
        """Return local geographic matches, or None when their identity is unsafe."""
        recognition = self.recognition(query)
        entities = recognition["entities"]
        if (recognition["ambiguities"] or recognition["unresolved_specific"]
                or any(not entity["is_geographic"] for entity in entities)):
            return None
        return entities

    def _resolve_places_uncached(self, query: str) -> List[Dict[str, Any]]:
        entities = self._local_geographic_places(query)
        if entities is None:
            return []
        if entities:
            from coverage_registry import scoped_administration

            return [scoped_administration(entity) for entity in entities]
        # External resolution can help with a genuinely new name, but a broad
        # provider hit or a substring match cannot become the resolved subject.
        allow_external_resolution = os.environ.get("HDVIA_AUTO_ENTITY_RESOLVE", "0").strip().lower() in {"1", "true", "yes", "on"}
        if not query.strip() or not allow_external_resolution or has_unqualified_person(query):
            return []
        try:
            result = EntityResolver(OPEN_API_ADAPTER).resolve(query)
            if result.get("confidence") not in {"HIGH", "MEDIUM"} or not result.get("wikidata"):
                return []
            label = result["wikidata"].get("label") or ""
            name = str(result.get("canonical_name") or label).strip()
            query_words = " " + normalize_recognition(query) + " "
            if (not name or known_person_name(name) or known_person_name(label)
                    or not any(normalize_recognition(alias)
                               and " " + normalize_recognition(alias) + " " in query_words
                               for alias in (name, label))):
                return []
            return [{"name": name, "canonical_name": name, "entity_type": "PLACE",
                     "entity_resolution": result, "province": "", "region": ""}]
        except Exception:
            return []

    def _historic_safety_name_rank(self, query: str) -> bool:
        from knowledge_recognition import normalize
        if " an toan khu " not in f" {normalize(query, fold=True)} ":
            return False
        from heritage_scope import historical_safety_name_rank_request
        return historical_safety_name_rank_request(query, self.recognition(query))

    def _query_contract(self, query: str, primary: str, places: List[Dict[str, Any]],
                        *, field_reference: bool = False) -> Dict[str, Any]:
        """Convert a natural-language request into a small executable contract.

        The contract is intentionally transparent and deterministic so the engine
        can prove which part of the question it answered and which context it used.
        """
        q = _norm(query)
        requested = []
        markers = {
            "weather": ("thời tiết", "mưa", "nhiệt độ", "gió", "bão", "dự báo"),
            "distance": ("khoảng cách", "quãng đường", "bao lâu", "di chuyển"),
            "history": ("lịch sử", "mốc hình thành", "quá trình hình thành", "triều đại", "vua", "chiến tranh"),
            "culture": ("văn hóa", "phong tục", "truyền thống", "di sản"),
            "people": ("dân tộc", "dân số", "dân cư", "danh nhân", "nhân vật lịch sử"),
            "festival": ("lễ hội", "ngày hội", "festival"),
            "food": ("ẩm thực", "đặc sản", "món ăn", "ăn gì"),
            "architecture": INTENTS["ARCHITECTURE"],
            "price": ("giá vé", "giá bao nhiêu", "vé bao nhiêu"),
            "opening_hours": ("giờ mở cửa", "giờ tham quan", "giờ đóng cửa"),
            "script": ("thuyết minh", "kịch bản", "nói với khách", "giới thiệu"),
            "risk": ("rủi ro", "cảnh báo", "nguy hiểm", "an toàn"),
            "plan_b": ("plan b", "nếu mưa", "phương án dự phòng", "thay thế"),
            "current": ("hôm nay", "hiện tại", "bây giờ", "đang diễn ra"),
        }
        phrase_matches = prepared_phrase_matcher(q)
        architecture = phrase_matches(*markers["architecture"])
        for key, vals in markers.items():
            accent_variants = key == "architecture" or (architecture and key in {"price", "opening_hours", "current"})
            matches = phrase_matches(*vals) if accent_variants else any(_has_term(q, v) for v in vals)
            if matches:
                requested.append(key)
        if primary == "HISTORY" and self._historic_safety_name_rank(query):
            requested = [key for key in requested if key != "risk"]
            if "history" not in requested:
                requested.append("history")
        day_refs = sorted(set(int(x) for x in re.findall(r"ngày\s*(\d{1,2})", q)))
        duration = re.search(r"\b(\d{1,2})\s*(?:ngày|days?)\b", q)
        if field_reference:
            # The reference resolves a specific fact. Calendar dates in that
            # fact are not tour days, and the guide's role is just context.
            requested = [primary.lower()]
            day_refs, duration = [], None
        from knowledge_lifecycle_policy import for_query
        dimensions=requested or [primary.lower()]
        from answer_focus import operational_focus
        return {
            "primary": primary,
            "requested_focuses": operational_focus(query, primary, places=places),
            "requested_dimensions": dimensions,
            "knowledge_lifecycle":for_query(primary,dimensions,query),
            "places": [p.get("name") for p in places],
            "place_count": len(places),
            "days_mentioned": day_refs,
            "duration_days": int(duration.group(1)) if duration else None,
            "answer_scope": "requested_only",
            "preserve_all_places": len(places) > 1,
        }

    def _source_class(self, item: Dict[str, Any]) -> str:
        if item.get("source") == "HDVIA Destination Catalog" and item.get("catalog"):
            return "EDITORIAL_REFERENCE" if shared_knowledge_authority() else "CURATED_CATALOG"
        if item.get("status") == "REFERENCE" or item.get("source_type") in ("editorial_reference","catalog_reference"):
            return "EDITORIAL_REFERENCE"
        if eligible_verified_row(item):
            return "VERIFIED_SOURCE"
        return "DISCOVERY"

    def predict_questions(self, query: str, intents: List[str] | None = None, places: List[Dict[str, Any]] | None = None) -> List[str]:
        intents = intents or self.detect_intents(query)
        places = self.resolve_places(query) if places is None else places
        place = " – ".join(p["name"] for p in places[:3]) if places else ""
        primary = self._primary_intent(query, intents)
        ordered = list(dict.fromkeys([primary, *intents]))
        out=[]
        for intent in ordered:
            for q in FOLLOWUPS.get(intent, []):
                if "này" in q and place:
                    q=q.replace("điểm đến này", place).replace("điểm này", place).replace("nơi này", place).replace("địa phương này", place)
                out.append(q)
        if not out and place and primary in {"DESTINATION", "TOURISM", "GENERAL_QA"}:
            out=[f"{place} có gì nổi bật?", f"Có câu chuyện nào hay để thuyết minh về {place}?", f"Thời tiết 7 ngày tới tại {place} thế nào?"]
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
            "RISK": ["alerts_live", "weather_live", "journey_engine", "official_regulation"], "PLAN_B": ["backup_engine", "weather_live", "journey_engine"],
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
            "ARCHITECTURE": ["knowledge_culture", "knowledge_history"],
            "RELATIONSHIPS": ["knowledge_people", "relationship_graph"],
            "MEDIA": ["verified_media_index"],
        }.get(primary, ["knowledge_search"])
        if primary in {"PRICE","OPENING_HOURS","CURRENT_STATUS"}:
            dimensions=set(self._query_contract(query,primary,places)["requested_dimensions"])
            if {"price","opening_hours"} <= dimensions <= {"price","opening_hours","current"}:
                needs=["official_price_or_service_live","official_hours_or_service_live"]
        return {
            "primary_job": primary,
            "places": [p.get("name") for p in places],
            "place_count": len(places),
            "data_needs": needs,
            "response_rule": "answer_only_requested_scope",
            "no_unrelated_expansion": True,
        }

    def _beta3_candidate_answer(self, q, primary, intents, places):
        """Opt-in conversation integration; no automatic activation or publication."""
        from knowledge_recognition import recognize
        from knowledge_cognition import plan_query, synthesize, OPERATIONAL
        recognition = recognize(q)
        entities = recognition["entities"]
        non_geo = [e for e in entities if not e.get("is_geographic")]
        pending_admin = [e for e in entities if e.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"]
        def response(result, public_places):
            return {"ok": True, "engine": self.VERSION, "query": q,
                    "intent": primary, "intents": intents, "places": public_places,
                    **result, "knowledge_enrichment": None, "self_healing": None,
                    "predicted_questions": [], "routing": self._answer_scope(primary, public_places, q),
                    "query_contract": self._query_contract(q, primary, public_places),
                    "coverage": {"categories": CATEGORIES, "recognized_place_count": len(public_places),
                                 "knowledge_mode": "verified-first", "retrieval": "typed-preview"}}
        def unknown(answer):
            return response({"answer": answer, "confidence": "LOW", "data_status": "UNKNOWN",
                             "sources": [], "knowledge_evidence": []}, [])
        if recognition["ambiguities"]:
            return unknown("Tên đối tượng có thể trùng nhau. Vui lòng bổ sung địa phương hoặc loại đối tượng.")
        if recognition["unresolved_specific"]:
            return unknown("HDVIA chưa xác định được đúng địa điểm. Vui lòng bổ sung tên đầy đủ hoặc địa phương.")
        if pending_admin:
            return unknown("Thông tin hành chính của đối tượng đang chờ đối chiếu chính thức.")
        if primary in OPERATIONAL:
            if non_geo and not any(e.get("is_geographic") for e in entities):
                return unknown("Yêu cầu này cần một địa điểm cụ thể. Vui lòng bổ sung địa điểm.")
            return None
        if primary in {"ADMIN", "GEOGRAPHY"} and not non_geo:
            return None  # retain current official registry specialist
        plan = plan_query(q, recognition, primary)
        if plan is not None:
            return response(synthesize(plan), [] if non_geo else places)
        if non_geo:
            return unknown("Chưa có đủ thông tin đã kiểm chứng về đối tượng này.")
        return None

    def _published_cognition_answer(self, q, primary, intents, places):
        """Use exact approved evidence without enabling the isolated preview.
        Operational specialists and unsupported legacy questions stay on their
        current route. No staging seed, network call or model cost is introduced.
        """
        from knowledge_recognition import recognize
        from knowledge_cognition import plan_query, synthesize, OPERATIONAL, _facets, _without_names
        if primary in OPERATIONAL or len(q) > 50000:
            return None
        recognition = self.recognition(q)
        if recognition.get("ambiguities") or recognition.get("unresolved_specific"):
            return None
        # A broad typed facet must not hide a narrower, source-bound reviewed
        # distinction. Keep the existing specialist focus route when its exact
        # receipt matches this single identified subject. Its gap stays open.
        from answer_focus import explicit_focus_gap, reviewed_focus_examples
        entities = recognition.get("entities", [])
        if (explicit_focus_gap(q, primary) and len(entities) == len(places) == 1
                and entities[0].get("entity_id") == places[0].get("entity_id")
                and reviewed_focus_examples(q, primary, places,
                                             exact_place_claims([places[0]["name"]]))):
            return None
        registry_intent = primary in {"ADMIN", "GEOGRAPHY"}
        if registry_intent:
            # Full official province labels must not suppress an explicit
            # specialist topic. Keep pure/mixed registry requests on their
            # existing route; only permit a single exact province lookup.
            entities = recognition.get("entities", [])
            if (len(entities) != 1 or entities[0].get("entity_type") != "PROVINCE"
                    or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"
                    or recognition.get("purpose", "LOOKUP") != "LOOKUP"):
                return None
            facets = _facets(_without_names(q, recognition))
            if not facets or any(f == "overview" or f.split("/")[0] in {"topic:01", "topic:14"}
                                 for f in facets):
                return None
        plan = plan_query(q, recognition, primary)
        if not plan:
            return None
        if registry_intent and (plan.get("action") != "LOOKUP" or not plan.get("jobs")
                or any(job["facet"] not in facets or job["entity"]["entity_id"] != entities[0]["entity_id"]
                       for job in plan["jobs"])):
            return None
        result = synthesize(plan)
        if (primary == "CULTURE" and plan.get("topics") == ["topic:18"]
                and plan.get("shared_qualified_gap_scope") and not result.get("knowledge_evidence")):
            result = _retain_regional_culture_context(result, plan)
        evidence = result.get("knowledge_evidence") or []
        # Do not replace a useful legacy response with an empty typed response.
        # Require exact published warehouse evidence, not a name match alone.
        published = any(isinstance(row, dict) and row.get("claim_ids") and row.get("source_urls")
                        and row.get("source") == "HDVIA Verified Knowledge Warehouse" for row in evidence)
        # Explicit broad introductions can combine existing curated catalog
        # facets without promoting their REFERENCE status to VERIFIED.
        reference_overview = (plan.get("rich_overview") and bool(evidence)
                              and all(row.get("source") == "HDVIA Destination Catalog"
                                      and row.get("status") == "REFERENCE"
                                      for row in evidence))
        # Do not lose a known subject/topic when the shared authority has
        # no usable claim. Retain the typed gap (including conflict/hold)
        # for exact research feedback, not generic legacy knowledge.
        exact_shared_gap=(shared_knowledge_authority()
                          and plan.get("shared_exact_gap_scope") is True
                          and result.get("cognition",{}).get("complete") is False
                          and len(result.get("cognition",{}).get("coverage") or [])==1)
        qualified_shared_gap=(shared_knowledge_authority()
                              and plan.get("shared_qualified_gap_scope") is True
                              and result.get("cognition",{}).get("complete") is False
                              and bool(result.get("cognition",{}).get("coverage")))
        exact_guide_draft=(primary=="GUIDE_SCRIPT" and plan.get("action")=="GUIDE_SCRIPT"
                           and bool(plan.get("jobs"))
                           and isinstance(result.get("cognition",{}).get("guide_quality"),dict))
        exact_explanation_hold=(shared_knowledge_authority() and plan.get("action")=="EXPLAIN"
                                and result.get("data_status") in {"UNKNOWN","CONFLICT"})
        if not published and not exact_shared_gap and not qualified_shared_gap and not exact_guide_draft and not exact_explanation_hold and (registry_intent or not reference_overview):
            return None
        non_geo = any(not row.get("is_geographic") for row in recognition.get("entities", []))
        public_places = [] if non_geo else places
        return {"ok": True, "engine": self.VERSION, "query": q, "intent": primary,
                "intents": intents, "places": public_places,
                "subjects": [{key: row[key] for key in ("entity_id", "entity_type", "name")}
                             for row in recognition.get("entities", [])],
                **result,
                "knowledge_enrichment": None, "self_healing": None,
                "predicted_questions": [], "routing": self._answer_scope(primary, public_places, q),
                "query_contract": self._query_contract(q, primary, public_places)}

    def _local_festival_examples(self, q, primary, places, *, recognition=None, requested=None):
        """Recognize only undated local examples, never an edition or its programme."""
        if primary != "FESTIVAL" or len(places) != 1:
            return False
        if recognition is None:
            recognition = self.recognition(q)
        entities = recognition["entities"]
        if (len(entities) != 1 or not entities[0]["is_geographic"]
                or recognition["purpose"] == "COMPARE" or recognition.get("ambiguities")
                or recognition.get("unresolved_specific")):
            return False
        if requested is None:
            requested = self._query_contract(q, primary, places)["requested_dimensions"]
        if set(requested) - {"festival", "culture", "script"}:
            return False
        from tourism_temporal_policy import local_festival_profile_focus
        name = places[0]["name"]
        aliases = {_norm(name), _norm((places[0].get("catalog") or {}).get("name") or ""),
                   _norm(entities[0]["name"])}
        subject_pattern = "|".join(re.escape(a) for a in sorted(aliases) if a)
        if not subject_pattern:
            return False
        normalized = _norm(local_festival_profile_focus(q, aliases))
        normalized = re.sub(r"^(?:cho tôi hỏi|cho mình hỏi|xin hỏi) ", "", normalized)
        # A folded question must still name exactly the resolved place.
        # No free-form suffix can hide a schedule, price or second subject.
        if normalized.isascii() and "script" not in requested:
            from knowledge_recognition import normalize
            bare = re.escape(normalize(entities[0]["name"], fold=True))
            polite = re.sub(r"^(?:cho toi hoi|cho minh hoi|xin hoi) ", "", normalized)
            named = r"le hoi(?: dia phuong| truyen thong)?"
            return bool(re.fullmatch(
                rf"(?:(?:o |tai )?{bare} co (?:nhung |cac )?{named} "
                rf"(?:nao|gi)(?: tieu bieu| noi bat)?|{named} (?:o|tai) {bare})", polite))
        place = rf"(?:{subject_pattern})"
        # “Giới thiệu” can mark a script, so admit only a local introduction.
        if "script" in requested:
            return bool(re.fullmatch(
                rf"(?:(?:hãy|xin) )?giới thiệu (?:về )?lễ hội truyền thống (?:ở|tại) {place}", normalized))
        festival = r"(?:lễ hội(?: hoặc sự kiện văn hóa)?|sự kiện văn hóa)"
        local = rf"{festival}(?: địa phương| truyền thống)?"
        attribute = r"(?:tiêu biểu|nổi bật)"
        return any(re.fullmatch(pattern, normalized) for pattern in (
            rf"(?:ở |tại )?{place} có (?:những |các )?{local} (?:nào(?: {attribute})?|{attribute} nào)",
            rf"(?:ở |tại )?{place} có {local} gì(?: {attribute})?",
            rf"{local} (?:ở|tại) {place}",
            rf"(?:những |các )?(?:{local}|sự kiện hoặc lễ hội)"
            rf"(?: quan trọng| tiêu biểu| nổi bật)? nào (?:từng hoặc đang )?"
            rf"(?:gắn với|nổi bật (?:ở|tại)|tiêu biểu (?:ở|tại)) {place}",
            rf"(?:ở |tại ){place},? (?:những |các )?{local} {attribute} gắn với địa phương là gì",
            rf"(?:những |các )?{local} {attribute} (?:ở|tại) {place} là gì",
        ))

    def _identity_scoped_answer(self, q, primary, intents, places):
        """Handle requests for which a legacy place summary cannot supply the answer."""
        from knowledge_cognition import OPERATIONAL, plan_query, synthesize, _facets, _without_names

        recognition = self.recognition(q)
        entities = recognition["entities"]
        non_geo = [entity for entity in entities if not entity["is_geographic"]]
        compared = recognition["purpose"] == "COMPARE"
        extra_dimensions = {"price": "giá vé", "opening_hours": "giờ mở cửa"}
        requested = self._query_contract(q, primary, places)["requested_dimensions"]
        operational_parts = [dim for dim in extra_dimensions if dim in requested]
        mixed = bool(operational_parts and set(requested) - set(operational_parts) - {"current"})

        def response(answer=None, *, result=None, subjects=()):
            if result is None:
                result = {"answer": answer, "confidence": "LOW", "data_status": "UNKNOWN",
                          "sources": [], "knowledge_evidence": []}
            public_places = places if subjects else []
            return {"ok": True, "engine": self.VERSION, "query": q,
                    "intent": primary, "intents": intents, "places": public_places,
                    "subjects": [{key: entity[key] for key in ("entity_id", "entity_type", "name")}
                                 for entity in subjects], **result,
                    "knowledge_enrichment": None, "self_healing": None, "predicted_questions": [],
                    "routing": self._answer_scope(primary, public_places, q),
                    "query_contract": self._query_contract(q, primary, public_places)}

        if recognition["ambiguities"]:
            names = list(dict.fromkeys(candidate["name"] for item in recognition["ambiguities"]
                                       for candidate in item["candidates"]))[:6]
            answer = response("Tên địa điểm có nhiều cách hiểu. Bạn muốn hỏi về " + " hay ".join(names) + "?")
            answer["scope_resolution"] = {"state": "UNRESOLVED_IDENTITY"}
            return answer
        if (not compared and not operational_parts and not entities
                and len(recognition.get("unresolved_geographic_mentions") or []) == 1
                and primary in {"GENERAL_QA", "GEOGRAPHY", "ADMIN"}
                and q.strip().casefold().startswith("quần đảo ")
                and _published_cognition_enabled() and shared_knowledge_authority()):
            from answer_recovery import _enabled
            from knowledge_layer import load_typed_claims
            if _enabled():
                exact = _reviewed_group_question(q, load_typed_claims())
                if exact:
                    return response(result=exact)
        if recognition.get("unresolved_geographic_mentions"):
            answer = response("Chưa xác minh được định danh của quần đảo bạn nêu. "
                              "Bạn có thể cho biết tên đầy đủ và địa phương?", subjects=entities)
            answer["scope_resolution"] = {"state": "UNRESOLVED_IDENTITY",
                                          "unresolved_subjects": recognition["unresolved_geographic_mentions"]}
            return answer
        # Explicit site/event detail is narrower than a geographic overview
        # or generic heritage claim. Preserve the exact gap even when the
        # warehouse is missing or the verified reader is unavailable.
        from site_event_detail import site_detail_plan
        if detail_plan := site_detail_plan(q, recognition):
            from knowledge_cognition import VERSION, _synthesize_facets
            from knowledge_ledger import LedgerUnavailable

            detail_plan["version"] = VERSION
            primary = detail_plan["site_detail_intent"]
            intents = [primary, *(intent for intent in intents if intent != primary)]
            if _published_cognition_enabled() and shared_knowledge_authority():
                try:
                    result = synthesize(detail_plan)
                except (LedgerUnavailable, ValueError, OSError):
                    result = _synthesize_facets(detail_plan, {}, allow_catalog=False)
            else:
                result = _synthesize_facets(detail_plan, {}, allow_catalog=False)
            return response(result=result, subjects=entities)
        if not compared and primary in {"SERVICE", "ACCESSIBILITY"}:
            from answer_focus import visitor_detail
            detail = visitor_detail(q, recognition)
            if detail == "PAYMENT" and primary == "SERVICE":
                return response("Bạn muốn thanh toán tại nơi bán vé hoặc đơn vị nào? "
                                "Cần kiểm tra phương thức thanh toán được nơi bán chấp nhận.",
                                subjects=entities)
            if detail == "SEATING" and primary == "ACCESSIBILITY":
                target = entities[0]["name"] if len(entities) == 1 else "điểm bạn hỏi"
                if (len(entities) == 1 and entities[0]["entity_type"] == "LANDMARK"
                        and not recognition["unresolved_specific"]
                        and _published_cognition_enabled() and shared_knowledge_authority()):
                    from answer_recovery import reviewed_visitor_seating
                    from knowledge_layer import load_typed_claims

                    if seating := reviewed_visitor_seating(q, recognition, entities[0], load_typed_claims()):
                        return response(result=seating, subjects=entities)
                return response(f"Chưa có nguồn phù hợp xác nhận chỗ ngồi hoặc ghế ngồi cho khách tại {target}.",
                                subjects=entities)
        from festival_outcomes import (commemoration_request, detail_locality, edition_detail,
                                       festival_dialogue_scope, festival_outcome, festival_outcome_request,
                                       reviewed_commemoration, ritual_profile_fields, ritual_profile_request)
        from festival_outcomes import an_vinh_context, an_vinh_reading_request, reviewed_an_vinh_reading
        if primary == "FESTIVAL" and an_vinh_reading_request(q) and an_vinh_context(recognition):
            from answer_recovery import _enabled
            from knowledge_layer import load_typed_claims
            from qa.frozen_answer_scope import stopped_review_enabled

            if (_published_cognition_enabled() and shared_knowledge_authority()
                    and (_enabled() or stopped_review_enabled())):
                selected = reviewed_an_vinh_reading(recognition, load_typed_claims(),
                                                    today=datetime.now(LOCAL).date())
                if selected:
                    return response(result=selected, subjects=entities)
            answer = response("Về nghi thức đọc văn tế tại đình làng An Vĩnh, Lý Sơn, HDVIA chưa có "
                              "nguồn đã kiểm chứng để giới thiệu người đọc và ý nghĩa của nghi thức này.",
                              subjects=entities)
            answer["answer_scope_gaps"] = ["người đọc văn tế", "ý nghĩa của nghi thức đọc văn tế"]
            return answer
        if primary == "FESTIVAL" and (commemoration_request(q) or ritual_profile_request(q)):
            profile_fields = ritual_profile_fields(q)
            from answer_recovery import _enabled
            from knowledge_layer import load_typed_claims
            from qa.frozen_answer_scope import stopped_review_enabled

            if (len(entities) == 1 and not recognition.get("unresolved_specific")
                    and _published_cognition_enabled() and shared_knowledge_authority()
                    and (_enabled() or stopped_review_enabled())):
                if result := reviewed_commemoration(entities[0], load_typed_claims()):
                    # A reviewed example of a rite does not establish a complete
                    # list of ceremonies. Preserve that distinction.
                    if "nghi thức" in profile_fields:
                        result = {**result, "data_status": "PARTIAL",
                                  "answer_scope_gaps": ["danh mục đầy đủ các nghi thức"],
                                  "answer": result["answer"] + " HDVIA chưa xác nhận được danh mục đầy đủ các nghi thức."}
                    return response(result=result, subjects=entities)
            if profile_fields:
                missing = " và ".join(profile_fields)
                if not entities:
                    message = ("Bạn muốn tìm hiểu " + missing + " của Lễ Khao lề thế lính Hoàng Sa "
                               "ở địa phương nào? HDVIA cần xác định đúng phạm vi để đối chiếu nguồn.")
                else:
                    message = ("HDVIA chưa có nguồn đã kiểm chứng đủ để giải thích " + missing +
                               " của Lễ Khao lề thế lính Hoàng Sa tại địa phương được hỏi.")
                answer = response(message, subjects=entities)
                answer["answer_scope_gaps"] = list(profile_fields)
                return answer
            ritual = "nghi " in normalize_recognition(q, fold=True)
            gap = ("Về Lễ Khao lề thế lính Hoàng Sa ở Lý Sơn, HDVIA chưa có nguồn đã kiểm chứng "
                   "để xác nhận lễ tưởng nhớ ai" + (" và mô tả nghi thức." if ritual else "."))
            answer = response(gap, subjects=entities)
            answer["answer_scope_gaps"] = ["đối tượng tưởng niệm"] + (["nghi thức"] if ritual else [])
            return answer
        today = datetime.now(LOCAL).date()
        detail = edition_detail(q, today=today) if primary == "CURRENT_EVENTS" else None
        if (primary == "CURRENT_EVENTS" and not compared and not operational_parts
                and (detail or festival_outcome_request(q))):
            from answer_recovery import _enabled
            from knowledge_layer import load_typed_claims
            from qa.frozen_answer_scope import stopped_review_enabled

            locality = places[0] if len(places) == 1 else None
            rows = ()
            if detail:
                locality = detail_locality(detail, places) if not recognition.get("unresolved_specific") else None
            can_resolve = locality is not None if detail else len(places) <= 1
            if (can_resolve and _published_cognition_enabled() and shared_knowledge_authority()
                    and (_enabled() or stopped_review_enabled())):
                rows = load_typed_claims()
            result, gap = festival_outcome(q, locality=locality, rows=rows, today=today)
            answer = response(gap, result=result, subjects=entities)
            festival_scope = festival_dialogue_scope(q, place=locality["name"] if locality else "")
            if festival_scope:
                answer["festival_scope"] = festival_scope
            return answer
        if (not operational_parts and not compared and len(q) <= 180
                and "làng nào" in q.casefold() and _published_cognition_enabled()
                and shared_knowledge_authority() and os.getenv("HDVIA_AUTOMATION_STOP") == "0"):
            from answer_recovery import craft_village_scope, reviewed_craft_village
            from knowledge_layer import load_typed_claims
            scope = craft_village_scope(q, recognition)
            if scope:
                recovered = reviewed_craft_village(scope, load_typed_claims)
                if not recovered:
                    return response("Chưa đủ dữ kiện đã đối chiếu để xác định làng nghề này.")
                answer = response(result=recovered, subjects=entities)
                answer["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_CRAFT_VILLAGE"}
                return answer
        if (not operational_parts and not compared and _published_cognition_enabled()
                and shared_knowledge_authority() and os.getenv("HDVIA_AUTOMATION_STOP") == "0"
                and len(q) <= 180 and ("đại hội" in q.casefold() or "đền " in q.casefold())):
            from answer_recovery import reviewed_local_fact
            from knowledge_layer import load_typed_claims
            recovered = reviewed_local_fact(q, recognition, load_typed_claims)
            if recovered:
                # A province-scoped fact does not establish a POI or a map pin.
                answer = response(result=recovered)
                answer["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_LOCAL_FACT"}
                return answer
        from answer_recovery import performance_gap_answer, performance_target, performance_venue_question
        from qa.frozen_answer_scope import stopped_review_enabled, stopped_reference_answer
        locality = entities[0]["name"] if len(entities) == 1 and not non_geo else None
        if (locality and not operational_parts and not compared and len(q) <= 180
                and re.search(r"\btạo (?:hình|dáng)\b", _norm(unicodedata.normalize("NFC", q)))):
            from answer_recovery import _enabled
            from craft_evidence import craft_process_scope, select_craft_process
            from knowledge_layer import load_typed_claims

            if craft_process_scope(q, recognition):
                primary = "CULTURE"
                intents = [primary, *(intent for intent in intents if intent != primary)]
                stopped = stopped_review_enabled()
                selected = None
                if (_published_cognition_enabled() and shared_knowledge_authority()
                        and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1" and (stopped or _enabled())):
                    selected = select_craft_process(q, recognition, load_typed_claims)
                    if stopped:
                        selected = stopped_reference_answer(selected)
                    elif not _enabled():
                        selected = None
                if not selected:
                    return response("Chưa đủ nguồn để xác nhận cách tạo hình gốm của làng nghề này.",
                                    subjects=entities)
                # A local craft does not establish a new map location.
                answer = response(result=selected, subjects=entities)
                if not stopped:
                    answer["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_CRAFT_PROCESS"}
                return answer
        if not operational_parts and not compared and performance_venue_question(q):
            primary = "CULTURE"
            return response(result={
                "answer": "Chưa có đủ tư liệu đã đối chiếu để xác nhận loại hình bạn hỏi có không gian diễn xướng tại địa điểm nêu trên.",
                "confidence": "LOW", "data_status": "UNKNOWN", "sources": [], "knowledge_evidence": [],
                "answer_scope_gaps": ["quan hệ giữa loại hình và không gian diễn xướng"],
            }, subjects=entities)
        performance = performance_target(q, locality) if not operational_parts and not compared else None
        if performance:
            primary = "CULTURE"
            intents = [primary, *(intent for intent in intents if intent != primary)]
            art, place, facets = performance
            reviewed = None
            stopped = stopped_review_enabled()
            if place and _published_cognition_enabled() and shared_knowledge_authority():
                from answer_recovery import reviewed_performance_context, select_performance_context
                from knowledge_layer import load_typed_claims

                reviewed = (select_performance_context(q, recognition, load_typed_claims) if stopped
                            else reviewed_performance_context(q, recognition, load_typed_claims, include_partial=True))
            answer = response(result=reviewed or performance_gap_answer(facets, locality=place),
                              subjects=entities if place else ())
            answer["performance_scope"] = {"art": art, "locality": place or None, "requested_facets": list(facets)}
            if reviewed and not stopped:
                answer["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_PERFORMANCE_CONTEXT"}
            return answer
        from answer_recovery import inscription_target, unverified_heritage_premise
        premise = unverified_heritage_premise(q) if not operational_parts and not compared else None
        if premise:
            return response(premise, subjects=entities if len(entities) == 1 else ())
        inscription = inscription_target(q) if not operational_parts and not compared else None
        if inscription:
            from answer_recovery import _enabled, select_heritage_inscription
            from knowledge_layer import load_typed_claims

            stopped = stopped_review_enabled()
            # Published read permission does not depend on the automation stop.
            # The normal path still applies the selected reader's own authority.
            result = (select_heritage_inscription(q, recognition, load_typed_claims)
                      if os.environ.get("HDVIA_PUBLISHED_COGNITION", "1") == "1" else None)
            if stopped:
                result = stopped_reference_answer(result)
            if result:
                answer = response(result=result, subjects=entities)
                if _enabled() and _published_cognition_enabled() and shared_knowledge_authority():
                    answer["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_HERITAGE_PROPERTY"}
                return answer
            return response(result={
                "answer": "Chưa có đủ căn cứ xác nhận năm UNESCO ghi danh cho di sản và địa phương bạn nêu. "
                          "Bạn có thể kiểm tra lại tên đầy đủ của di sản và tỉnh, thành phố?",
                "confidence": "LOW", "data_status": "UNKNOWN", "sources": [], "knowledge_evidence": [],
                "answer_scope_gaps": ["năm UNESCO ghi danh"],
            }, subjects=entities if len(entities) == 1 else ())
        if not operational_parts and not compared and primary not in OPERATIONAL:
            from heritage_scope import heritage_plan
            from knowledge_cognition import _synthesize_facets

            history = heritage_plan(q, _without_names(q, recognition), recognition)
            if history:
                result = (synthesize(history) if _published_cognition_enabled()
                          else _synthesize_facets(history, {}, allow_catalog=False))
                return response(result=result, subjects=entities)
        if not operational_parts and not compared and q.casefold().startswith("khi "):
            from answer_recovery import reviewed_site_observation, site_observation_scope

            if site_scope := site_observation_scope(q, recognition):
                primary = "TOURISM"
                intents = [primary, *(intent for intent in intents if intent != primary)]
                if _published_cognition_enabled() and shared_knowledge_authority():
                    from knowledge_layer import load_typed_claims

                    observation = reviewed_site_observation(q, site_scope, load_typed_claims)
                    if observation:
                        return response(result=observation, subjects=entities)
                return response("Chưa đủ nguồn để xác nhận chi tiết tại điểm tham quan này.", subjects=entities)
        if not operational_parts and not compared and primary in {
                "GENERAL_QA", "DESTINATION", "CULTURE", "RELIGION", "PEOPLE", "ADMIN", "FESTIVAL"}:
            from answer_recovery import local_practice_target, reviewed_local_practice

            if target := local_practice_target(q, recognition):
                primary = target[0]
                intents = [primary, *(intent for intent in intents if intent != primary)]
                if _published_cognition_enabled() and shared_knowledge_authority():
                    from knowledge_layer import load_typed_claims

                    result = reviewed_local_practice(q, entities, target, load_typed_claims)
                    if result:
                        return response(result=result, subjects=entities)
                return response("Chưa đủ nguồn đối chiếu về sinh hoạt của cộng đồng tại địa điểm này.",
                                subjects=entities)
        from answer_recovery import coastal_community_target, unconfirmed_landmark_locality
        if (not operational_parts and not compared
                and primary in {"GENERAL_QA", "DESTINATION", "TOURISM", "ARCHITECTURE", "CULTURE"}
                and unconfirmed_landmark_locality(q, recognition)):
            from answer_recovery import _enabled
            if (primary == "ARCHITECTURE" and _enabled() and _published_cognition_enabled()
                    and shared_knowledge_authority()):
                from knowledge_layer import load_typed_claims
                from learning_recheck import select_landmark_architecture

                intro = select_landmark_architecture(q, recognition, load_typed_claims)
                if intro and _enabled():
                    # A province-scoped description supplies no map pin or itinerary stop.
                    places = []
                    return response(result=intro, subjects=entities[:1])
            # For an explicit yes/no question keep the identified site, never
            # the proposed locality as if the relationship were established.
            question = normalize_recognition(q, fold=True)
            verify = re.search(r"\b(?:co|phai)\b.*\bkhong(?: vay| nhi| a)?$", question)
            site = [e for e in entities if e["entity_type"] == "LANDMARK"] if verify else []
            places = site
            target = site[0]["name"] if site else "địa điểm bạn nêu"
            answer = response(f"Chưa xác nhận được địa phương của {target}. "
                              "Bạn có thể kiểm tra tên địa điểm và tỉnh, thành phố?", subjects=site)
            answer["scope_resolution"] = {"state": "UNRESOLVED_IDENTITY"}
            return answer
        coastal = coastal_community_target(q, recognition) if primary == "PEOPLE" and not operational_parts else None
        if coastal:
            places = [place for place in places if place.get("entity_id") == coastal["entity_id"]]
            entities = [coastal]
            if _published_cognition_enabled() and shared_knowledge_authority():
                from answer_recovery import reviewed_coastal_community, select_coastal_community
                from knowledge_layer import load_typed_claims

                if stopped_review_enabled():
                    result = select_coastal_community(q, coastal, load_typed_claims, confirm=stopped_reference_answer)
                else:
                    result = reviewed_coastal_community(q, coastal, load_typed_claims)
                if result:
                    return response(result=result, subjects=entities)
            return response(result={
                "answer": f"Chưa có đủ nguồn đã đối chiếu để giới thiệu cộng đồng ven biển cụ thể ở {coastal['name']}.",
                "confidence": "LOW", "data_status": "UNKNOWN", "sources": [], "knowledge_evidence": [],
                "answer_scope_gaps": ["cộng đồng ven biển"],
            }, subjects=entities)
        if (len(entities) == 1 and not non_geo and not compared and not operational_parts
                and not recognition.get("unresolved_specific")
                and entities[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"):
            from answer_recovery import local_people_topics, reviewed_local_example
            from tourism_temporal_policy import festival_request
            ritual = (primary == "FESTIVAL" and _has_term(_norm(q), "nghi lễ")
                      and festival_request(q) == "TRADITION_OR_BACKGROUND")
            topics = local_people_topics(q) if primary in {"HISTORY", "PEOPLE", "GENERAL_QA", "CULTURE"} else ()
            if ritual:
                topics = ("topic:19",)
            if ((topics and local_topic_waived(q, food=False))
                    or (primary == "FOOD" and local_topic_waived(q, food=True)
                        and _facets(_without_names(q, recognition)) == ["topic:26"])):
                return response(f"Bạn muốn tìm hiểu chủ đề nào khác ở {entities[0]['name']}?", subjects=entities)
            if topics:
                if _published_cognition_enabled() and shared_knowledge_authority():
                    from knowledge_layer import load_typed_claims
                    result = reviewed_local_example(entities[0], topics, load_typed_claims, ritual=ritual, question=q)
                    if result:
                        return response(result=result, subjects=entities)
                focus = {
                    ("topic:19",): "nghi lễ của lễ hội",
                    ("topic:15",): "nhân vật",
                    ("topic:17",): "cộng đồng cụ thể",
                }.get(topics, "nhân vật hoặc cộng đồng cụ thể")
                missing = response(f"Chưa có đủ nguồn đã đối chiếu về {focus} ở {entities[0]['name']}.",
                                   subjects=entities)
                missing["answer_scope_gaps"] = [focus]
                return missing
        if (primary in {"GENERAL_QA", "DESTINATION", "CULTURE", "ARCHITECTURE"}
                and not operational_parts and not compared and len(q) <= 180
                and re.search(r"\b(?:ở|tại)\b", q, re.I)
                and _published_cognition_enabled() and shared_knowledge_authority()
                and os.getenv("HDVIA_AUTOMATION_STOP") == "0"):
            from answer_recovery import reviewed_subject
            from knowledge_layer import load_typed_claims
            recovered = reviewed_subject(q, recognition, load_typed_claims)
            if recovered:
                answer = response(result=recovered, subjects=entities)
                answer["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_SUBJECT_LOCALITY"}
                return answer
        # Historical interval requests cannot use a current administrative identity
        # or an undated narrative as proof of an event in the requested period.
        from knowledge_cognition import _time_constraint
        historical_interval = (primary in {"HISTORY", "GENERAL_QA"}
                               and _time_constraint(q)[1]
                               and re.search(r"\b(?:trước|sau)\s+(?:năm\s+)?[1-9]\d{2,3}\b", _norm(q))
                               and (primary == "HISTORY" or _has_term(_norm(q), "phú xuân")))
        if historical_interval and not compared and not mixed and not operational_parts:
            primary = "HISTORY"
            name = entities[0]["name"] + " " if len(entities) == 1 else ""
            result = response(result={
                "answer": f"Chưa đủ căn cứ đã kiểm chứng về {name}trong giai đoạn bạn hỏi. "
                          "Bạn có thể nêu địa phương hoặc sự kiện cụ thể cần đối chiếu trong giai đoạn này?",
                "confidence": "LOW", "data_status": "UNKNOWN", "sources": [], "knowledge_evidence": [],
                "answer_scope_gaps": ["giai đoạn lịch sử"],
            }, subjects=entities if len(entities) == 1 else ())
            if not entities:
                result["scope_resolution"] = {"state": "UNRESOLVED_IDENTITY"}
            return result
        if recognition["unresolved_specific"]:
            # The catalogue may not yet contain a POI with a separately
            # reviewed exact introduction. Answer only that source-bound
            # fact, never invent the site's identity, coordinates or services.
            if (primary in {"GENERAL_QA", "DESTINATION", "CULTURE", "ARCHITECTURE"}
                    and not operational_parts and not compared
                    and _published_cognition_enabled() and shared_knowledge_authority()
                    and os.getenv("HDVIA_AUTOMATION_STOP") == "0"):
                from answer_recovery import reviewed_unindexed_intro
                from knowledge_layer import load_typed_claims
                recovered = reviewed_unindexed_intro(q, recognition, load_typed_claims())
                if recovered:
                    answer = response(result=recovered, subjects=entities)
                    answer["answer_recovery"] = {"state": "RECOVERED", "method": "EXACT_REVIEWED_UNINDEXED_SITE"}
                    return answer
            answer = response("Chưa xác định được địa điểm bạn hỏi. Bạn có thể cho biết tên đầy đủ và địa phương?")
            answer["scope_resolution"] = {"state": "UNRESOLVED_IDENTITY"}
            return answer
        if any(entity["recognition_status"] == "PENDING_OFFICIAL_RECONCILIATION" for entity in entities):
            return response("Thông tin hành chính của địa điểm đang chờ đối chiếu chính thức. Bạn có thể bổ sung địa phương hoặc mốc thời gian?")

        if shared_knowledge_authority() and primary not in {"SAFETY", "EMERGENCY", "ROUTE", "MEDIA", "ITINERARY"}:
            from knowledge_cognition import qualified_geographic_plan, _synthesize_facets

            if plan := qualified_geographic_plan(q, recognition):
                primary = plan["output_intent"]
                result = (synthesize(plan) if _published_cognition_enabled()
                          else _synthesize_facets(plan, {}, allow_catalog=False))
                return response(result=result, subjects=entities)

        # A title following a single service request is not a request for its history.
        service = re.fullmatch(r"(giá vé|giờ mở cửa) (.{1,136}) hôm nay[?]?", q.strip(), re.I)
        if (service and primary in {"ARCHITECTURE", "CULTURE", "DESTINATION", "GENERAL_QA"}
                and entities and not compared and _published_cognition_enabled()
                and os.getenv("HDVIA_AUTOMATION_STOP") == "0"):
            from learning_recheck import introduction
            from knowledge_layer import load_typed_claims
            if introduction(service[2], recognition, load_typed_claims()):
                field = service[1].casefold()
                primary = "PRICE" if field == "giá vé" else "OPENING_HOURS"
                return response(f"Chưa có {field} được xác minh cho hôm nay. Bạn nên kiểm tra với đơn vị quản lý điểm tham quan trước khi chốt tour.", subjects=entities)

        if (primary in {"GENERAL_QA", "DESTINATION", "CULTURE", "ARCHITECTURE"}
                and entities and not operational_parts and _published_cognition_enabled()
                and len(q) <= 180 and (os.getenv("HDVIA_AUTOMATION_STOP") == "0"
                    or (stopped_review_enabled() and shared_knowledge_authority()
                        and not compared and not recognition.get("unresolved_geographic_mentions")
                        and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1"))):
            from learning_recheck import introduction
            from knowledge_layer import load_typed_claims
            lookup = re.fullmatch(r"(?:(?:cho mình biết về |nói cho tôi về |kể cho tôi về |tôi muốn tìm hiểu về )(.+?)|bạn giới thiệu về (.+?) được không)[?.!]?", q.strip(), re.I)
            subject = (lookup[1] or lookup[2]) if lookup else q
            rows = tuple(load_typed_claims())
            reviewed = introduction(subject, recognition, rows)
            if stopped_review_enabled():
                # Only the exact reviewed introduction from this immutable QA snapshot.
                reviewed = stopped_reference_answer(reviewed)
            elif not reviewed:
                from answer_recovery import recover
                recovered = recover(q, recognition, rows)
                if recovered:
                    answer = response(result=recovered, subjects=entities)
                    answer["answer_recovery"] = {"state": "RECOVERED", "method": "EXACT_REVIEWED_TITLE"}
                    return answer
            if reviewed:
                return response(result=reviewed, subjects=entities)

        if (primary == "DESTINATION" and len(entities) == 1 and not operational_parts and not compared
                and entities[0].get("entity_type") == "LANDMARK" and stopped_review_enabled()
                and len(q) <= 180 and re.search(r"có (?:nét )?gì nổi bật[?]?$", _norm(q))
                and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1"
                and _published_cognition_enabled() and shared_knowledge_authority()):
            from answer_recovery import select_landmark_title
            from knowledge_layer import load_typed_claims

            rows = load_typed_claims()
            if not any(r.get("entity_id") == entities[0]["entity_id"] and r.get("topic_id") == "overview"
                       for r in rows):
                exact = stopped_reference_answer(select_landmark_title(q, recognition, rows))
                if exact:
                    return response(result=exact, subjects=entities)

        if primary == "ROUTE" and _vehicle_access(_norm(q)):
            capacity = re.search(r"\b(\d{1,2}) chỗ\b", _norm(q))
            vehicle = f"xe {capacity[1]} chỗ" if capacity else "loại xe này"
            targets = [e for e in entities if e.get("is_geographic")]
            where = " tại " + targets[0]["name"] if len(targets) == 1 else ""
            return response(
                f"Chưa có dữ liệu xác nhận quy định ra vào hoặc dừng đỗ cho {vehicle}{where}. "
                "Trước khi chốt điểm đón trả, hãy xác nhận với ban quản lý điểm đến và tài xế "
                "về giới hạn loại xe, khung giờ và biển báo trên đường vào. "
                "Nếu xe không được vào, hãy thống nhất điểm dừng hợp lệ bên ngoài và phương án trung chuyển.",
                subjects=targets)

        # The joint operational request is deliberately held until each
        # field has current exact-place evidence. Never synthesize a service
        # price or opening time from historical knowledge.
        if (primary in {"PRICE","OPENING_HOURS","CURRENT_STATUS"}
                and len(entities)==1 and not non_geo
                and entities[0].get("is_geographic")
                and {"price","opening_hours"} <= set(requested) <= {"price","opening_hours","current"}):
            subject=entities[0]
            name=subject["name"]
            fields=[{"entity_id":subject["entity_id"],"field":field,"status":"MISSING_CURRENT_EVIDENCE"}
                    for field in ("price","opening_hours")]
            return response(result={
                "answer":f"Thông tin hiện hành tại {name}:\n"
                         "• Giá vé: chưa có bảng giá đã xác minh còn hiệu lực.\n"
                         "• Giờ mở cửa: chưa có giờ tham quan đã xác minh còn hiệu lực.\n"
                         "Bạn nên xác nhận bảng giá, loại vé và giờ nhận khách cuối cùng với đơn vị quản lý trước khi chốt tour.",
                "data_status":"UNKNOWN","confidence":"LOW","sources":[],"knowledge_evidence":[],
                "scope_incomplete":True,
                "operational_scope":{"state":"HOLD_CURRENT_EVIDENCE","fields":fields,
                                     "source_read_authorized":False,"publication_authorized":False}},
                subjects=entities)

        if (primary == "GEOGRAPHY" and len(entities) == len(places) == 1
                and not non_geo and not compared and not operational_parts
                and set(requested) <= {"geography"}):
            from answer_focus import operational_focus

            if operational_focus(q, primary, places=places) == ["NEARBY_POI"]:
                if _published_cognition_enabled() and shared_knowledge_authority():
                    from answer_recovery import select_nearby_relation
                    from knowledge_layer import load_typed_claims
                    stopped = stopped_review_enabled()
                    if stopped or os.environ.get("HDVIA_AUTOMATION_STOP") == "0":
                        nearby = select_nearby_relation(q, entities[0], load_typed_claims)
                        if stopped:
                            nearby = stopped_reference_answer(nearby)
                        if nearby:
                            nearby["data_status"] = "REFERENCE"
                            return response(result=nearby, subjects=entities)
                # Catalog highlights and administrative records do not establish
                # proximity. A missing or disabled exact relation must not
                # fall through to the generic geography path as VERIFIED.
                return response(result={
                    "answer": f"Hồ sơ hiện chưa có danh sách POI lân cận đã xác minh cho {entities[0]['name']}. "
                              "Cần xác minh từng địa danh và quan hệ vị trí trước khi đề xuất tham quan.",
                    "data_status": "UNKNOWN", "confidence": "LOW", "sources": [],
                    "knowledge_evidence": [], "scope_incomplete": True,
                    "answer_scope_gaps": ["địa danh lân cận đã xác minh"],
                }, subjects=entities)

        # A location lookup is not a request for nearby POIs. Use only the
        # exact current province record; this is dated reference, not live data.
        if (primary in {"GENERAL_QA", "GEOGRAPHY", "ADMIN"} and not compared and not operational_parts
                and len(places) == len(entities) == 1 and entities[0].get("entity_type") == "ARCHIPELAGO"):
            from answer_recovery import _enabled, archipelago_location_question, select_archipelago_location
            if archipelago_location_question(q, entities[0]):
                primary = "GEOGRAPHY"
                intents = [primary, *(intent for intent in intents if intent != primary)]
                if (_published_cognition_enabled() and shared_knowledge_authority()
                        and (_enabled() or stopped_review_enabled())):
                    from knowledge_layer import load_typed_claims
                    result = select_archipelago_location(q, entities[0], load_typed_claims)
                    if result:
                        return response(result=result, subjects=entities)
                return response(f"Chưa xác định được đơn vị hành chính cấp tỉnh của {entities[0]['name']} "
                                "từ hồ sơ hiện có.", subjects=entities)
        if primary in {"GEOGRAPHY", "ADMIN"}:
            if (len(places) == len(entities) == 1 and not compared and not operational_parts
                    and places[0].get("entity_id") == entities[0].get("entity_id")
                    and _published_cognition_enabled() and shared_knowledge_authority()):
                from reviewed_location import location_answer
                if profile := location_answer(_without_names(q, recognition), recognition):
                    return response(result=profile, subjects=entities)
            from province_data import province_location_reference
            location = province_location_reference(q, recognition)
            if location and len(places) == 1 and places[0].get("entity_id") == location["entity_id"]:
                source = "Vietnam Province Catalog " + str(location["catalog_version"])
                return response(result={
                    "answer": f"{location['name']} thuộc vùng {location['region']} của Việt Nam.",
                    "confidence": "MEDIUM", "data_status": "REFERENCE",
                    "sources": [source], "knowledge_evidence": [], "answer_scope_gaps": [],
                }, subjects=entities)

        if self._local_festival_examples(q, primary, places, recognition=recognition, requested=requested):
            name = places[0]["name"]
            from answer_recovery import _enabled
            from festival_outcomes import cultural_festival_profile, festival_example_supported
            from knowledge_layer import load_typed_claims

            if (_published_cognition_enabled() and shared_knowledge_authority()
                    and (_enabled() or stopped_review_enabled())):
                if profile := cultural_festival_profile(entities[0], load_typed_claims(), today=today):
                    return response(result=profile, subjects=entities)
            evidence = []
            seen = set()
            for claim in exact_place_claims([name, (places[0].get("catalog") or {}).get("name")]):
                if (claim.get("status") != "VERIFIED"
                        or claim.get("domain") != "FESTIVAL"
                        or claim.get("source_type") != "curated_official_reference"
                        or claim.get("verification_scope") != "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY"
                        or claim.get("entity_id") not in (None, entities[0]["entity_id"])):
                    continue
                urls = _published_source_urls(claim)
                fact = _knowledge_fact_for_domain(claim, "FESTIVAL")
                if not urls or not fact or fact in seen or not festival_example_supported(fact, today=today):
                    continue
                seen.add(fact)
                evidence.append({"subject": name, "entity_id": entities[0]["entity_id"],
                                 "claim_key": "FESTIVAL", "fact": fact,
                                 "source": claim["source"], "source_urls": urls,
                                 "status": "REFERENCE"})
            if evidence:
                return response(result={
                    "answer": name + "\n" + "\n".join("• " + item["fact"] for item in evidence)
                              + "\nLịch tổ chức từng năm cần kiểm tra riêng.",
                    "confidence": "MEDIUM", "data_status": "REFERENCE",
                    "sources": list(dict.fromkeys(item["source"] for item in evidence)),
                    "knowledge_evidence": evidence,
                }, subjects=entities)
            return response(f"Chưa có đủ nguồn đã đối chiếu để giới thiệu các lễ hội địa phương tiêu biểu ở {name}.",
                            subjects=entities)

        if (primary == "RELATIONSHIPS" and not any(e["entity_type"] == "PERSON" for e in entities)
                and re.match(r"^vua\s+(?!nào\b|thời\b|trong\b)\w+\s+\w+\s+(?:có|đã|là|thuộc)\b", _norm(q))):
            return response("Chưa xác định được nhân vật bạn hỏi. Bạn có thể bổ sung tên hoặc mốc thời gian để đối chiếu mối liên hệ?")

        # Seasonal preparation cannot establish a current hazard or clearance.
        if (primary == "RISK" and len(places) == len(entities) == 1 and not non_geo
                and re.search(r"\b(?:cần kiểm tra|cần biết|lưu ý)\b", _norm(q))
                and not re.search(r"\b(?:hôm nay|ngày mai|hiện tại|hiện nay|lúc này|mới nhất|đang|sắp tới)\b", _norm(q))):
            name, eid = places[0]["name"], entities[0]["entity_id"]
            for claim in exact_place_claims([name], entity_ids=[eid]):
                urls = _published_source_urls(claim)
                if (claim.get("claim_scope") != "SEASONAL_TRAVEL_SAFETY" or not urls
                        or claim.get("entity_id") not in (None, eid)):
                    continue
                fact = claim["summary"]
                evidence = {"subject": name, "claim_key": "RISK", "source_urls": urls, "fact": fact,
                            "status": "VERIFIED"}
                if claim.get("entity_id") == eid:
                    evidence.update(entity_id=eid, claim_ids=claim.get("claim_ids", []))
                    if type(claim.get("revision")) is int and claim.get("id"):
                        evidence["claim_revisions"] = [{"knowledge_id": claim["id"], "revision": claim["revision"]}]
                return response(result={
                    "answer": f"An toàn theo mùa tại {name}. {fact} Đây là hướng dẫn chuẩn bị theo mùa. Kiểm tra lại thông báo chính thức và điều kiện tại điểm trước khi khởi hành.",
                    "confidence": "MEDIUM", "data_status": "REFERENCE",
                    "sources": [claim["source"]], "knowledge_evidence": [evidence],
                }, subjects=entities)

        # Explicit lookup and comparison retain the recognized subject even when
        # all exact evidence is missing. Operational questions need a place.
        subjects = non_geo if non_geo and not compared else entities
        if non_geo and primary in OPERATIONAL and not mixed and not compared:
            return response("Yêu cầu này cần thông tin vận hành cho một địa điểm cụ thể. Bạn có thể bổ sung địa điểm?", subjects=subjects)
        if non_geo and len(non_geo) == 1 and primary in {"GENERAL_QA", "HISTORY", "DESTINATION"}:
            primary = {"PERSON": "PEOPLE", "FOOD": "FOOD"}.get(non_geo[0]["entity_type"], primary)

        if compared and len(subjects) < 2:
            return response("Bạn hãy cho biết hai đối tượng và tiêu chí cần so sánh.", subjects=subjects)
        if primary in {"RELATIONSHIPS", "GENERAL_QA", "FESTIVAL", "GEOGRAPHY"} and not operational_parts:
            from knowledge_cognition import _synthesize_facets, local_relationship_plan
            relationships = local_relationship_plan(q, recognition, primary)
            if relationships:
                if primary == "GEOGRAPHY":
                    primary = "RELATIONSHIPS"
                    intents = [primary, *(intent for intent in intents if intent != primary)]
                result = (synthesize(relationships) if _published_cognition_enabled()
                          else _synthesize_facets(relationships, {}, allow_catalog=False))
                return response(result=result, subjects=subjects)
        # The legacy contract groups customs, crafts and general culture
        # under one dimension, and may omit religion altogether. A compound
        # cultural question therefore used to exit before the exact facet
        # planner could distinguish its evidence needs. Preserve the narrow
        # multi-facet route even when there is only one coarse dimension.
        cultural_multipart = False
        if (primary == "CULTURE" and len(entities) == 1
                and entities[0].get("is_geographic") and not compared
                and recognition.get("purpose") == "LOOKUP"
                and set(requested) <= {"culture"}):
            explicit_facets = set(_facets(_without_names(q, recognition)))
            cultural_multipart = (len(explicit_facets) >= 2
                and explicit_facets <= {"topic:18", "topic:18/customs", "topic:20", "topic:25"}
                and bool(explicit_facets & {"topic:18/customs", "topic:20", "topic:25"}))
        if not (non_geo or compared or mixed or cultural_multipart) and (primary in OPERATIONAL or primary == "GUIDE_SCRIPT" or len(requested) < 2):
            return None
        plan_intent = "GENERAL_QA" if compared or (mixed and primary != "FOOD") else primary
        food_mixed = mixed and plan_intent == "FOOD" and bool(required_food_checks(split_food_request(q)[0]))
        if food_mixed and not _published_cognition_enabled():
            from knowledge_cognition import _synthesize_facets
            plan = plan_query(q, recognition, plan_intent, typed_view=(set(), {}))
            if plan and plan.get("food_requirements"):
                return response(result=_synthesize_facets(plan, {}, allow_catalog=False), subjects=subjects)
        plan = plan_query(q, recognition, plan_intent)
        multipart = plan and len({job["facet"] for job in plan["jobs"]}) > 1
        if not plan and mixed and subjects and not non_geo and not compared:
            # The typed planner can be empty for a name-only identity. Preserve
            # all explicitly requested dimensions and use only reviewed, exact
            # subject-and-domain records for the stable portions.
            coverage, evidence, parts = [], [], []
            for entity in subjects:
                name = entity["name"]
                for dimension in requested:
                    domain = "GUIDE_SCRIPT" if dimension == "script" else dimension.upper()
                    label = extra_dimensions.get(dimension, {"current":"thông tin hiện hành", "history":"lịch sử", "culture":"văn hóa", "script":"bài thuyết minh", "geography":"địa lý", "architecture":"kiến trúc"}.get(dimension, dimension))
                    claims = [
                        (claim, urls) for claim in exact_place_claims([name])
                        if dimension not in operational_parts
                        and claim.get("source_type") in {"curated_official_reference", "curated_publisher_reference"}
                        and claim.get("domain") == domain
                        and claim.get("entity_id") in (None, entity["entity_id"])
                        and (urls := _published_source_urls(claim))
                    ]
                    coverage.append({"entity_id": entity["entity_id"], "subject": name,
                                     "topic_id": dimension, "label": label,
                                     "status": "AVAILABLE" if claims else "MISSING",
                                     "fact_count": len(claims), "conflict_count": 0})
                    if not claims:
                        parts.append(f"{name} — chưa đủ dữ liệu đã kiểm chứng về {label}.")
                    for claim, urls in claims:
                        parts.append(claim["summary"])
                        evidence.append({"subject": name, "claim_key": domain, "status": "VERIFIED",
                                         "fact": claim["summary"], "source": claim["source"], "source_urls": urls})
            return response(result={"answer": "\n".join(parts), "confidence": "MEDIUM" if evidence else "LOW",
                                    "data_status": "PARTIAL" if evidence else "UNKNOWN",
                                    "sources": list(dict.fromkeys(row["source"] for row in evidence)),
                                    "knowledge_evidence": evidence,
                                    "cognition": {"action": "LOOKUP", "complete": False,
                                                  "coverage": coverage, "total": len(coverage)}},
                            subjects=subjects)
        if not plan:
            if non_geo or compared:
                return response("Chưa có đủ dữ kiện kiểm chứng về " + ", ".join(e["name"] for e in subjects) + ".",
                                subjects=subjects)
            return None
        if not (non_geo or compared or mixed or multipart):
            return None
        result = synthesize(plan)
        if cultural_multipart:
            result = _retain_cultural_background(result, plan)
            result = _retain_regional_culture_context(result, plan)
        remaining_parts = [key for key in operational_parts if key not in plan.get("food_requirements", ())]
        if mixed and remaining_parts:
            names = ", ".join(entity["name"] for entity in subjects)
            for dimension in remaining_parts:
                label = extra_dimensions[dimension]
                result["answer"] += f"\n{names} — chưa đủ dữ liệu đã kiểm chứng về {label}."
                result["cognition"]["coverage"].extend(
                    {"entity_id": entity["entity_id"], "subject": entity["name"], "topic_id": dimension,
                     "label": label, "status": "MISSING", "fact_count": 0, "conflict_count": 0}
                    for entity in subjects)
            result["cognition"]["total"] += len(subjects) * len(remaining_parts)
            result["cognition"]["complete"] = False
            result["data_status"] = "PARTIAL" if result["knowledge_evidence"] else "UNKNOWN"
        return response(result=result, subjects=subjects)

    def _guide_faq_from_catalog(self, q, primary, intents, places):
        # A general FAQ is not a request for an exact statistic, date or
        # historical person. Use only the resolved destination's own fields.
        # Do not claim survey-backed frequency or invent a specific question's answer.
        if shared_knowledge_authority() or primary != "GUIDE_SCRIPT" or len(places) != 1:
            return None
        place = places[0]
        name = str(place.get("name") or "")
        cat = place.get("catalog") or {}
        if not name or not cat.get("name"):
            return None
        request = _norm(q).rstrip("?")
        templates = (
            "những câu hỏi du khách thường hỏi về {name} và cách hdv giải thích chính xác là gì",
            "câu hỏi du khách thường hỏi về {name}",
            "những câu hỏi thường gặp về {name} dành cho hdv",
        )
        if request not in {t.format(name=_norm(name)) for t in templates}:
            return None
        facts = []
        for field, label, question in (
            ("overview", "Tổng quan", "Điểm đến này có gì đặc biệt?"),
            ("history", "Lịch sử", "Nơi đây có bối cảnh lịch sử như thế nào?"),
            ("culture", "Văn hóa", "Khách nên tìm hiểu nét văn hóa nào?"),
            ("food", "Ẩm thực", "Nên thưởng thức đặc sản gì?"),
        ):
            value = cat.get(field)
            if isinstance(value, str) and value.strip():
                facts.append((label, question, value.strip()))
        if len(facts) < 2:
            return None
        lines = [f"Gợi ý hỏi đáp dành cho HDV khi giới thiệu {name}:"]
        for _, question, value in facts:
            lines.append(f"• {question}\n{value}")
        lines.append("HDV nên điều chỉnh phần giới thiệu theo thời lượng tham quan và mối quan tâm của đoàn.")
        return {"ok": True, "engine": self.VERSION, "query": q,
                "intent": primary, "intents": intents, "places": places,
                "answer": "\n".join(lines), "confidence": "MEDIUM", "data_status": "REFERENCE",
                "sources": ["HDVIA Destination Catalog"],
                "knowledge_evidence": [{"subject":name, "claim_key":label, "source":"HDVIA Destination Catalog",
                                        "fact":value, "status":"REFERENCE", "source_urls":[]}
                                       for label, _, value in facts],
                "predicted_questions": self.predict_questions(q, intents, places),
                "routing": self._answer_scope(primary, places, q),
                "query_contract": self._query_contract(q, primary, places),
                "knowledge_enrichment": None, "self_healing": None}

    def _media_inventory_answer(self, q, primary, intents, places):
        # A local inventory audit is not a request to verify new photos.
        # Do not answer representative/latest-image requests from an inventory count.
        from media_warehouse import inventory_subject, is_inventory_request, read_inventory_audit

        if primary != "MEDIA" or len(places) != 1 or not is_inventory_request(q):
            return None
        entity = inventory_subject(self.recognition(q))
        if entity is None:
            return None
        name = entity["name"]
        if _norm(name) != _norm(places[0].get("name") or ""):
            return None
        subjects = [{"name": name, "entity_id": entity["entity_id"]}]
        read_state, audit = read_inventory_audit(name)
        if audit is None:
            return {"ok": True, "engine": self.VERSION, "query": q, "intent": primary,
                    "intents": intents, "places": places, "subjects": subjects,
                    "answer": f"Chưa đọc được kho ảnh lưu của {name} để kiểm kê. "
                              "Cần đối chiếu lại chỉ mục trước khi kiểm tra từng hồ sơ ảnh.",
                    "confidence": "LOW", "data_status": "UNKNOWN", "sources": [],
                    "knowledge_evidence": [], "media_inventory_read": read_state,
                    "answer_scope_gaps": ["chỉ mục ảnh lưu cần đọc lại"], "predicted_questions": [],
                    "routing": self._answer_scope(primary, places, q),
                    "query_contract": self._query_contract(q, primary, places),
                    "knowledge_enrichment": None, "self_healing": None}
        audit = {**audit, "entity_id": entity["entity_id"]}
        if not audit["total"]:
            # A successfully read empty exact-label inventory is different
            # from a missing/corrupt index, and from a photo identity verdict.
            return {"ok":True,"engine":self.VERSION,"query":q,"intent":primary,"intents":intents,
                    "places":places,"subjects":subjects,
                    "answer":f"Chưa có hồ sơ ảnh được lưu đúng tên {name} để rà soát. Không thể kết luận có hay không có ảnh gắn sai trong các địa danh liên quan. Cần xác minh trực quan, nguồn và quyền sử dụng của từng ảnh trước khi quyết định loại bỏ.",
                    "confidence":"LOW","data_status":"UNKNOWN",
                    "sources":["Kiểm tra hồ sơ ảnh HDVIA"],"knowledge_evidence":[],
                    "answer_scope_gaps":["hồ sơ ảnh đúng đối tượng cần rà soát"],
                    "media_inventory_audit":audit,"predicted_questions":[],
                    "routing":self._answer_scope(primary,places,q),
                    "query_contract":self._query_contract(q,primary,places),
                    "knowledge_enrichment":None,"self_healing":None}
        counts = audit["issue_counts"]
        labels = {
            "ENTITY_ID_MISSING": "thiếu mã định danh đối tượng",
            "PIXEL_PROOF_MISSING_OR_FAILED": "thiếu hoặc không đạt xác minh trực quan",
            "IMAGE_URL_MISSING": "thiếu đường dẫn ảnh hợp lệ",
            "PROVENANCE_URL_MISSING": "thiếu đường dẫn nguồn",
            "REUSE_RIGHTS_NOT_APPROVED": "chưa đủ quyền sử dụng",
            "ATTRIBUTION_REVIEW_REQUIRED": "cần kiểm tra thông tin tác giả",
        }
        lines = [f"Kiểm tra các hồ sơ ảnh được lưu đúng tên {name}: có {audit['total']} hồ sơ.",
                 f"Đã loại hoặc cách ly {audit['blocked']} hồ sơ; {audit['publishable']} hồ sơ qua bộ lọc hồ sơ lưu."]
        for reason, label in labels.items():
            if counts.get(reason):
                lines.append(f"• {counts[reason]} hồ sơ {label}.")
        lines.append("Nên giữ các ảnh chưa đạt ngoài danh sách ảnh đại diện. "
                     "Kết quả chỉ phản ánh hồ sơ lưu đúng tên này, không bao gồm điểm trực thuộc; "
                     "không kết luận ảnh sai địa điểm chỉ vì thiếu chứng cứ.")
        return {"ok":True,"engine":self.VERSION,"query":q,"intent":primary,"intents":intents,
                "places":places,"subjects":subjects,"answer":"\n".join(lines),"confidence":"MEDIUM","data_status":"REFERENCE",
                "sources":["Kiểm tra hồ sơ ảnh HDVIA"],"knowledge_evidence":[],
                "answer_scope_gaps":["định danh và chứng cứ công khai của từng ảnh"],
                "media_inventory_audit":audit,"predicted_questions":[],
                "routing":self._answer_scope(primary,places,q),
                "query_contract":self._query_contract(q,primary,places),
                "knowledge_enrichment":None,"self_healing":None}

    def _verified_media_answer(self, q, primary, intents, places):
        """Consume the approved image warehouse without online or freshness claims."""
        if primary!="MEDIA" or len(places)!=1:
            return None
        request=_norm(q)
        use_images, needs_video = _stored_image_request(request)
        if not use_images:
            return None
        recognized=self.recognition(q)
        entities=recognized.get("entities",[])
        if (len(entities)!=1 or recognized.get("ambiguities") or recognized.get("unresolved_specific")
                or not entities[0].get("is_geographic")
                or entities[0].get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION"):
            return None
        entity=entities[0]
        if not entity.get("entity_id") or places[0].get("entity_id")!=entity["entity_id"]:
            return None
        from media_warehouse import render_stored_images, verified_images_for_entity
        name=entity["name"]
        inventory=verified_images_for_entity(entity["entity_id"],name)
        if not inventory or not inventory["images"]:
            return None
        images=inventory["images"]
        recency = _image_recency_request(request)
        gaps=[]
        lines = render_stored_images(name, images)
        if recency:
            gaps.append("thời điểm chụp và ảnh cập nhật nhất")
            if recency == "capture_period":
                lines.append("Chưa có căn cứ về thời điểm chụp và múi giờ để xác nhận ảnh thuộc khoảng bạn hỏi.")
            else:
                lines.append("Chưa xác nhận ảnh nào mới nhất hoặc phản ánh hiện trạng hôm nay.")
            lines.append("Cần đối chiếu ngày chụp, ngày đăng, phạm vi so sánh và thời điểm kiểm. "
                         "Ngày tải lên chưa đủ căn cứ để kết luận.")
        if needs_video:
            gaps.append("video đã xác minh")
            lines.append("Chưa xác nhận video phù hợp.")
        return {"ok":True,"engine":self.VERSION,"query":q,"intent":primary,"intents":intents,
                "places":places,"answer":"\n".join(lines),"confidence":"MEDIUM",
                "data_status":"PARTIAL" if gaps else "VERIFIED","answer_scope_gaps":gaps,
                "sources":["HDVIA verified media warehouse"],"media_evidence":images,
                "knowledge_evidence":[{"entity_id":entity["entity_id"],"subject":name,
                    "claim_key":"STORED_VERIFIED_IMAGE","status":"VERIFIED","fact":row["title"] or "Ảnh đã lưu",
                    "source":"HDVIA verified media warehouse","source_urls":[row["source_url"]],
                    "media_id":row["media_id"]} for row in images],
                "media_inventory_sha256":inventory["inventory_sha256"],"media_freshness_verified":False,
                "predicted_questions":[],"routing":self._answer_scope(primary,places,q),
                "query_contract":self._query_contract(q,primary,places),"knowledge_enrichment":None,"self_healing":None}

    def _alternative_route_answer(self, q, intents, places):
        """Distinguish a road alternative from a nearby attraction or Plan B."""
        options = []
        status = "UNKNOWN"
        sources = []
        subject = " → ".join(p["name"] for p in places)
        diagnostic = "ENDPOINT_SCOPE_UNRESOLVED"
        if len(places) != 2:
            lines = ["Vui lòng xác định đúng một điểm xuất phát và một điểm đến để so sánh tuyến đường thay thế."]
        else:
            a, b = places
            a_lat, a_lon = self._coordinates_for_place(a)
            b_lat, b_lon = self._coordinates_for_place(b)
            response = {}
            missing_points = []
            for role, place, lat, lon in (("điểm đi", a, a_lat, a_lon), ("điểm đến", b, b_lat, b_lon)):
                if not (type(lat) in (int, float) and -90 <= lat <= 90
                        and type(lon) in (int, float) and -180 <= lon <= 180):
                    missing_points.append(f"{role} ({place['name']})")
            valid_coords = not missing_points and (a_lat, a_lon) != (b_lat, b_lon)
            diagnostic = "ENDPOINT_COORDINATES_UNAVAILABLE"
            if valid_coords:
                try:
                    response = OPEN_API_ADAPTER.route(f"{a_lon},{a_lat};{b_lon},{b_lat}", alternatives=True)
                except Exception:
                    response = {}
            response = response if isinstance(response,dict) else {}
            options = alternative_route_options(response, endpoints=((a_lat,a_lon),(b_lat,b_lon))) if valid_coords else []
            freshness = (response.get("freshness") or {}).get("state") if isinstance(response.get("freshness"),dict) else None
            if valid_coords:
                diagnostic = ("PROVIDER_DISABLED" if response.get("disabled") is True else
                              "PROVIDER_UNAVAILABLE" if response.get("ok") is not True else
                              "NO_ENDPOINT_BOUND_ROUTE" if not options else
                              "FRESHNESS_UNCONFIRMED" if freshness not in {"LIVE","CACHE"} else
                              "NO_DISTINCT_DESCRIBED_ALTERNATIVE" if len(options)<2 or
                              not all(o["road_summary"] for o in options) or
                              len({_norm(o["road_summary"]) for o in options})<2 else "ROUTE_OPTIONS_AVAILABLE")
            lines = [f"Tuyến {subject}:"]
            if options:
                sources = ["HDVIA Route Intelligence / OSRM"]
                label = ("kết quả định tuyến đã lưu" if freshness == "CACHE" else
                         "kết quả định tuyến vừa truy xuất" if freshness == "LIVE" else
                         "kết quả định tuyến chưa xác nhận thời điểm")
                for i, option in enumerate(options):
                    road = option["road_summary"] or "chưa có tên đường để nhận biết"
                    lines.append(f"• Phương án {i+1}: {road}; khoảng {option['distance_km']} km, "
                                 f"{option['duration_minutes']} phút ({label}).")
                if diagnostic == "ROUTE_OPTIONS_AVAILABLE":
                    status = "LIVE" if freshness == "LIVE" else "REFERENCE"
                    shortest=min(o["duration_minutes"] for o in options)
                    fastest=[o for o in options if o["duration_minutes"]==shortest]
                    if len(fastest)>1:
                        labels="; ".join(o["road_summary"] for o in fastest)
                        lines.append(f"Các phương án qua {labels} có cùng thời gian định tuyến ước tính ({shortest} phút theo số làm tròn); chưa đủ căn cứ để xếp một phương án nhanh hơn.")
                    else:
                        lines.append(f"Trong các tuyến được trả về, phương án qua {fastest[0]['road_summary']} có thời gian định tuyến ước tính ngắn nhất.")
                    lines.append("Đây chỉ là căn cứ so sánh trước chuyến đi, không phải xác nhận tuyến đang thông thoáng hay an toàn.")
                else:
                    status = "PARTIAL"
                    if len(options) == 1:
                        lines.append("Nhà cung cấp chỉ trả về một tuyến phù hợp với truy vấn định tuyến. "
                                     "Điều này chưa chứng minh đây là con đường duy nhất ngoài thực tế; "
                                     "không cần tạo thêm phương án nếu không có tuyến khác phù hợp.")
                    lines.append("Chưa có đủ thông tin về tuyến đường thay thế để so sánh và chọn tuyến.")
            elif not valid_coords:
                if missing_points:
                    lines.append("Chưa xác định được tọa độ " + " và ".join(missing_points) + ".")
                else:
                    lines.append("Hai đầu tuyến đang trùng tọa độ.")
                lines.append("Vui lòng cho biết mốc đón, trả cụ thể để kiểm tra lại tuyến đường.")
            else:
                lines.append("Chưa có đủ dữ liệu định tuyến đường bộ để đề xuất tuyến thay thế.")
            lines.append("Các tuyến định tuyến chưa xác nhận khả năng tiếp cận bằng từng loại xe. "
                         "Cần đối chiếu biển hạn chế tải trọng, chiều cao, kích thước xe, "
                         "độ rộng đường, nơi quay đầu và điểm đón trả trước khi chốt xe đoàn. "
                         "Nếu xe lớn không vào được, chỉ đề xuất đổi xe hoặc đi bộ khi đã xác minh điều kiện tiếp cận.")
            lines.append("Thời gian định tuyến không xác nhận tình trạng ùn tắc, đường đóng hoặc mức an toàn do thời tiết. "
                         "Cần kiểm tra thông báo giao thông và thời tiết trước khi quyết định.")
        gaps = [] if status in {"LIVE", "REFERENCE"} else ["tuyến đường thay thế"]
        return {"ok": True, "engine": self.VERSION, "query": q, "intent": "ROUTE",
                "intents": intents, "places": places, "answer": "\n".join(lines),
                "confidence": "MEDIUM" if options else "LOW", "data_status": status,
                "sources": sources, "knowledge_evidence": [],
                "route_alternatives": options, "answer_scope_gaps": gaps,
                "route_diagnostics":{"state":diagnostic,"traffic_verified":False,"weather_safety_verified":False,
                                     "provider_route_count":len(options),"only_road_verified":False,
                                     "vehicle_access_verified":False},
                "predicted_questions": [], "routing": self._answer_scope("ROUTE", places, q),
                "query_contract": self._query_contract(q, "ROUTE", places),
                "knowledge_enrichment": None, "self_healing": None}

    def answer_with_research_review(self, query: str, receipt: Dict[str,Any] | None,
                                    *, journey: Dict[str,Any] | None=None) -> Dict[str,Any]:
        """Carry review-only references to the actual answer; never promote them."""
        from research_reference_bridge import attach_reference
        result=self.answer(query,journey=journey,allow_inline_research=False)
        return attach_reference(query,result,receipt)

    @reuse_place_resolution
    def answer(self, query: str, *, journey: Dict[str, Any] | None = None, allow_inline_research: bool = True) -> Dict[str, Any]:
        if journey and isinstance(journey.get("operations"), dict):
            from tour_connections import delay_advice
            if advice := delay_advice(query, journey):
                return {"query": query, "places": [], "days": [], "sources": [], "predicted_questions": [],
                        "confidence": "MEDIUM", **advice}
        from guide_language import unwrap_question_envelope
        question = unwrap_question_envelope(query) if journey is None else query
        result = self._answer_request(question, journey=journey, allow_inline_research=allow_inline_research)
        if journey is None and _published_cognition_enabled() and shared_knowledge_authority():
            if (os.getenv("HDVIA_AUTOMATION_STOP") == "0"
                    and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1"
                    and result.get("data_status") in ("UNKNOWN", "PARTIAL", "VERIFIED")
                    and result.get("intent") in {"GUIDE_SCRIPT","GENERAL_QA","DESTINATION","NATURE",
                                                 "GEOGRAPHY","HISTORY","CULTURE","FOOD","TOURISM","RELIGION"}):
                from curated_question_scope import prefer_active_profile, select
                from knowledge_layer import load_typed_claims
                from knowledge_sync_engine import confirm_cognition_selection
                try:
                    selected = None
                    if result.get("knowledge_evidence") and result.get("data_status") in {"VERIFIED", "PARTIAL"}:
                        selected = prefer_active_profile(query, result)
                    if not selected and result.get("data_status") != "VERIFIED":
                        selected = select(query, result, load_typed_claims(), confirm_cognition_selection)
                    if selected:
                        return {**selected, "query": query}
                except (ValueError, TypeError, KeyError, OSError, RuntimeError, AttributeError):
                    pass  # Retain original response if any contract field is malformed.
            from reviewed_question_recovery import can_review, recover
            try:
                if can_review(result, active=os.getenv("HDVIA_AUTOMATION_STOP") == "0"):
                    from knowledge_layer import load_typed_claims
                    from knowledge_sync_engine import confirm_cognition_selection
                    improvement = recover(question, result, load_typed_claims(),
                        lambda body: self._answer_request(body, allow_inline_research=False),
                        recognize=self.recognition, active=os.getenv("HDVIA_AUTOMATION_STOP") == "0",
                        confirm=confirm_cognition_selection)
                    if improvement:
                        result = {**improvement, "query": query}
            except (ValueError, TypeError, KeyError, OSError, RuntimeError, AttributeError):
                pass  # Preserve the original answer on a failed bounded review.
        # Keep the actual public request in the reply. Evidence, missing
        # fields and reliability come only from the original answer pipeline.
        if question != query and isinstance(result, dict):
            result = {**result, "query": query}
        return result

    def _answer_request(self, query: str, *, journey: Dict[str, Any] | None = None,
                        allow_inline_research: bool = True) -> Dict[str, Any]:
        from answer_requirements import apply_detail_gaps, requested_details

        requirements = requested_details(query)
        result = self._answer_once(query, journey=journey, allow_inline_research=allow_inline_research)
        if (not journey and result.get("data_status") == "UNKNOWN"
                and not result.get("knowledge_evidence")
                and _published_cognition_enabled() and shared_knowledge_authority()):
            from qa.frozen_answer_scope import stopped_review_enabled
            if os.getenv("HDVIA_AUTOMATION_STOP") == "0" or stopped_review_enabled():
                from adaptive_cognition import recover_empty
                if recovered := recover_empty(query, result, self.recognition):
                    result = {**result, **recovered}
                    result["intents"] = [result["intent"], *(v for v in result.get("intents", [])
                                         if v != result["intent"])]
                    result["query_contract"] = self._query_contract(query, result["intent"], result.get("places", []))
                    result["routing"] = self._answer_scope(result["intent"], result.get("places", []), query)
        if not journey and result.get("intent") == "ROUTE" and not result.get("operational_evidence"):
            result = _route_schedule_gap(result, route_request_fields(query))
        result = apply_detail_gaps(result, requirements)
        if result.get("intent") == "FOOD":
            food_request, _ = split_food_request(query)
            entities = result.get("places", ()) or result.get("subjects", ())
            if required := required_food_checks(food_request):
                mark_food_requirements(result, required, entities)
            return mark_food_serving_details(result, food_request, entities)
        if (not journey and result.get("ok") and result.get("data_status") == "UNKNOWN"
                and result.get("intent") in {"TOURISM", "ARCHITECTURE"}
                and not result.get("knowledge_evidence") and not result.get("scope_incomplete")
                and not result.get("answer_scope_gaps") and not result.get("cognition")
                and os.getenv("HDVIA_AUTOMATION_STOP") == "0"
                and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1"
                and shared_knowledge_authority() and _published_cognition_enabled()):
            from answer_recovery import broad_visit
            from knowledge_layer import load_typed_claims
            q = (query or "").strip()
            if 0 < len(q) <= 160:
                visit = broad_visit(q, self.recognition(q), result["intent"], load_typed_claims())
                if visit:
                    return {**result, **visit}
        return result

    def _answer_once(self, query: str, *, journey: Dict[str, Any] | None = None, allow_inline_research: bool = True) -> Dict[str, Any]:
        q=(query or "").strip()
        if q and len(q) <= 160 and not journey:
            try:
                from guide_language import canonical
                q = canonical(q)
            except Exception:
                pass
        qn=_norm(q)
        intents=self.detect_intents(q)
        sovereignty_subjects = _sovereignty_subjects(q)
        if sovereignty_subjects == ["Hoàng Sa"]:
            from festival_outcomes import (an_vinh_reading_request, commemoration_request,
                                           ritual_profile_request, ritual_title_only)
            if commemoration_request(q) or an_vinh_reading_request(q) or ritual_profile_request(q):
                intents = ["FESTIVAL"]
                sovereignty_subjects = []
            elif ritual_title_only(q, today=datetime.now(LOCAL).date()):
                sovereignty_subjects = []
        if sovereignty_subjects:
            subject_text = " và ".join(f"quần đảo {name}" for name in sovereignty_subjects)
            answer = (
                f"Theo lập trường chính thức của Việt Nam, {subject_text} thuộc chủ quyền Việt Nam. "
                "HDVIA đang trình bày lập trường của Việt Nam; khi thuyết minh, nên phân biệt rõ "
                "lập trường của Việt Nam với quan điểm của các bên liên quan và dẫn nguồn phù hợp."
            )
            primary = "SOVEREIGNTY"
            places = []
            scope = self._answer_scope(primary, places, q)
            return {
                "ok": True,
                "engine": self.VERSION,
                "query_contract": self._query_contract(q, primary, places),
                "query": q,
                "intent": primary,
                "intents": intents,
                "places": places,
                "answer": answer,
                "confidence": "MEDIUM",
                "data_status": "REFERENCE",
                "sources": ["Lập trường chính thức của Việt Nam"],
                "knowledge_evidence": [],
                "predicted_questions": self.predict_questions(q, intents, places),
                "routing": scope,
                "knowledge_enrichment": None,
                "self_healing": None,
                "coverage": {"categories": CATEGORIES, "recognized_place_count": 0,
                             "knowledge_mode": "verified-first; editorial reference is labeled and unknown facts are surfaced instead of invented",
                             "retrieval": "intent-aware multi-signal ranking",
                             "point_intelligence": "enabled"},
            }
        from answer_photos import request_subject, reference_answer, site_observation
        photo_subject = request_subject(query, self.recognition) if not journey else None
        if photo_subject:
            # Inventory requests and verified media retain their own path. A
            # parent place must never answer for its named child landmark.
            media = self._verified_media_answer(query, "MEDIA", ["MEDIA"], [photo_subject])
            return media or reference_answer(query, photo_subject)
        if not journey and (observation := site_observation(query, self.recognition)):
            return observation
        if not journey:
            # A specific field question can mention a guide or a parent place
            # without requesting a service or a destination overview.
            from guide_field_references import field_reference_answer
            if reference := field_reference_answer(query):
                primary = reference["intent"]
                places = reference.get("places") or []
                return {**reference, "engine": self.VERSION,
                        "query_contract": self._query_contract(query, primary, places, field_reference=True),
                        "routing": self._answer_scope(primary, places, query)}
        places=self.resolve_places(q)
        primary=self._primary_intent(q, intents)
        if (not journey and len(q) <= 240 and primary in {"GENERAL_QA", "RELATIONSHIPS", "ECONOMY"}
                and q.rstrip().endswith(("?", "."))):
            from local_detail_scope import detail_job
            detail = detail_job(q, self.recognition(q))
            if detail:
                # Derived from the complete request before consulting any stored claim.
                primary = detail["local_detail"][1]
                intents = [primary, *(item for item in intents if item != primary)]
        scope=self._answer_scope(primary, places, q)
        if not journey:
            if primary == "MEDIA":
                from qa.media_review_scope import reviewed_media_answer

                if media_result := reviewed_media_answer(q):
                    return {**media_result, "places": places, "intents": intents, "query": q, "routing": scope}
            from qa.operational_evidence import scoped_provider_answer

            # A receipt for an unrelated live query must not shadow local cultural evidence.
            if not self._local_festival_examples(q, primary, places):
                if provider_result := scoped_provider_answer(q, primary):
                    return {**provider_result, "places": places, "intents": intents, "query": q, "routing": scope}
            if primary == "ROUTE" and len(places) == 2:
                fields = route_request_fields(q)
                if fields and fields <= {"departure", "arrival"}:
                    # No timetable evidence. Skip an unrelated road-distance request.
                    return {"ok": True, "engine": self.VERSION, "query": q, "intent": primary,
                            "places": places, "intents": intents, "routing": scope, "sources": [],
                            "knowledge_evidence": [], "data_status": "UNKNOWN", "answer": "",
                            "query_contract": self._query_contract(q, primary, places),
                            "predicted_questions": [], "knowledge_enrichment": None, "self_healing": None}
        if os.getenv("HDVIA_AUTOMATION_STOP") == "0" and not journey and primary not in {"SAFETY", "EMERGENCY", "WEATHER", "ROUTE", "MEDIA"}:
            from guide_incidents import incident_guidance
            advice = incident_guidance(q)
            if advice:
                return {"ok": True, "engine": self.VERSION, "query": q, "intent": "GUIDE_INCIDENT",
                        "intents": ["GUIDE_INCIDENT"], "places": [], "answer": advice,
                        "confidence": "MEDIUM", "data_status": "REFERENCE", "sources": [],
                        "knowledge_evidence": [], "predicted_questions": [],
                        "knowledge_enrichment": None, "self_healing": None,
                        "routing": self._answer_scope("GUIDE_INCIDENT", [], q),
                        "query_contract": self._query_contract(q, "GUIDE_INCIDENT", [])}
        cognition_fallback=False
        media_audit = self._media_inventory_answer(q, primary, intents, places)
        if media_audit is not None:
            return media_audit
        media_answer = self._verified_media_answer(q, primary, intents, places)
        if media_answer is not None:
            return media_answer
        scoped_answer = self._identity_scoped_answer(q, primary, intents, places) if not (journey and primary == "ITINERARY") else None
        if scoped_answer is not None:
            return scoped_answer
        if primary == "ROUTE" and _route_alternative_requested(q):
            return self._alternative_route_answer(q, intents, places)
        if (primary == "TOURISM" and places and
                any(_has_term(qn, phrase) for phrase in ("thời điểm nào", "thời điểm tham quan", "mùa nào", "tháng nào"))):
            # Try exact approved seasonal evidence before the existing
            # missing-data fallback. Never enable the staging/preview seed.
            from knowledge_recognition import is_seasonal_travel_query
            if (is_seasonal_travel_query(q)
                    and _published_cognition_enabled()):
                try:
                    published = self._published_cognition_answer(q, primary, intents, places)
                    facet = "topic:03/seasonal_tourism"
                    if (published and published.get("cognition", {}).get("topics") == [facet]
                            and published.get("knowledge_evidence")
                            and all(row.get("claim_key") == facet for row in published["knowledge_evidence"])):
                        return published
                except Exception:
                    # Preserve the existing safe fallback, record the actual failure.
                    cognition_fallback = True
            names = ", ".join(place["name"] for place in places)
            return {"ok": True, "intent": primary, "intents": intents, "places": places,
                    "answer": f"Chưa có đủ dữ liệu đã kiểm chứng để đề xuất thời điểm tham quan {names}. "
                              "Nếu đã có ngày dự kiến, bạn có thể kiểm tra dự báo và lịch hoạt động tại điểm.",
                    "data_status": "UNKNOWN", "confidence": "LOW", "sources": [],
                    "knowledge_evidence": [], "predicted_questions": [], "routing": scope,
                    "cognition_route_diagnostics":{"state":"TYPED_READ_FAILED_LEGACY_FALLBACK" if cognition_fallback
                                                   else "LEGACY_OR_SPECIALIST_RESPONSE","new_path_verified":False}}
        weather_target_date = None
        weather_missing = []
        if primary == "WEATHER":
            from journey_operations import requested_weather_date
            has_date, requested_date = requested_weather_date(query)
            today_vn = datetime.now(LOCAL).date()
            relative = re.search(r"\b(hôm nay|ngày mai)\b", qn)
            if not has_date and relative and not re.search(r"\b\d+\s*ngày\b|\btừ ngày mai\b|\bđến ngày mai\b", qn):
                has_date = True
                offset = int(relative.group(1) == "ngày mai")
                requested_date = (today_vn + timedelta(days=offset)).isoformat()
            in_window = (requested_date and today_vn.isoformat() <= requested_date
                         < (today_vn + timedelta(days=FORECAST_DAYS)).isoformat())
            # Direct dated questions within the forecast window must use the
            # provider below, not the empty journey-context branch.
            if has_date and in_window and not journey:
                weather_target_date = requested_date
            elif has_date:
                forecast = (journey or {}).get("weather") or {}
                rows, receipts, selected = [], [], {}
                if in_window:
                    from weather_tour_analysis import align_forecast_slots
                    requested_names = {_norm(p["name"]) for p in places if p.get("name")}
                    for name, values in forecast.items():
                        if requested_names and _norm(name) not in requested_names:
                            continue
                        point = align_forecast_slots(values, requested_date, days=1)[0]
                        if has_forecast_values(point):
                            receipts.append(point)
                            details = [point["condition"]] if planning_metric(point, "code") is not None and point.get("condition") else []
                            details.extend(label.format(value) for key, label in (
                                ("rain", "xác suất mưa {}%"), ("wind", "gió tối đa {} km/h"),
                                ("tmax", "nhiệt độ cao nhất {}°C"),
                            ) if (value := planning_metric(point, key)) is not None)
                            if details:
                                rows.append(f"{name}: {', '.join(details)}.")
                                selected[name] = [point]
                display_date = f"{requested_date[8:10]}/{requested_date[5:7]}/{requested_date[:4]}" if requested_date else ""
                state = context_forecast_state(receipts, datetime.now(LOCAL)) if rows else "UNKNOWN"
                if rows:
                    answer = f"Dự báo ngày {display_date}. " + " ".join(rows)
                    if state == "REFERENCE":
                        answer += " Đây là dữ liệu trong hồ sơ. Kiểm tra bản dự báo hiện hành."
                    elif len(rows) < len(places) or any(not complete_planning_metrics(row) for row in receipts):
                        state = "PARTIAL"
                        answer += " Dữ liệu còn thiếu cho ngày được hỏi."
                    details = _journey_weather_details(q, selected, state, today_vn, dated=True)
                    if details:
                        answer += "\n" + "\n".join(details)
                elif display_date:
                    answer = f"Chưa có dữ liệu dự báo phù hợp cho ngày {display_date}."
                else:
                    answer = "Hãy xác nhận một ngày cụ thể với ngày, tháng và năm để kiểm tra dự báo."
                if state in {"UNKNOWN", "PARTIAL", "REFERENCE"} and display_date:
                    answer = "\n".join([answer, *_weather_reference_steps(places, state)])
                if state == "UNKNOWN":
                    answer = "\n".join([answer, *_missing_weather_checks(q)])
                alert_sources = []
                if in_window and places:
                    messages, alert_sources = _reviewed_weather_alerts(places, requested_date)
                    answer = "\n".join([*messages, answer])
                return {"ok": True, "intent": primary, "intents": intents, "places": places,
                        "answer": answer, "data_status": state,
                        "query_contract": self._query_contract(q, primary, places),
                        "confidence": "MEDIUM" if rows else "LOW",
                        "sources": alert_sources + (["Journey Intelligence / Weather"] if rows else []),
                        "knowledge_evidence": [], "predicted_questions": [], "routing": scope}
        # Prefer exact sourced guide interpretation to uncited catalog FAQ.
        if primary == "GUIDE_SCRIPT":
            from knowledge_cognition import guide_faq_subject
            if (guide_faq_subject(q, self.recognition(q))
                    and _published_cognition_enabled()):
                try:
                    published = self._published_cognition_answer(q, primary, intents, places)
                    if (published and published.get("data_status") in {"VERIFIED", "PARTIAL"}
                            and published.get("knowledge_evidence")
                            and all(row.get("claim_key") == "topic:36/site_interpretation"
                                    for row in published["knowledge_evidence"])):
                        return published
                except Exception:
                    cognition_fallback = True
        faq = self._guide_faq_from_catalog(q, primary, intents, places)
        if faq is not None:
            if cognition_fallback:
                faq["cognition_route_diagnostics"]={"state":"TYPED_READ_FAILED_LEGACY_FALLBACK","new_path_verified":False}
            return faq
        if _published_cognition_enabled():
            try:
                published = self._published_cognition_answer(q, primary, intents, places)
                if published is not None:
                    return published
            except Exception:
                # Retain compatibility fallback, but do not silently certify
                # the newer typed path as healthy when its read failed.
                cognition_fallback=True
        if os.environ.get("HDVIA_BETA3_COGNITION_PREVIEW", "0") == "1":
            preview = self._beta3_candidate_answer(q, primary, intents, places)
            if preview is not None:
                return preview
        # Primary intent is selected by the evidence-ranked router above.
        lines=[]; sources=[]; confidence="LOW"
        data_status="UNKNOWN"
        pending_domain_boundary=[]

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
        concept_key = re.sub(r"\s+(?:là gì|nghĩa là gì|được hiểu là gì)$", "", _norm(q).rstrip("?").strip())
        if primary == "GENERAL_QA" and concept_key in concept_answers:
            lines.extend(concept_answers[concept_key])
            confidence="HIGH"; data_status="VERIFIED"; sources.append("HDVIA Concept Knowledge")


        # Geography/admin answers use the current province registry and the
        # destination's own curated POI list; they never infer proximity from
        # unrelated knowledge summaries.
        registry_missing = []
        registry_location_answer = False
        registry_sources = []
        from guide_study import physical_study
        if primary in ("GEOGRAPHY", "ADMIN") and places and not physical_study(q):
            from answer_focus import operational_focus, request_phrase
            geo_focuses = operational_focus(q, primary, places=places)
            registry_lines, data_status, registry_sources, registry_missing = _registry_scope_answer(
                places, primary, focuses=geo_focuses)
            # The complete administrative location response should not be
            # followed by unrelated attraction summaries. Do not suppress
            # supplements for mixed, exact-address or coordinate requests.
            registry_location_answer = bool(
                geo_focuses == ["LOCATION"] and data_status == "VERIFIED"
                and not registry_missing and registry_lines
                and not request_phrase(q, "tọa độ", "kinh độ", "vĩ độ", "địa chỉ",
                                       "cảnh quan", "địa hình", "khoảng cách"))
            lines.extend(registry_lines)
            sources.extend(registry_sources)
            confidence = "HIGH" if data_status == "VERIFIED" else "MEDIUM" if data_status == "PARTIAL" else "LOW"

        # Route questions without a Journey context can still be useful when two
        # curated places have coordinates. This is deliberately labelled ESTIMATE
        # because it is straight-line distance, not live road routing or traffic.
        if primary == "ROUTE" and len(places) >= 2:
            a, b = places[0], places[1]
            a_lat, a_lon = self._coordinates_for_place(a)
            b_lat, b_lon = self._coordinates_for_place(b)
            if a_lat is not None and a_lon is not None and b_lat is not None and b_lon is not None:
                a_route = {**a, "lat": a_lat, "lon": a_lon}
                b_route = {**b, "lat": b_lat, "lon": b_lon}
                # First attempt real road routing. If the provider is unavailable,
                # retain a clearly labelled geographic estimate rather than inventing
                # a road distance.
                route_result = {}
                try:
                    route_response = OPEN_API_ADAPTER.route(f"{a_lon},{a_lat};{b_lon},{b_lat}") or {}
                    route_result = route_payload(route_response)
                except Exception:
                    route_result = {}
                rt = plan_stop(a_route,b_route,route_result=route_result,places=[x.get("catalog") or x for x in DESTINATIONS])
                if rt.get("distance_type") == "LIVE_ROAD_ROUTE":
                    duration = f"{rt['duration_minutes']//60} giờ {rt['duration_minutes']%60:02d} phút"
                    if rt.get("duration_type") == "LIVE_ROUTE_DURATION":
                        lines.append(f"{a['name']} → {b['name']}: khoảng {rt['distance_km']:.0f} km theo tuyến đường bộ hiện có, thời gian định tuyến khoảng {duration}.")
                        confidence="HIGH"; data_status="LIVE"
                    else:
                        lines.append(f"{a['name']} → {b['name']}: khoảng {rt['distance_km']:.0f} km theo dữ liệu định tuyến. Thời gian {duration} chỉ là ước tính lập kế hoạch; chưa có thời lượng từ nhà cung cấp.")
                        confidence="MEDIUM"; data_status="PARTIAL"
                    sources.append("HDVIA Route Intelligence / OSRM")
                else:
                    lines.append(f"{a['name']} → {b['name']}: khoảng cách địa lý {rt['straight_line_km']:.0f} km; đây không phải số km đường bộ LIVE vì chưa lấy được tuyến đường bộ.")
                    confidence="MEDIUM"; data_status="ESTIMATE"; sources.append("HDVIA Geo-Temporal Intelligence")
                if rt.get("distance_type") == "LIVE_ROAD_ROUTE" and rt.get("route_reference_candidates"):
                    names=[x.get("name") for x in rt["route_reference_candidates"][:5] if x.get("name")]
                    if names:
                        lines.append("Các địa danh tham khảo gần hình học tuyến, theo thứ tự dọc tuyến: " + " → ".join(names) + ". Chưa xác minh tuyến thực sự đi qua các địa danh này.")
                # Detect practical stop planning language even when the primary intent
                # is ROUTE. The answer remains concise but exposes the computed stop window.
                if any(k in qn for k in ("ăn trưa","ăn sáng","ăn tối","nghỉ trưa","điểm nghỉ","dừng nghỉ")):
                    # The first plan_stop call already ranks the midpoint
                    # with the same parameters and resolved coordinates.
                    cand=[x.get("name") for x in rt.get("corridor_candidates",[])[:4] if x.get("name")] if rt.get("distance_type") == "LIVE_ROAD_ROUTE" else []
                    if cand:
                        lines.append("Nếu cần bố trí ăn trưa, AI sẽ ưu tiên vùng gần hành lang tuyến và mốc giữa hành trình; cần kiểm tra nhà hàng/xe/bãi đỗ LIVE trước khi chốt điểm cụ thể.")
                        lines.append("Khu vực/điểm tham chiếu gần hành lang: " + ", ".join(cand) + ".")
        if primary == "ROUTE" and not lines:
            if len(places) < 2:
                lines.append("Để tính khoảng cách, thời gian di chuyển và tuyến thay thế, vui lòng cho biết điểm xuất phát và điểm đến cụ thể.")
            else:
                lines.append(f"Đã xác định hai đầu tuyến {places[0]['name']} và {places[1]['name']}, nhưng hiện chưa lấy đủ tọa độ để tính khoảng cách và thời gian di chuyển đáng tin cậy.")
            confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Route Input Boundary")
        elif primary == "PLAN_B" and not journey:
            if places:
                lines.append(f"Với {places[0]['name']}, chưa có đủ dữ liệu thời tiết và lịch trình để chốt một điểm thay thế cụ thể.")
                lines.append("Phương án an toàn trước mắt: ưu tiên điểm tham quan trong nhà hoặc hoạt động ít phụ thuộc thời tiết, đồng thời rút ngắn quãng di chuyển nếu mưa kéo dài.")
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
                status_lines, receipts = [], []
                today_vn = datetime.now(LOCAL).date().isoformat()
                for place, forecast in journey["weather"].items():
                    first = next((day for day in forecast if has_forecast_values(day)
                                  and day.get("date") == today_vn
                                  and planning_metric(day, "code") is not None), None)
                    if not first:
                        continue
                    receipts.append(first)
                    condition=first.get("condition") or "Chưa có dữ liệu"
                    temp=[]
                    if (low := planning_metric(first, "tmin")) is not None: temp.append(f"thấp {low:.0f}°C")
                    if (high := planning_metric(first, "tmax")) is not None: temp.append(f"cao {high:.0f}°C")
                    rain=planning_metric(first, "rain")
                    rain_text=f", xác suất mưa {rain}%" if rain is not None else ""
                    status_lines.append(f"{place}: {condition}{', ' + ', '.join(temp) if temp else ''}{rain_text}.")
                if status_lines:
                    lines.append("Dự báo hôm nay:")
                    lines.extend(status_lines)
                    data_status = context_forecast_state(receipts, datetime.now(LOCAL))
                    if data_status == "REFERENCE":
                        lines.append("Đây là dữ liệu trong hồ sơ. Kiểm tra bản dự báo hiện hành.")
                    confidence="MEDIUM"; sources.append("Journey Intelligence / Weather")
            elif primary == "WEATHER" and (journey.get("weather") or journey.get("weather_impact")):
                weather_lines, receipts = [], []
                scheduled = (journey.get("operations") or {}).get("kind") == "SUPPLIED_TOUR"
                missing = list(dict.fromkeys(name for day in journey.get("weather_impact", [])
                                             for name in day.get("forecast_missing_places", [])))
                for place, forecast in (journey.get("weather") or {}).items():
                    valid=[d for d in forecast if has_forecast_values(d)]
                    receipts.extend(valid)
                    rain_values=[value for d in valid if (value := planning_metric(d, "rain")) is not None]
                    period = "theo ngày đi" if scheduled else "trong các ngày có dự báo"
                    if rain_values:
                        max_rain=max(rain_values)
                        weather_lines.append(f"{place}: xác suất mưa cao nhất {period} là khoảng {max_rain}%.")
                    else:
                        # Weather data may be present but temporarily degraded.
                        # Never fall through to Destination Catalog for a weather question.
                        conditions=[str(d.get("condition")) for d in valid if d.get("condition") and d.get("condition") != "Chưa có dữ liệu"]
                        tmins=[value for d in valid if (value := planning_metric(d, "tmin")) is not None]
                        tmaxs=[value for d in valid if (value := planning_metric(d, "tmax")) is not None]
                        if conditions:
                            weather_lines.append(f"{place}: điều kiện {period} gồm {', '.join(dict.fromkeys(conditions[:4]))}.")
                        if tmins and tmaxs:
                            weather_lines.append(f"Nhiệt độ dự báo khoảng {min(tmins):.0f}–{max(tmaxs):.0f}°C trong các ngày có dữ liệu.")
                if weather_lines:
                    lines.extend(weather_lines)
                    lines.insert(0,"HDVIA đã dùng dữ liệu thời tiết của chính hành trình để trả lời:")
                    data_status = context_forecast_state(receipts, datetime.now(LOCAL))
                    incomplete = missing or any(day.get("forecast_status") != "AVAILABLE"
                                                for day in journey.get("weather_impact", []))
                    if data_status == "REFERENCE":
                        lines.append("Đây là dữ liệu trong hồ sơ. Kiểm tra bản dự báo hiện hành.")
                    elif incomplete:
                        data_status = "PARTIAL"
                    lines.extend(_journey_weather_details(q, journey.get("weather") or {}, data_status, today_vn))
                    confidence = "MEDIUM" if data_status in {"REFERENCE", "PARTIAL"} else "HIGH"
                    sources.append("Journey Intelligence / Weather")
                else:
                    names=", ".join(dict.fromkeys(p["name"] for p in places if p.get("name")))
                    lines.append(f"Hiện dữ liệu thời tiết{' tại '+names if names else ''} chưa đủ tin cậy để đưa ra kết luận. Không nên dùng thông tin mô tả chung về điểm đến thay thế cho dự báo thời tiết.")
                    confidence="LOW"; data_status="UNKNOWN"
                    sources.append("HDVIA Weather Data Boundary")
                if missing:
                    lines.append("Chưa có dự báo cho các điểm sau trong một hoặc nhiều ngày đi: " + ", ".join(missing) + ".")
            if primary in ("RISK","PLAN_B","ITINERARY","ROUTE"):
                if primary == "ITINERARY":
                    total_days=len(journey.get("days") or [])
                    places_all=[p.get("name") for p in journey.get("places") or [] if isinstance(p,dict) and p.get("name")]
                    lines.append(f"**Tổng quan hành trình:** {total_days} ngày/chặng, {len(places_all)} điểm.")
                    if places_all:
                        # A distinct place list loses return legs. Join consecutive
                        # daily stops, preserving a later return to the starting point.
                        ordered = []
                        for day in journey.get("days") or []:
                            for stop in day.get("places") or []:
                                if stop in places_all and (not ordered or stop != ordered[-1]):
                                    ordered.append(stop)
                        route = ordered if set(ordered) == set(places_all) else places_all
                        lines.append("**Lộ trình:** " + " → ".join(route) + ".")
                    for day in journey.get("days") or []:
                        proposals = day.get("proposed_visits") or []
                        names = [p["name"] for p in proposals if isinstance(p, dict) and p.get("name")]
                        if names:
                            lines.append(f"**Ngày {day['day']} – đề xuất cần xác nhận:** " + ", ".join(names) + ". " + str(day.get("proposed_schedule") or ""))
                    quality=journey.get("quality") or {}
                    score=quality.get("score")
                    if places_all and total_days and isinstance(score,(int,float)):
                        lines.append(f"**Mức độ hoàn thiện dữ liệu:** {score}/100 (không phải xác nhận tour khả thi).")
                    issues=[f.get("message") for f in (journey.get("validation") or []) if f.get("severity") in ("HIGH","MEDIUM") and f.get("message")]
                    if issues:
                        lines.append("Cần chú ý: " + " | ".join(issues[:3]))
                    recs=[r for r in (journey.get("recommendations") or []) if r]
                    if recs and places_all:
                        lines.append("Đề xuất: " + " | ".join(recs[:3]))
                elif journey.get("risks"):
                    lines.append("Các điểm cần chú ý: " + "; ".join(f"{r.get('place')}: {r.get('level')}" for r in journey["risks"][:4]) + ".")
                if primary in ("PLAN_B","RISK") and journey.get("plan_b"):
                    lines.append("HDVIA đã tạo phương án dự phòng theo ngày trong phần Dự phòng của kết quả phân tích.")
                if primary in ("RISK","PLAN_B","ROUTE") and journey.get("days"):
                    lines.append(f"Lịch trình hiện có {len(journey['days'])} ngày/chặng được nhận diện.")
                if lines:
                    state=journey.get("external_data_state") or "UNKNOWN"
                    confidence="HIGH" if state=="LIVE" and (journey.get("feasibility") or {}).get("status")=="PASS" else "MEDIUM"
                    data_status=state
                    sources.append("Journey Intelligence")

        if primary == "WEATHER" and not journey:
            names = ", ".join(dict.fromkeys(p["name"] for p in places if p.get("name")))
            fallback = f"Hiện chưa lấy được dữ liệu thời tiết trực tiếp đủ tin cậy cho {names or 'địa điểm này'}."
            if weather_target_date:
                fallback += " Ngày được hỏi: " + datetime.fromisoformat(weather_target_date).strftime("%d/%m/%Y") + "."
            # Direct weather questions must not degrade into a generic
            # "data unavailable" message when a resolved place has coordinates.
            try:
                live_weather = OPEN_API_ADAPTER.weather
                live_weather_lines = []
                live_weather_ok = False
                covered_weather = set()
                provider_states = set()
                incomplete = False
                from provider_budget import remaining
                for ordinal, place in enumerate(places):
                    left=remaining()
                    if left is not None and left<=0.05:
                        break
                    # One failed provider call must not discard other places.
                    try:
                        lat, lon = self._coordinates_for_place(place)
                        if lat is None or lon is None:
                            continue
                        payload = live_weather(float(lat), float(lon), days=FORECAST_DAYS)
                    except Exception:
                        continue
                    if not isinstance(payload, dict) or not payload.get("ok"):
                        continue
                    freshness = payload.get("freshness") or {}
                    if not isinstance(freshness, dict) or freshness.get("state") not in {"LIVE", "CACHE"}:
                        continue
                    data = payload.get("data") or {}
                    if not isinstance(data, dict):
                        continue
                    daily = data.get("daily") or {}
                    if not isinstance(daily, dict):
                        continue
                    today_vn = datetime.now(LOCAL).date().isoformat()
                    from weather_tour_analysis import daily_rows, describe_impact, focused_forecast_details
                    from answer_focus import operational_focus
                    weather_focuses = operational_focus(q, primary)
                    from historical_hazard_review import historical_context
                    all_rows=daily_rows(daily,today_vn)
                    analyzed=[r for r in all_rows if not weather_target_date or r["date"]==weather_target_date]
                    today_row=next((r for r in all_rows if r["date"]==today_vn),{})
                    today_bits=[]
                    if "tmin" in today_row and "tmax" in today_row:
                        today_bits.append(f"{today_row['tmin']:.0f}–{today_row['tmax']:.0f}°C")
                    if "rain" in today_row:
                        today_bits.append(f"khả năng mưa {today_row['rain']}%")
                    if "wind" in today_row:
                        today_bits.append(f"gió tối đa {today_row['wind']:.0f} km/h")
                    # Only use reviewed incidents linked to this exact entity.
                    # A single-date answer may use preceding forecast days,
                    # but must not compare a period ending after that date.
                    historical_rows=[r for r in all_rows if not weather_target_date or r["date"]<=weather_target_date]
                    history=historical_context(place,historical_rows,
                                               today=datetime.fromisoformat(today_vn).date(),
                                               ending_on=weather_target_date)
                    if weather_target_date:
                        if not analyzed:
                            continue
                        row=analyzed[0]
                        bits=[]
                        if "tmin" in row and "tmax" in row:
                            bits.append(f"{row['tmin']:.0f}–{row['tmax']:.0f}°C")
                        if "rain" in row:
                            bits.append(f"khả năng mưa {row['rain']}%")
                        if "wind" in row:
                            bits.append(f"gió tối đa {row['wind']:.0f} km/h")
                        if not bits:
                            continue
                        live_weather_ok=True
                        covered_weather.add(ordinal)
                        provider_states.add(freshness["state"])
                        incomplete |= not complete_planning_metrics(row)
                        display=datetime.fromisoformat(weather_target_date).strftime("%d/%m/%Y")
                        live_weather_lines.append(f"{place['name']} ngày {display}: "+", ".join(bits)+".")
                        live_weather_lines.extend(focused_forecast_details(analyzed, weather_focuses))
                        live_weather_lines.extend(describe_impact(analyzed))
                        if freshness["state"] == "CACHE":
                            live_weather_lines.append("Dự báo của " + place["name"] + " được lấy từ dữ liệu lưu tạm còn hiệu lực.")
                        live_weather_lines.extend(history["messages"])
                        sources.extend(history["sources"])
                        sources.append("Open-Meteo")
                        continue
                    if not today_bits:
                        continue
                    live_weather_ok = True
                    covered_weather.add(ordinal)
                    provider_states.add(freshness["state"])
                    incomplete |= len(all_rows) < FORECAST_DAYS or not all(complete_planning_metrics(row) for row in all_rows)
                    if today_bits:
                        live_weather_lines.append(f"{place['name']} hôm nay: " + ", ".join(today_bits) + ".")
                    valid_rain = [r["rain"] for r in all_rows if "rain" in r]
                    if valid_rain:
                        coverage="7 ngày tới" if len(valid_rain)==7 else f"{len(valid_rain)} ngày có dữ liệu mưa"
                        live_weather_lines.append(f"{coverage}: xác suất mưa cao nhất khoảng {max(valid_rain)}%.")
                    valid_wind = [r["wind"] for r in all_rows if "wind" in r]
                    if valid_wind:
                        live_weather_lines.append(f"Gió mạnh nhất dự báo khoảng {max(valid_wind):.0f} km/h.")
                    live_weather_lines.append(f"Cập nhật dự báo: {all_rows[0]['date']} → {all_rows[-1]['date']}.")
                    if len(all_rows)<FORECAST_DAYS:
                        live_weather_lines.append("Dữ liệu dự báo chưa đủ 7 ngày.")
                    live_weather_lines.extend(focused_forecast_details(analyzed, weather_focuses))
                    live_weather_lines.extend(describe_impact(analyzed))
                    if freshness["state"] == "CACHE":
                        live_weather_lines.append("Dự báo của " + place["name"] + " được lấy từ dữ liệu lưu tạm còn hiệu lực.")
                    live_weather_lines.extend(history["messages"])
                    sources.extend(history["sources"])
                    sources.append("Open-Meteo")
                if live_weather_ok and live_weather_lines:
                    lines.extend(live_weather_lines)
                    lines.append("Đây là dự báo thời tiết, không phải quan trắc thực địa; nếu đoàn sắp khởi hành, nên kiểm tra lại gần giờ đi.")
                    weather_missing = list(dict.fromkeys(p["name"] for i,p in enumerate(places)
                                                        if i not in covered_weather))
                    if weather_missing:
                        lines.append("Chưa có dự báo đủ tin cậy cho: " + ", ".join(weather_missing) + ".")
                    if weather_missing or incomplete:
                        confidence="MEDIUM"; data_status="PARTIAL"
                    else:
                        confidence="HIGH"; data_status="CACHE" if provider_states == {"CACHE"} else "LIVE"
                else:
                    weather_missing = list(dict.fromkeys(p["name"] for p in places))
                    lines.append(fallback)
                    confidence="LOW"; data_status="UNKNOWN"
                    sources.append("HDVIA Weather Data Boundary")
            except Exception:
                lines.append(fallback)
                confidence="LOW"; data_status="UNKNOWN"
                sources.append("HDVIA Weather Data Boundary")

        if primary == "WEATHER" and data_status in {"UNKNOWN", "PARTIAL", "REFERENCE"}:
            lines.extend(_weather_reference_steps(places, data_status))
        # Official alerts are independent of the weather-provider outcome.
        # Never infer absence of danger from an empty/stale bulletin snapshot.
        if primary == "WEATHER" and data_status == "UNKNOWN":
            lines.extend(_missing_weather_checks(q))
        if primary in {"WEATHER","RISK","SAFETY","PLAN_B"} and not journey and places:
            official_messages, alert_sources = _reviewed_weather_alerts(places, weather_target_date)
            sources.extend(alert_sources)
            if official_messages:
                lines[:0]=official_messages
            elif primary in {"RISK","SAFETY","PLAN_B"}:
                names=", ".join(p["name"] for p in places)
                lines.append(f"Tại {names}, HDVIA chưa xác nhận được phạm vi cảnh báo chính thức mới nhất. Không thể kết luận khu vực an toàn; bạn nên kiểm tra thông báo của cơ quan chức năng.")
            elif primary=="WEATHER" and lines:
                lines.append("HDVIA chưa xác nhận được bản tin cảnh báo thiên tai chính thức mới nhất cho khu vực; dự báo thông thường không thay thế bản tin cảnh báo.")
        if primary == "KNOWLEDGE_GAP":
            # A request for an official/authoritative source is a provenance
            # question, not a request to recycle ordinary destination prose.
            hits=search_knowledge(q, limit=6)
            if places:
                place_names={_norm(name) for p in places for name in (p.get("name"), (p.get("catalog") or {}).get("name")) if name}
                hits=[h for h in hits if _norm(h.get("destination")) in place_names]
            if hits and places:
                # Keep publisher identity and URLs in internal provenance only.
                lines.append(f"HDVIA có ghi nhận tài liệu liên quan đến {places[0]['name']}, nhưng chưa đủ căn cứ để xác nhận đây là nguồn chính thức.")
                lines.append("Khi cần sử dụng cho thuyết minh hoặc điều hành tour, chỉ nên khẳng định những dữ kiện đã được kiểm chứng độc lập.")
                confidence="MEDIUM"; data_status="UNKNOWN"
                sources.extend([h.get("source") or h.get("title") for h in hits if h.get("source") or h.get("title")][:6])
            elif places:
                lines.append(f"Hiện HDVIA chưa có đủ căn cứ để xác nhận nguồn chính thức cho nội dung về {places[0]['name']}.")
                lines.append("HDVIA không tự gắn nhãn chính thức khi chưa có bằng chứng phù hợp.")
                confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Source Registry")

        # A reviewed, in-date operational notice can answer a specific
        # request without treating snippets or old schedules as verified facts.
        # Candidate leads are retained in the research lane, not promoted.
        if primary=="CURRENT_EVENTS" and len(places)==1 and not journey and not lines:
            from reviewed_event_notices import answer_upcoming
            from tourism_temporal_policy import festival_request
            reviewed = answer_upcoming(q, places[0]) if festival_request(q, primary) == "ANNOUNCED_PROGRAMME" else None
            if reviewed:
                return {"ok":True,"engine":self.VERSION,"query":q,
                        "query_contract":self._query_contract(q,primary,places),
                        "intent":primary,"intents":intents,"places":places,
                        "predicted_questions":[],"routing":scope,
                        "knowledge_enrichment":None,"self_healing":None,**reviewed}
        # Additional tourism domains: keep the answer scoped and never substitute generic destination prose.
        if primary in ("ACCOMMODATION", "PRICE", "OPENING_HOURS", "ACCESSIBILITY", "ENTRY", "SERVICE", "TOURISM_MANAGEMENT", "CURRENT_EVENTS") and places and not lines:
            labels={
                "ACCOMMODATION":"dịch vụ lưu trú", "PRICE":"giá và chi phí", "OPENING_HOURS":"giờ mở cửa",
                "ACCESSIBILITY":"khả năng tiếp cận", "ENTRY":"giấy tờ và điều kiện nhập cảnh",
                "SERVICE":"dịch vụ du lịch", "TOURISM_MANAGEMENT":"quy định và điều kiện vận hành",
                "CURRENT_EVENTS":"sự kiện sắp tới"
            }
            if primary == "CURRENT_EVENTS":
                from tourism_temporal_policy import festival_request
                stage = festival_request(q, primary)
                if stage == "ACTUAL_OUTCOME":
                    labels[primary] = "hoạt động đã diễn ra"
                elif stage == "IN_PROGRESS":
                    labels[primary] = "hoạt động đang diễn ra"
            lines.append(f"Hiện HDVIA chưa có đủ dữ liệu đã kiểm chứng về {labels[primary]} tại {', '.join(p['name'] for p in places)}.")
            if primary=="PRICE":
                lines.append("Giá vé có thể thay đổi theo thời điểm, loại vé và chính sách của đơn vị khai thác. Bạn nên kiểm tra bảng giá đang có hiệu lực cho ngày tham quan.")
            elif primary=="OPENING_HOURS":
                lines.append("Giờ mở cửa có thể thay đổi theo mùa, ngày lễ và thông báo của đơn vị khai thác. Bạn nên kiểm tra cả giờ nhận khách cuối cùng của ngày tham quan.")
            elif primary=="SERVICE":
                from answer_focus import service_focus_guidance
                lines.extend(service_focus_guidance(q) or [
                    "Cần xác nhận địa chỉ, giá, giờ hoạt động và khả năng tiếp nhận trước khi giới thiệu dịch vụ."])
            elif primary=="CURRENT_EVENTS":
                if stage=="ACTUAL_OUTCOME":
                    lines.append("HDVIA cần báo cáo hoặc thông tin xác nhận sau sự kiện để biết hoạt động nào thực sự diễn ra, thay đổi hoặc bị hủy. Lịch dự kiến không xác nhận kết quả thực tế.")
                elif stage=="IN_PROGRESS":
                    lines.append("HDVIA cần thông báo cập nhật trong thời gian tổ chức để xác nhận hoạt động đang diễn ra; lịch dự kiến có thể thay đổi.")
                else:
                    lines.append("Ngày lệ, nghi lễ thường có và chương trình công bố từng năm là những thông tin riêng. HDVIA cần lịch đúng kỳ tổ chức để xác nhận kế hoạch; các hoạt động thực tế phải được kiểm chứng sau khi diễn ra.")
                    from reviewed_event_notices import upcoming_reference_leads, unresolved_schedule_messages, dated_official_plan
                    leads=upcoming_reference_leads(q,places[0]) if len(places)==1 else []
                    if leads:
                        lines.extend(unresolved_schedule_messages(leads[:3]))
                        # A dated, attributed official announcement is useful
                        # context even when latest operational status is unknown.
                        # It must never become a verified current schedule.
                        planned=dated_official_plan(q,places[0],leads)
                        if planned:
                            lines.extend(planned["messages"])
                            sources.extend(planned["sources"])
                        lines.append("HDVIA đã có đầu mối thông báo về "+", ".join(r["title"] for r in leads[:3])+
                                     "; chưa xác nhận được toàn bộ lịch mới nhất. Bạn nên kiểm tra thông báo của ban tổ chức trước khi lập tour.")
                        sources.extend(u for r in leads[:3] for u in r["source_urls"])
            else:
                lines.append("Không nên suy đoán giá, giờ mở cửa, quy định, dịch vụ hay lịch sự kiện khi chưa có nguồn phù hợp.")
            confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Domain Boundary")
        elif primary in ("ACCOMMODATION", "PRICE", "OPENING_HOURS", "ACCESSIBILITY", "ENTRY", "SERVICE", "TOURISM_MANAGEMENT", "CURRENT_EVENTS") and not lines:
            lines.append("Bạn vui lòng nêu tên điểm đến hoặc tỉnh/thành để HDVIA kiểm tra đúng dữ liệu về dịch vụ, quy định và tình trạng hoạt động.")
            confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Routing Boundary")

        # Additional tourism domains: use only curated fields or explicitly expose a knowledge boundary.
        if primary in ("ECONOMY","PEOPLE","TRANSPORT","FESTIVAL","SUSTAINABILITY") and places:
            labels = {
                "ECONOMY": "kinh tế địa phương",
                "PEOPLE": "nhân vật và cộng đồng",
                "TRANSPORT": "giao thông và vận tải",
                "FESTIVAL": "lễ hội và sự kiện",
                "SUSTAINABILITY": "du lịch bền vững",
            }
            pending_domain_boundary = [
                f"Hiện chưa có đủ dữ liệu đã kiểm chứng về {labels[primary]} tại {places[0]['name']}.",
                "HDVIA không suy đoán lịch tổ chức, số liệu hoặc thông tin xã hội khi chưa có nguồn phù hợp.",
            ]
        elif (not shared_knowledge_authority() and primary in ("RELIGION","NATURE","SHOPPING")
              and places and places[0].get("catalog")):
            d=places[0]["catalog"]
            detail=_knowledge_fact_for_domain({"catalog": d, "summary": d.get("overview", "")}, primary)
            if detail:
                lines.append(f"Thông tin theo chủ đề tại {places[0]['name']}: {detail}")
                confidence="MEDIUM"; data_status="REFERENCE"; sources.append("HDVIA Destination Catalog")

        display_names = {_norm(name): place["name"] for place in places
                         for name in (place.get("name"), (place.get("catalog") or {}).get("name")) if name}
        place_names = list(dict.fromkeys(name for place in places
                                        for name in (place.get("name"), (place.get("catalog") or {}).get("name")) if name))
        hits=search_knowledge(q, limit=12, intent=primary,
                              scope=(place_names,[p.get("entity_id") for p in places])) if places else []
        if places:
            # A globally ranked top-k list can omit locally available verified claims.
            # Supplement with exact-entity matches before filtering and synthesis.
            hits = exact_place_claims(place_names, entity_ids=[p.get("entity_id") for p in places]) + hits
            _seen_ids = set()
            _unique_hits = []
            for hit in hits:
                hit_id = str(hit.get("id") or hit.get("knowledge_id") or "")
                if hit_id and hit_id in _seen_ids:
                    continue
                if hit_id:
                    _seen_ids.add(hit_id)
                _unique_hits.append(hit)
            hits = _unique_hits
        if places and not shared_knowledge_authority():
            seen_hit_ids = {str(hit.get("id") or hit.get("knowledge_id") or "") for hit in hits if isinstance(hit, dict)}
            for name in place_names:
                for catalog_hit in catalog_entries(name):
                    hit_id = str(catalog_hit.get("id") or "")
                    if hit_id and hit_id not in seen_hit_ids:
                        hits.append(catalog_hit)
                        seen_hit_ids.add(hit_id)
        # Ledger claims require exact topic and validity matching in typed cognition.
        hits = [hit for hit in hits if hit.get("source_type") != "verified_knowledge"]
        if places:
            place_names={_norm(name) for name in place_names}
            place_ids={p.get("entity_id") for p in places if p.get("entity_id")}
            # Match evidence to the resolved entity itself. A parent city's prose
            # may mention a landmark in passing; that mention is not a landmark
            # knowledge record and must not answer the landmark query.
            def _hit_matches_resolved_place(hit):
                if hit.get("entity_id"):
                    return hit["entity_id"] in place_ids
                for field in ("destination", "place"):
                    if _norm(hit.get(field, "")) in place_names:
                        return True
                if hit.get("destination") or hit.get("place"):
                    return False
                title = _norm(hit.get("title", ""))
                return title in place_names
            hits=[h for h in hits if _hit_matches_resolved_place(h)]
        # Filter eligibility before deduplication: a reference-only copy
        # must never suppress an independently verified record.
        hits = [h for h in hits if self._source_class(h) in ("CURATED_CATALOG", "VERIFIED_SOURCE")]
        # Deduplicate only the actual topic-specific display fact.
        if hits:
            _seen_claims=set(); _deduped=[]
            for _h in hits:
                _raw_claim=_knowledge_fact_for_domain(_h, primary)
                # Do not erase accents, punctuation, or suffix qualifiers
                # when deciding whether two claims are exact duplicates.
                _claim_key = (_h.get("entity_id") or _norm(_h.get("destination")),
                              _h.get("domain") or _h.get("category"), " ".join(_raw_claim.split()))
                if _raw_claim and _claim_key in _seen_claims: continue
                if _raw_claim: _seen_claims.add(_claim_key)
                _deduped.append(_h)
            hits=_deduped
        # Only curated or explicitly verified knowledge may become visitor-facing prose.
        # Editorial references and discovery records remain evidence for internal review;
        # they are never copied, paraphrased mechanically, or translated directly into answers.
        verified = [h for h in hits if self._source_class(h) in ("CURATED_CATALOG", "VERIFIED_SOURCE")]
        reference = [h for h in hits if self._source_class(h) in ("EDITORIAL_REFERENCE", "DISCOVERY")]
        used_verified = []
        protected_answer_lines = set()
        # An open request for examples of historical people or milestones
        # can be answered by explicitly reviewed milestones, not generic
        # catalog prose. Specific dates, people, counts and causes stay strict.
        broad_history = (primary == "HISTORY" and len(places)==1 and
            _norm(q) in {
                _norm("Những nhân vật hoặc sự kiện lịch sử nào gắn với " + places[0]["name"]),
                _norm("Các sự kiện lịch sử tiêu biểu của " + places[0]["name"]),
                _norm("Các mốc lịch sử tiêu biểu của " + places[0]["name"]),
            })
        eligible = [] if registry_location_answer else verified
        if _requires_verified_detail(q, primary):
            eligible = [item for item in verified if broad_history
                        and item.get("source_type")=="curated_official_reference"
                        and item.get("domain")=="HISTORY"
                        and item.get("claim_scope")=="HISTORICAL_MILESTONE"
                        and item.get("source_urls")]
        # A narrow distinction question uses only exact source-bound examples
        # when available, not repetitive catalog overview. The completeness
        # guard below still applies.
        from answer_focus import reviewed_focus_examples
        focused_ids = set(reviewed_focus_examples(q, primary, places, eligible))
        if focused_ids:
            eligible = [item for item in eligible if item.get("id") in focused_ids]
        if eligible and primary not in ("WEATHER", "CURRENT_STATUS", "ROUTE", "RISK", "PLAN_B", "TOURIST_PROFILE", "KNOWLEDGE_GAP", "GENERAL_QA"):
            for item in eligible:
                line_start = len(lines)
                catalog = item.get("catalog") or {}
                if primary == "GUIDE_SCRIPT":
                    script = _compose_guide_script(
                        (catalog.get("name") or item.get("destination") or "điểm đến"),
                        catalog,
                        _knowledge_fact_for_domain(item, primary),
                    )
                    if not script:
                        continue
                    lines.extend(f"• {paragraph}" for paragraph in script)
                else:
                    detail = _knowledge_fact_for_domain(item, primary)
                    if not detail:
                        continue
                    domain_label = {
                        "HISTORY": "Lịch sử",
                        "GEOGRAPHY": "Địa lý và địa danh",
                        "CULTURE": "Văn hóa",
                        "FOOD": "Ẩm thực và đặc sản",
                        "ARCHITECTURE": "Kiến trúc và cảnh quan",
                        "PEOPLE": "Nhân vật và cộng đồng",
                        "RELIGION": "Tôn giáo và tín ngưỡng",
                        "RELATIONSHIPS": "Mối liên hệ",
                        "FESTIVAL": "Lễ hội và sự kiện",
                        "TOURISM": "Trải nghiệm và tham quan",
                        "DESTINATION": "Tổng quan điểm đến",
                    }.get(primary, "Thông tin theo chủ đề")
                    subject = str(item.get("destination") or catalog.get("name") or item.get("place") or "").strip()
                    subject = display_names.get(_norm(subject), subject)
                    title = str(item.get("title") or subject or "Thông tin đã kiểm chứng").strip()
                    if subject and _norm(subject) not in _norm(title):
                        title = f"{subject} – {title}"
                    if item.get("id") in focused_ids:
                        lines.append(detail)
                    else:
                        lines.append(f"• {domain_label} – {title}: {detail}")
                    if catalog.get("highlights") and primary in ("DESTINATION", "TOURISM"):
                        label = "Trải nghiệm và tham quan tiêu biểu" if primary == "TOURISM" else "Điểm nổi bật"
                        lines.append("  " + label + ": " + ", ".join(catalog["highlights"][:5]) + ".")
                protected_answer_lines.update(str(line).strip() for line in lines[line_start:])
                used_verified.append(item)
                src = item.get("source") or item.get("title", "Kho tri thức")
                sources.append(src)
            if used_verified:
                confidence = "HIGH" if any(self._source_class(item) == "CURATED_CATALOG" for item in used_verified) else ("MEDIUM" if len(used_verified) >= 2 else "LOW")
                data_status = "VERIFIED" if all(_published_source_urls(item) for item in used_verified) else "REFERENCE"

        if pending_domain_boundary and not used_verified:
            lines.extend(pending_domain_boundary)
            confidence="LOW"; data_status="UNKNOWN"; sources.append("HDVIA Knowledge Boundary")

        # Collect reference material for later review only. The current
        # answer status must be determined by the evidence actually rendered.
        auto_heal = os.environ.get("HDVIA_AUTO_KNOWLEDGE_ENRICH", "1").strip().lower() in {"1", "true", "yes", "on"}
        self_heal = None
        if (allow_inline_research and auto_heal and places and primary in ("HISTORY", "CULTURE", "FOOD", "GUIDE_SCRIPT", "DESTINATION", "GENERAL_QA", "NATURE", "PEOPLE", "ECONOMY", "FESTIVAL", "SHOPPING", "RELIGION", "ARCHITECTURE", "RELATIONSHIPS") and not _requires_verified_detail(q, primary)
                and not _can_skip_inline_reference_research(q, primary, places, used_verified, data_status)):
            try:
                target_place = places[0].get("name") or ""
                self_heal = KnowledgeSelfHealingEngine().ensure(target_place, question=q, domain=primary)
                if self_heal.get("ok"):
                    # Newly acquired material is quarantined as internal reference evidence.
                    # It can inform a later reviewed knowledge update, never this live answer.
                    sources.append("HDVIA Internal Reference Review")
            except Exception:
                self_heal = None

        coverage_gaps = []
        if weather_missing:
            coverage_gaps.append("dự báo còn thiếu: " + ", ".join(weather_missing))
        if used_verified and len(places) > 1 and primary in {"HISTORY", "CULTURE", "FOOD", "ARCHITECTURE", "PEOPLE", "RELIGION", "NATURE", "FESTIVAL", "DESTINATION", "TOURISM", "GUIDE_SCRIPT"}:
            missing_places = _uncovered_subjects(places, used_verified)
            if missing_places:
                for missing_place in missing_places:
                    lines.extend(_missing_subject_lines(missing_place, primary, q))
                coverage_gaps.append("dữ kiện theo chủ đề cho các địa điểm còn thiếu")
                data_status, confidence = "PARTIAL", "MEDIUM"
        if not lines and places and primary in ("HISTORY", "CULTURE", "FOOD", "GUIDE_SCRIPT", "DESTINATION", "GENERAL_QA") and not _requires_verified_detail(q, primary):
            background, background_status = _catalog_background_lines(places, primary, q)
            if background:
                lines.extend(background)
                confidence="MEDIUM"; data_status=background_status; sources.append("HDVIA Destination Catalog")
                if background_status == "PARTIAL":
                    coverage_gaps.append("dữ kiện theo chủ đề cho các địa điểm còn thiếu")

        if not lines and places and primary in ("ARCHITECTURE", "MEDIA", "RELATIONSHIPS", "CURRENT_STATUS", "RISK"):
            labels = {
                "ARCHITECTURE": "kiến trúc",
                "MEDIA": "hình ảnh và tư liệu truyền thông",
                "RELATIONSHIPS": "mối liên hệ giữa địa điểm, nhân vật và sự kiện",
                "CURRENT_STATUS": "tình trạng hôm nay" if _has_term(q, "hôm nay") else "tình trạng và thay đổi mới nhất",
                "RISK": "cảnh báo và rủi ro hiện tại",
            }
            place_names_text = ", ".join(dict.fromkeys(p.get("name") or "địa điểm này" for p in places))
            if primary == "MEDIA":
                use_images, needs_video = _stored_image_request(_norm(q))
                if not use_images and needs_video:
                    labels[primary] = "video"
            lines.append(f"Hiện HDVIA chưa có đủ bằng chứng chuyên đề đã kiểm chứng về {labels[primary]} của {place_names_text}.")
            lines.append("Hệ thống không dùng mô tả điểm đến hoặc nội dung của chủ đề khác để thay thế dữ liệu còn thiếu.")
            confidence = "LOW"
            data_status = "UNKNOWN"
            if primary=="CURRENT_STATUS" and len(places)==1:
                from reviewed_operational_changes import recent_change_references
                for row in recent_change_references(q,places[0].get("entity_id")):
                    lines.append(row["user_note"])
                    sources.extend(row["source_urls"])
            sources.append("HDVIA Domain Evidence Boundary")

        if not lines:
            if places:
                for p in places:
                    lines.extend(_missing_subject_lines(p, primary, q))
                confidence="LOW"
                data_status="UNKNOWN"
                sources.append("HDVIA Coverage Registry")
            else:
                lines.append("Hiện chưa có đủ dữ liệu đáng tin cậy để trả lời trực tiếp. Bạn có thể thêm tên địa điểm, thời gian hoặc tình huống cụ thể để câu trả lời chính xác hơn.")
                confidence="LOW"
                data_status="UNKNOWN"

        enrichment = None
        if (allow_inline_research and self.external_enricher and os.environ.get("HDVIA_AI_AUTO_ENRICH", "0") == "1"
                and primary not in ("WEATHER", "CURRENT_STATUS", "ROUTE", "RISK", "PLAN_B", "ITINERARY")
                and (not lines or confidence == "LOW" or data_status == "UNKNOWN")):
            try:
                place = " – ".join(p.get("name", "") for p in places[:3])
                enrichment = self.external_enricher(question=q, place=place, domain=primary)
                if enrichment and enrichment.get("ok"):
                    candidate = enrichment.get("candidate") or {}
                    if str(candidate.get("content") or "").strip():
                        # Candidate metadata remains internal; no workflow narration in the answer.
                        sources.append("HDVIA AI Connect – Candidate")
                        data_status = "CANDIDATE"
                        confidence = "MEDIUM"
            except Exception:
                enrichment = None

        knowledge_evidence = []
        for item in used_verified:
            catalog = item.get("catalog") or {}
            fact = _knowledge_fact_for_domain(item, primary)
            if fact:
                urls = _published_source_urls(item)
                knowledge_evidence.append({
                    "subject": display_names.get(_norm(item.get("destination")), item.get("destination") or ""),
                    "claim_key": primary,
                    **_legacy_evidence_identity(item, fact, urls),
                    "source": item.get("source") or item.get("title") or "UNKNOWN",
                    "status": "VERIFIED" if urls else "REFERENCE",
                    "source_urls": urls,
                    "fact": str(fact)[:1200],
                    "updated_at": item.get("updated_at"),
                    "published_at": item.get("published_at"),
                    "valid_from": item.get("valid_from"),
                    "valid_to": item.get("valid_to"),
                    "confidence": "HIGH" if self._source_class(item) == "CURATED_CATALOG" else "MEDIUM",
                })
        # A topical summary is useful background, but not a causal explanation.
        # Preserve the existing exact reviewed explanation routes and evidence;
        # on the legacy path be explicit about the missing explanatory link.
        from answer_focus import explicit_causal_request, CAUSAL_GAP, CAUSAL_BACKGROUND_NOTICE
        if (used_verified or knowledge_evidence) and explicit_causal_request(q,primary):
            lines.insert(0,CAUSAL_BACKGROUND_NOTICE)
            coverage_gaps.append(CAUSAL_GAP)
            if data_status in {"VERIFIED", "REFERENCE"}:
                data_status="PARTIAL"
            confidence="MEDIUM"
        if registry_missing and primary == "ADMIN":
            # Later legacy hits cannot certify a missing administrative subject.
            coverage_gaps.append("hồ sơ hành chính còn thiếu: " + ", ".join(registry_missing))
            if data_status in {"VERIFIED", "REFERENCE"}:
                data_status, confidence = "PARTIAL", "MEDIUM"
        detail_gaps = _legacy_detail_gaps(q, primary)
        from answer_focus import explicit_focus_gap, focus_gap_notice, reviewed_focus_examples
        focus_gap = explicit_focus_gap(q, primary)
        if focus_gap:
            coverage_gaps.append(focus_gap)
            examples = reviewed_focus_examples(q, primary, places, used_verified)
            if examples:
                lines.append("Các ví dụ đã nêu giúp phân biệt một số chi tiết cụ thể. Tuy nhiên, chưa đủ căn cứ để xác định đầy đủ những điểm khách thường hiểu nhầm hoặc cần giải thích thêm.")
            elif used_verified or knowledge_evidence:
                lines.append(focus_gap_notice(focus_gap))
            else:
                lines.append("Chưa đủ căn cứ để giải thích cụ thể " + focus_gap + ".")
            if data_status in {"VERIFIED", "REFERENCE"}:
                data_status, confidence = "PARTIAL", "MEDIUM"
        if detail_gaps:
            # Preserve the relevant background, but never certify a generic
            # dish list or historical summary as a complete specialist answer.
            lines.append("Chưa có đủ dữ kiện chuyên sâu để trình bày " + "; ".join(detail_gaps) + ".")
            if data_status not in {"UNKNOWN", "CANDIDATE"}:
                data_status = "PARTIAL"
                confidence = "MEDIUM"
        if (data_status == "VERIFIED" and not knowledge_evidence
                and (registry_sources or (primary == "GENERAL_QA" and concept_key in concept_answers))):
            data_status = "REFERENCE"
        # The structured response keeps internal metadata for QA/audit.
        # Only the cleaned answer is rendered to the user.
        lines = _clean_user_answer(lines, protected_lines=protected_answer_lines)
        if not lines:
            name = places[0].get("name") if places else None
            lines = [f"Chưa có đủ dữ kiện đã kiểm chứng để trả lời về {name}." if name
                     else "Chưa có đủ dữ kiện đã kiểm chứng để trả lời câu hỏi này."]
            confidence, data_status, knowledge_evidence = "LOW", "UNKNOWN", []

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
            "sources": list(dict.fromkeys(sources)),
            "knowledge_evidence": knowledge_evidence,
            "answer_scope_gaps": list(dict.fromkeys(coverage_gaps + detail_gaps)),
            "cognition_route_diagnostics":{"state":"TYPED_READ_FAILED_LEGACY_FALLBACK" if cognition_fallback
                                           else "LEGACY_OR_SPECIALIST_RESPONSE",
                                           "new_path_verified":False},
            "predicted_questions": self.predict_questions(q, intents, places),
            "routing": scope,
            "knowledge_enrichment": enrichment,
            "self_healing": self_heal,
            "coverage": {"categories": CATEGORIES, "recognized_place_count": len(places),

                         "knowledge_mode": "verified-first; editorial reference is labeled and unknown facts are surfaced instead of invented",
                         "retrieval": "intent-aware multi-signal ranking",
                         "point_intelligence": "enabled"},
        }
