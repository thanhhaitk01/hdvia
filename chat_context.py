"""Bounded, signed, account-scoped chat context and evidence-aware suggestions.

No provider calls or database schema changes. Tokens carry only resolved subject
names, intent and a scoped itinerary reference, not conversation transcripts.
An independent browser conversation starts without a token.
"""
import re
import unicodedata
from itsdangerous import URLSafeTimedSerializer, BadData

SALT = "hdvia-chat-context-v1"
MAX_AGE = 3600
FACETS = {"HISTORY": "lịch sử", "CULTURE": "văn hóa", "FOOD": "ẩm thực",
          "GUIDE_SCRIPT": "thuyết minh", "ARCHITECTURE": "kiến trúc",
          "NATURE": "thiên nhiên", "RELIGION": "tín ngưỡng"}
GAPS = ("chưa có đủ", "chưa đủ thông tin", "thiếu dữ liệu", "chưa có dữ liệu",
        "chưa xác định được", "không đủ bằng chứng")
REF = re.compile(r"\b(?:nơi này|điểm này|địa điểm này|điểm đến này|chỗ này|nơi đó|địa phương này|nó|ở đó|tại đó|món này|người này|ông ấy|bà ấy)\b", re.I)
FOLLOW = re.compile(r"^(?:còn\s+)?(?:lịch sử|văn hóa|ẩm thực|kiến trúc|thời tiết|địa lý|tín ngưỡng|giá vé|giờ mở cửa|đặc sản|thuyết minh)(?:\s+(?:thì sao|thế nào|ra sao|có gì|như thế nào|đi))?[?.!]*$", re.I)
REWRITE = re.compile(r"^(?:hãy\s+|cho tôi\s+)?(?:viết|chuyển|tóm tắt|rút gọn|mở rộng|bổ sung|điều chỉnh|làm lại)\s+(?:thành|lại|bài này|bài thuyết minh|nội dung này|phiên bản|chi tiết hơn|ngắn hơn|dài hơn)\b", re.I)
DAY = re.compile(r"\bngày\s+([1-9]\d?)\b", re.I)
CHANGE = re.compile(r"\b(?:thêm|bỏ|xóa|chuyển|đổi)\b", re.I)
TOUR_REF = re.compile(r"\b(?:lịch trình này|hành trình này|tour này|chặng này|ngày\s+[1-9]\d?)\b", re.I)
HISTORY_REF = re.compile(r"\b(?:hình thành|ra đời|xây dựng)\s+(?:từ|vào)?\s*(?:bao giờ|khi nào|năm nào)\b", re.I)

def norm(value):
    return " ".join(unicodedata.normalize("NFC", str(value or "")).casefold().split())

def subject_names(result):
    names = []
    for row in result.get("places") or []:
        if isinstance(row, dict):
            name = " ".join(str(row.get("name") or "").split())[:160]
            if name and name not in names:
                names.append(name)
    return names[:4]

def _codec(secret):
    return URLSafeTimedSerializer(secret, salt=SALT)

def read_context(secret, token, uid, session_version):
    if not isinstance(token, str) or not token or len(token) > 4096:
        return {}
    try:
        value = _codec(secret).loads(token, max_age=MAX_AGE)
        if (not isinstance(value, dict) or value.get("uid") != str(uid)
                or value.get("sv") != str(session_version)):
            return {}
        return value
    except (BadData, TypeError, ValueError):
        return {}

def issue_context(secret, uid, session_version, result, journey_id=None):
    value = {"uid": str(uid), "sv": str(session_version),
             "subjects": subject_names(result),
             "intent": str(result.get("intent") or "")[:40],
             "journey_id": int(journey_id) if journey_id and result.get("days") and result.get("intent") in
                 {"ITINERARY", "ROUTE", "PLAN_B", "RISK"} else None}
    return _codec(secret).dumps(value)

def contextualize(message, context, explicit_subject=False):
    """Return (effective query, use scoped itinerary, clarification).

    Only explicit anaphora or tightly bounded follow-up phrases inherit context.
    Unknown/new named subjects are not silently replaced by earlier subjects.
    """
    q = message.strip()
    if not context:
        if REF.search(q) or TOUR_REF.search(q):
            return q, False, "Bạn đang muốn hỏi về địa điểm hoặc hành trình nào?"
        return q, False, ""
    names = context.get("subjects") or []
    if context.get("journey_id") and TOUR_REF.search(q):
        if DAY.search(q) and CHANGE.search(q):
            return q, True, ""
        if not explicit_subject:
            return q, True, ""
    if explicit_subject:
        return q, False, ""
    ref = REF.search(q)
    follow = bool(ref or FOLLOW.fullmatch(q) or REWRITE.search(q))
    if not follow:
        return q, False, ""
    if len(names) != 1:
        return q, False, "Bạn muốn hỏi tiếp về " + (" hay ".join(names) if names else "đối tượng nào") + "?"
    name = names[0]
    if ref:
        q = REF.sub(lambda _: name, q)
    elif REWRITE.search(q):
        facet = FACETS.get(context.get("intent"), "")
        q += " về " + (facet + " của " if facet and facet != "thuyết minh" else "") + name
    else:
        q += " về " + name
    if HISTORY_REF.search(q) and "lịch sử" not in norm(q):
        q = "Lịch sử: " + q
    return q, False, ""

def relevant_suggestions(result, query):
    """Generate specific next actions from the answer's actual available data.

    Suppress suggestions on unknown/candidate answers or incomplete evidence.
    Never populate a generic destination/weather fallback for unrelated topics.
    """
    answer = str(result.get("answer") or "")
    status = str(result.get("data_status") or "").upper()
    if not answer.strip() or status in {"UNKNOWN", "CANDIDATE", "UNVERIFIED"} or any(g in norm(answer) for g in GAPS):
        return []
    names = subject_names(result)
    intent = result.get("intent")
    out = []
    if result.get("days") and intent in {"ITINERARY", "ROUTE", "PLAN_B", "RISK"}:
        if result.get("weather"):
            out.append("Phân tích thời tiết của lịch trình này")
        if result.get("plan_b"):
            out.append("Giải thích phương án dự phòng của hành trình này")
        if result.get("risks"):
            out.append("Cảnh báo rủi ro của hành trình này ảnh hưởng ngày nào?")
    elif len(names) == 1:
        name = names[0]
        # Propose a different supported facet only if the actual response
        # evidence has that facet, or the visible matched destination has it.
        fields = set()
        for row in result.get("destination_context") or []:
            if isinstance(row, dict) and norm(row.get("name")) == norm(name):
                for key, facet in (("history", "HISTORY"), ("culture", "CULTURE"),
                                   ("food", "FOOD"), ("overview", "DESTINATION")):
                    val = row.get(key)
                    if isinstance(val, str) and val.strip() and not any(g in norm(val) for g in GAPS):
                        fields.add(facet)
        for row in result.get("knowledge_evidence") or []:
            if isinstance(row, dict) and norm(row.get("subject")) == norm(name) and row.get("fact"):
                fields.add(str(row.get("claim_key") or "").upper())
        if intent == "HISTORY" and "HISTORY" in fields:
            out.append(f"Viết bài thuyết minh về lịch sử của {name}")
        elif intent == "GUIDE_SCRIPT" and "HISTORY" in fields:
            out.append(f"Bổ sung bối cảnh lịch sử của {name}")
        for facet in ("HISTORY", "CULTURE", "FOOD"):
            if facet in fields and facet != intent:
                out.append(f"Tìm hiểu {FACETS[facet]} của {name}")
    return [s for s in dict.fromkeys(out) if norm(s) != norm(query)][:3]
