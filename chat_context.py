"""Bounded, signed, account-scoped chat context and evidence-aware suggestions.

No provider calls or database schema changes. Tokens carry only resolved subject
names, intent and a scoped itinerary reference, not conversation transcripts.
An independent browser conversation starts without a token.
"""
import re
import unicodedata
from itsdangerous import URLSafeTimedSerializer, BadData
from journey_operations import ORDINAL_DAY_NUMBER, tour_date_label

SALT = "hdvia-chat-context-v1"
MAX_AGE = 3600
FACETS = {"HISTORY": "lịch sử", "CULTURE": "văn hóa", "FOOD": "ẩm thực",
          "GUIDE_SCRIPT": "thuyết minh", "ARCHITECTURE": "kiến trúc",
          "NATURE": "thiên nhiên", "RELIGION": "tín ngưỡng"}
GAPS = ("chưa có đủ", "chưa đủ thông tin", "thiếu dữ liệu", "chưa có dữ liệu",
        "chưa xác định được", "không đủ bằng chứng")
REF = re.compile(r"\b(?:nơi này|điểm này|địa điểm này|điểm đến này|chỗ này|nơi đó|nơi ấy|cây cầu ấy|cây cầu đó|địa phương này|địa điểm đó|địa danh này|địa danh đó|nó|ở đó|tại đó|món này|món đó|người này|người đó|nhân vật này|nhân vật đó|ông ấy|bà ấy)\b", re.I)
# Closed vocabulary: only complete, short facet requests inherit a prior subject.
# Keep named entities and arbitrary sentences outside this matcher.
_FOLLOW_FACET = r"(?:lịch sử|văn hóa|ẩm thực|kiến trúc|thời tiết|địa lý|tín ngưỡng|giá vé|giờ mở cửa|đặc sản|thuyết minh|truyền thuyết|giai thoại|lễ hội|dân tộc|dân số|phong tục|nguồn gốc|nguyên liệu|cách chế biến|cách nấu|cách làm|thành phần|đặc trưng|ăn kèm|ăn cùng|hương vị|làng nghề|nghề truyền thống|sự nghiệp|tiểu sử|cuộc đời|đóng góp|di tích liên quan)"
_FOLLOW_PATTERN = (r"^(?:(?:(?:vậy|thế)\s+)?còn\s+(?:về\s+)?|cho hỏi thêm về |"
                   r"(?:cho (?:tôi|mình) (?:biết|hỏi)|kể (?:cho|giúp) (?:tôi|mình)) (?:thêm )?về )?"
                   + _FOLLOW_FACET + r"(?:\s+và\s+" + _FOLLOW_FACET + r")?(?:\s+(?:thì sao|thế nào|ra sao|có gì|như thế nào|đi|gì|là gì|gồm những gì|có những gì))?[?.!]*$")

_LIFE_QUESTION = r"(?:sinh|mất|qua đời|sinh và mất) (?:vào )?(?:năm nào|khi nào)[?.!]*"
_PERSON_FOLLOW = re.compile(r"(?:ông|bà) (" + _LIFE_QUESTION + r")")
_NAMED_PERSON = re.compile(
    r"(?:vua |hoàng đế )?([^\W\d_]+(?: [^\W\d_]+){1,5}) là ai(?:,| và|, và) "
    r"(?:ông|bà) ấy " + _LIFE_QUESTION
)


def _local_reference(query):
    """Resolve a pronoun only when its antecedent is fully named in this turn."""
    # A named archipelago anchors the second clause in this same turn.
    # Pass the original wording to the entity and evidence checks downstream.
    group = re.fullmatch(
        r"quần đảo ([^\W\d_]+(?: [^\W\d_]+){0,5}) thuộc (?:thành phố|tỉnh) nào "
        r"và đảo nào lớn nhất (?:ở|tại) đó[?]?",
        " ".join(unicodedata.normalize("NFC", query).casefold().split()))
    if group and group[1] not in {"này", "đó", "ấy", "kia", "nào"} and not REF.search(group[1]):
        return True
    from guide_vietnam import compound_site
    if compound_site(query):
        return True
    person = _NAMED_PERSON.fullmatch(norm(query))
    if not person:
        return False
    from knowledge_recognition import recognize
    rec = recognize(query)
    rows = rec["entities"]
    return (len(rows) == 1 and not rec["ambiguities"] and not rec["unresolved_specific"]
            and rows[0]["entity_type"] == "PERSON" and norm(rows[0]["name"]) == person[1]
            and rows[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION")

def _optional_accent(match):
    """Each grammar word can be written with its exact spelling or unaccented."""
    word = match.group()
    plain = "".join(char for char in unicodedata.normalize("NFD", word)
                    if not unicodedata.combining(char)).replace("đ", "d")
    return word if word == plain else f"(?:{word}|{plain})"


FOLLOW = re.compile(re.sub(r"[^\W\d_]+", _optional_accent, _FOLLOW_PATTERN), re.I)

_HISTORY_FOLLOW = re.compile(r"^(?:được\s+)?(?:hình thành|ra đời|xây dựng)\s+(?:(?:từ|vào)\s+)?(?:bao giờ|khi nào|năm nào)[?.!]*$", re.I)
REWRITE = re.compile(r"^(?:hãy\s+|cho tôi\s+)?(?:viết|chuyển|tóm tắt|rút gọn|mở rộng|bổ sung|điều chỉnh|làm lại)\s+(?:thành|lại|bài này|bài thuyết minh|nội dung này|phiên bản|chi tiết hơn|ngắn hơn|dài hơn)\b", re.I)
DAY = re.compile(r"\bngày\s+" + ORDINAL_DAY_NUMBER, re.I)
CHANGE = re.compile(r"\b(?:thêm|bỏ|xóa|chuyển|đổi)\b", re.I)
TOUR_REF = re.compile(r"\b(?:lịch trình này|hành trình này|tour này|chặng này|trong hành trình)\b|" + DAY.pattern, re.I)
HISTORY_REF = re.compile(r"\b(?:hình thành|ra đời|xây dựng)\s+(?:từ|vào)?\s*(?:bao giờ|khi nào|năm nào)\b", re.I)
DAY_PLACE = re.compile(r"\bngày\s+" + ORDINAL_DAY_NUMBER + r"\s+(?:ở|tại)\s+(.+?)(?=\s+(?:và\s+ngày|có mưa|mưa|thời tiết|gió|bão|nếu|khi|thì|có gì|làm gì)\b|[?!.,;/]|$)", re.I)

def norm(value):
    return " ".join(unicodedata.normalize("NFC", str(value or "")).casefold().split())

def subject_names(result):
    names = []
    for row in result.get("subjects") or result.get("places") or []:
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

def issue_departure_proposal(secret, uid, session_version, journey_id, departure):
    return URLSafeTimedSerializer(secret, salt="hdvia-departure-proposal-v1").dumps({
        "uid": str(uid), "sv": str(session_version), "journey_id": journey_id, "departure": departure,
    })


def valid_departure_proposal(secret, token, uid, session_version, journey_id, departure):
    if not isinstance(token, str) or not token or len(token) > 1024 or not journey_id or not departure:
        return False
    try:
        return URLSafeTimedSerializer(secret, salt="hdvia-departure-proposal-v1").loads(
            token, max_age=MAX_AGE,
        ) == {"uid": str(uid), "sv": str(session_version), "journey_id": journey_id, "departure": departure}
    except (BadData, TypeError, ValueError):
        return False


# Closed language, delivery and topic vocabulary for a single-subject
# revision. A token never stores a generated script, user text or claims.
_GUIDE_TOPICS={"topic:09":"lịch sử","topic:18":"văn hóa","topic:27":"kiến trúc",
               "topic:25":"làng nghề","topic:26":"ẩm thực","topic:20":"tín ngưỡng"}
_GUIDE_MODES={"ON_COACH":"trên xe","ON_SITE":"tại điểm","ON_ROUTE":"theo tuyến","GENERAL":""}
_GUIDE_AUDIENCES={"GENERAL":"","STUDENTS":"học sinh","FAMILY":"gia đình",
                  "SPECIALIST":"chuyên gia","INTERNATIONAL":"khách quốc tế","SENIOR":"khách lớn tuổi"}
_GUIDE_STYLES={"STORY":"","ACADEMIC":"học thuật","DISCOVERY":"tương tác",
               "HUMOR":"hài hước","INSPIRATION":"truyền cảm hứng"}
_GUIDE_LANGUAGES={"vi":"Việt","en":"Anh","fr":"Pháp","de":"Đức","ja":"Nhật","ko":"Hàn","zh":"Trung"}
_GUIDE_EDIT=re.compile(r"^(?:hãy\s+)?(?:viết lại|rút gọn|đổi sang|chuyển sang|điều chỉnh)\s*(?:bài thuyết minh\s*)?(?:còn\s+|thành\s+)?(?P<change>\d{1,5}\s+(?:phút|giây)|trên xe|tại điểm|theo tuyến|cho (?:học sinh|gia đình|chuyên gia|khách quốc tế|khách lớn tuổi)|bằng tiếng (?:việt|anh|pháp|đức|nhật|hàn|trung)|theo phong cách (?:học thuật|tương tác|hài hước|truyền cảm hứng))[?.!]*$",re.I)

def _guide_context(result,refs):
    cognition=result.get("cognition") or {}
    report=cognition.get("guide_quality") or {}
    if (result.get("intent")!="GUIDE_SCRIPT" or cognition.get("action")!="GUIDE_SCRIPT"
            or len(refs)!=1 or cognition.get("excluded_topics")
            or cognition.get("requested_year") or cognition.get("time_scope_unresolved")):
        return None
    topics=cognition.get("topics")
    if not isinstance(topics,list) or not 1<=len(topics)<=6 or not all(
            isinstance(x,str) and x in _GUIDE_TOPICS for x in topics):
        return None
    delivery=report.get("delivery_request") or {}
    if any(delivery.get(k)=="REVIEW_REQUIRED" for k in
           ("duration_state","language_state","audience_state","style_state")):
        return None
    minutes=cognition.get("duration_minutes")
    seconds=delivery.get("duration_seconds")
    mode,audience,style=report.get("mode"),report.get("audience"),report.get("style")
    languages=delivery.get("output_languages") or []
    form=report.get("format")
    if (mode not in _GUIDE_MODES or audience not in _GUIDE_AUDIENCES or style not in _GUIDE_STYLES
            or form not in {"ARTICLE","SPOKEN"} or
            (minutes is not None and (type(minutes) is not int or not 1<=minutes<=180))
            or not isinstance(languages,list) or len(languages)>1
            or any(not isinstance(x,str) or x not in _GUIDE_LANGUAGES for x in languages)):
        return None
    # The typed coverage must refer to exactly the same identity and topics.
    coverage=cognition.get("coverage")
    if not isinstance(coverage,list) or not coverage or any(
            not isinstance(r,dict) or r.get("entity_id")!=refs[0]["entity_id"] for r in coverage):
        return None
    if {r.get("topic_id") for r in coverage}!=set(topics):
        return None
    return {"topics":list(dict.fromkeys(topics)),"mode":mode,"audience":audience,
            "style":style,"minutes":minutes,"languages":languages,"format":form,
            **({"seconds":seconds} if seconds is not None else {})}

def _guide_revision(message,context):
    match=_GUIDE_EDIT.fullmatch(norm(message))
    if not match:
        return None
    prior=context.get("guide_scope")
    refs=context.get("subject_refs") or []
    if not isinstance(prior,dict) or len(refs)!=1 or context.get("intent")!="GUIDE_SCRIPT":
        return "",False,"Bạn hãy nêu lại địa điểm và chủ đề của bài thuyết minh cần chỉnh sửa."
    ref=refs[0]
    # Re-resolve the exact signed identity; do not reuse old factual text.
    from knowledge_recognition import recognize
    rec=recognize(ref["name"])
    entities=rec.get("entities") or []
    if (rec.get("ambiguities") or rec.get("unresolved_specific") or len(entities)!=1
            or entities[0].get("entity_id")!=ref["entity_id"]):
        return "",False,"Cần xác nhận lại địa điểm của bài thuyết minh."
    from guide_structure import guide_request_profile
    change=match.group("change")
    profile=guide_request_profile(change)
    scope=dict(prior)
    if profile["duration_state"]=="REVIEW_REQUIRED":
        return "",False,"Bạn hãy chọn thời lượng từ 1 đến 180 phút hoặc từ 1 đến 10.800 giây."
    if profile["duration_state"]=="EXPLICIT":
        scope["minutes"]=profile["duration_minutes"]
        scope["seconds"]=profile.get("duration_seconds")
    elif profile["output_languages"]:
        scope["languages"]=profile["output_languages"]
    elif profile["audience_candidates"]:
        scope["audience"]=profile["guide_audience"]
    elif profile["style_candidates"]:
        scope["style"]=profile["guide_style"]
    elif change in {"trên xe","tại điểm","theo tuyến"}:
        scope["mode"]={value:key for key,value in _GUIDE_MODES.items()}[change]
    else:
        return "",False,"Bạn hãy nêu rõ yêu cầu chỉnh sửa bài thuyết minh."
    parts=["Bài viết thuyết minh" if scope["format"]=="ARTICLE" else "Thuyết minh",
           _GUIDE_MODES[scope["mode"]],"về "+" và ".join(_GUIDE_TOPICS[x] for x in scope["topics"]),
           ref["name"]]
    if scope.get("seconds"):
        parts.append(str(scope["seconds"])+" giây")
    elif scope["minutes"]:
        parts.append(str(scope["minutes"])+" phút")
    if _GUIDE_AUDIENCES[scope["audience"]]:
        parts.append("cho "+_GUIDE_AUDIENCES[scope["audience"]])
    if _GUIDE_STYLES[scope["style"]]:
        parts.append("theo phong cách "+_GUIDE_STYLES[scope["style"]])
    if scope["languages"]:
        parts.append("bằng tiếng "+_GUIDE_LANGUAGES[scope["languages"][0]])
    effective=" ".join(x for x in parts if x)
    return effective,False,""

def issue_context(secret, uid, session_version, result, journey_id=None, *, retained_journey_id=None, message=""):
    # Even if an introduction is unavailable, a uniquely named landmark can
    # be carried into a fresh facet lookup. Only the signed context gets the
    # identity; the original answer and its evidence stay as produced.
    if (result.get("data_status") == "UNKNOWN" and not subject_names(result)
            and re.fullmatch(r"(?:cho (?:tôi|mình)|viết|giúp (?:tôi|mình) viết) "
                             r"đoạn mở đầu(?: ngắn)? về [^?.!;]{1,120}[?.!]?", norm(message))):
        from knowledge_recognition import recognize
        recognition = recognize(message)
        entities = recognition["entities"]
        if (len(entities) == 1 and not recognition["ambiguities"]
                and not recognition["unresolved_specific"] and entities[0]["entity_type"] == "LANDMARK"
                and entities[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"):
            result = {**result, "subjects": entities}
    refs = []
    for row in result.get("subjects") or result.get("places") or []:
        if not isinstance(row, dict):
            continue
        eid, kind, name = (row.get(key) for key in ("entity_id", "entity_type", "name"))
        if all(isinstance(value, str) and value.strip() for value in (eid, kind, name)):
            ref = {"entity_id": eid[:160], "entity_type": kind[:40], "name": name[:160]}
            if ref not in refs:
                refs.append(ref)
        if len(refs) == 4:
            break
    value = {"uid": str(uid), "sv": str(session_version),
             "subjects": subject_names(result),
             "subject_refs": refs,
             "intent": str(result.get("intent") or "")[:40],
             "journey_id": int(journey_id) if journey_id and result.get("days") and result.get("places") and result.get("intent") in
                 {"ITINERARY", "ROUTE", "PLAN_B", "RISK"} else (int(retained_journey_id) if retained_journey_id else None)}
    ops = result.get("operations") or {}
    if value["journey_id"] and ops.get("kind") == "SUPPLIED_TOUR" and not ops.get("start_date"):
        value["awaiting_departure"] = True
    if result.get("guide_sources") and result.get("reference_scope"):
        value["reference_scope"] = result["reference_scope"]
    from guide_dialogue import food_scope
    dishes = food_scope(result)
    if dishes:
        value["food_scope"] = dishes
    guide_scope=_guide_context(result,refs)
    if guide_scope is not None:
        value["guide_scope"]=guide_scope
    if value["intent"] in {"FESTIVAL", "CURRENT_EVENTS", "GENERAL_QA"}:
        from festival_outcomes import festival_dialogue_scope

        names = subject_names(result)
        festival_scope = result.get("festival_scope") or festival_dialogue_scope(
            message, place=names[0] if len(names) == 1 else "")
        if festival_scope:
            value["festival_scope"] = festival_scope
    return _codec(secret).dumps(value)

def with_tour_state(secret, uid, session_version, token, previous, update=None, *, day_focus=None, spoken_day=None):
    """Only signed, bounded data. Never copy a free-form utterance or another tour's state."""
    value = read_context(secret, token, uid, session_version)
    if not value:
        return token
    original = value.copy()
    same = value.get("journey_id") == previous.get("journey_id")
    if previous and not same:
        return token
    if update or previous.get("party"):
        party = update or previous["party"]
        from guide_capacity import _VEHICLE
        clean = {k: v for k,v in party.items() if
                 (k in {"guests", "seats", "older", "ride_guests", "ride_guides", "ride_limit",
                        "room_guests", "room_limit", "room_singles"} and type(v) is int and 1 <= v <= 9999)
                 or (k=="ride_unit" and isinstance(v, str) and re.fullmatch(_VEHICLE, v))
                 or (k=="short_walk" and v is True)}
        if clean:
            value["party"] = clean
    if previous.get("awaiting_departure"):
        value["awaiting_departure"] = True
    for key, number in (("_followup_day",day_focus),("_spoken_day",spoken_day)):
        if value.get("journey_id") and type(number) is int and 1 <= number <= 366:
            value[key] = number
        else:
            value.pop(key, None)
    return token if value == original else _codec(secret).dumps(value)


def contextualize(message, context, explicit_subject=False, *, explicit_places=()):
    """Return (effective query, use scoped itinerary, clarification).

    Only explicit anaphora or tightly bounded follow-up phrases inherit context.
    Unknown/new named subjects are not silently replaced by earlier subjects.
    """
    q = message.strip()
    if (re.match(r"^(?:hãy )?(?:chuyển|đổi) sang\b", norm(q))
            and re.search(r"\bcây cầu (?:ấy|đó)\b", q, re.I)
            and not (len(explicit_places) == 1 and norm(explicit_places[0]).startswith("cầu "))):
        return q, False, "Bạn muốn hỏi kiến trúc của cây cầu nào tại địa điểm mới?"
    # A local reference in an explicit topic switch belongs to the new
    # destination. Preserve clarification when recognition is ambiguous.
    if len(explicit_places) == 1 and re.match(r"^chuyển sang\b", norm(q)):
        q = re.sub(r"\b(ở|tại) đó\b", lambda m: m[1] + " " + explicit_places[0], q, flags=re.I)
    if REF.search(q) and not TOUR_REF.search(q) and _local_reference(q):
        return q, False, ""
    if not context:
        if _GUIDE_EDIT.fullmatch(norm(q)):
            return q, False, "Bạn hãy nêu địa điểm và chủ đề của bài thuyết minh cần chỉnh sửa."
        if REF.search(q) or TOUR_REF.search(q):
            # An explicitly named dish can precede a local reference in the same sentence.
            if (re.search(r"\bm[ìỳ] quảng\b.+\bmón (?:này|đó)\b", q, re.I)
                    and not TOUR_REF.search(q)
                    and not REF.search(re.sub(r"\bmón (?:này|đó)\b", "", q, flags=re.I))):
                from guide_travel import travel_reference
                if travel_reference(q):
                    return q, False, ""
            return q, False, "Bạn đang muốn hỏi về địa điểm hoặc hành trình nào?"
        return q, False, ""
    if context.get("festival_scope"):
        from festival_outcomes import festival_followup

        effective = festival_followup(q, context["festival_scope"], explicit_subject=explicit_subject,
                                      explicit_places=explicit_places)
        if effective != q:
            return effective, False, ""
    if context.get("journey_id"):
        from guide_dialogue import party_update, compact, grouping
        from guide_followup import needs_followup
        if needs_followup(q, context):
            return q, True, ""
        if grouping(compact(q), context.get("party")):
            return q, True, ""
        if party_update(q):
            return q, True, ""
        if context.get("awaiting_departure") and re.fullmatch(
                r"(?:ngày )?(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})|ngày mai|mai|hôm nay", compact(q)):
            from journey_operations import requested_departure
            date_query = "Khởi hành " + compact(q)
            if requested_departure(date_query):
                return date_query, True, ""
            return q, False, "Ngày khởi hành chưa hợp lệ. Bạn nhập lại theo dạng ngày/tháng/năm nhé."
        if re.fullmatch(r"(?:(?:nếu|lỡ|giả sử) )?(?:trời )?(?:đổ )?(?:mưa|mưa lớn|mưa to|bão)"
                        r"(?: thì (?:sao|làm sao|thế nào|tính sao|làm gì|(?:nên )?đi đâu thay thế))?", compact(q)):
            return q, False, "Bạn muốn chuẩn bị phương án dự phòng cho ngày nào của hành trình? Ví dụ “Nếu ngày 2 mưa lớn thì sao?”"
        q = re.sub(r"\bngày đầu(?: tiên)?\b(?!\s+(?:tuần|tháng|năm|tiên của tháng|của tháng|năm mới))", "ngày 1", q, flags=re.I)
        # Convert a spoken ordinal only inside an existing, signed itinerary.
        ordinals = {"nhất": 1, "hai": 2, "ba": 3, "tư": 4, "năm": 5,
                    "sáu": 6, "bảy": 7, "tám": 8, "chín": 9, "mười": 10}
        q = re.sub(r"\b(?:ngày|hôm)\s+thứ\s+(" + "|".join(ordinals) + r")\b(?!\s+(?:tuần|tháng|năm|ngày|mươi|một|hai|ba|tư|lăm|sáu|bảy|tám|chín)\b)",
                   lambda m: f"ngày {ordinals[m[1].lower()]}", q, flags=re.I)
        if re.search(r"\bngày cuối(?: cùng)?\b(?!\s+(?:tuần|tháng|năm))",q,re.I):
            return q, True, ""
        q = re.sub(r"\b(ngày \d+)\s+(?:cho (?:đoàn|khách) )?(?:ghé|đi|tham quan) thêm ", r"\1 thêm ", q, flags=re.I)
    names = context.get("subjects") or []
    from journey_operations import requested_departure
    if context.get("journey_id") and requested_departure(q) and not explicit_subject:
        return q, True, ""
    if context.get("journey_id") and TOUR_REF.search(q):
        return q, True, ""
    if TOUR_REF.search(q) and not context.get("journey_id"):
        return q, False, "Bạn hãy gửi chương trình tour hoặc nhập các điểm đến và ngày khởi hành để HDVIA phân tích chính xác."
    if context.get("reference_scope"):
        from guide_reference import continue_reference
        from guide_dialogue import spoken_reference
        if context["reference_scope"].get("name") == "Huế" and re.fullmatch(
                r"(?:còn )?giá vé(?: hôm nay)?(?: thì sao| bao nhiêu)?", norm(q).strip("?!.")):
            return q, False, "Bạn muốn xem vé cho điểm nào ở Huế, hay vé theo tuyến?"
        scope = context["reference_scope"]
        if scope.get("vietnam_topic") == "STUDY" and names == [scope.get("name")]:
            from guide_study import clarify_study
            if question := clarify_study(q, scope):
                return q, False, question
        edit = spoken_reference(q, scope)
        rewritten = continue_reference(edit, context)
        if not rewritten and edit.startswith("Tóm tắt về "):
            rewritten = edit
        if rewritten:
            return rewritten, False, ""
    if explicit_subject:
        return q, False, ""
    revised=_guide_revision(q,context)
    if revised is not None:
        return revised if revised[0] else (q,revised[1],revised[2])
    ref = REF.search(q)
    life = _PERSON_FOLLOW.fullmatch(norm(q))
    facet_follow = FOLLOW.fullmatch(norm(q))
    follow = bool(ref or life or facet_follow or _HISTORY_FOLLOW.fullmatch(q) or REWRITE.search(q))
    if not follow:
        return q, False, ""
    if len(names) != 1:
        return q, False, "Bạn muốn hỏi tiếp về " + (" hay ".join(names) if names else "đối tượng nào") + "?"
    name = names[0]
    # A signed name is not a unique entity identity. Never collapse two
    # same-name subjects into one merely because the display names match.
    refs = context.get("subject_refs")
    scoped_refs = [r for r in refs if isinstance(r, dict)
                   and norm(r.get("name")) == norm(name)
                   and isinstance(r.get("entity_id"), str) and r["entity_id"].strip()
                   and isinstance(r.get("entity_type"), str) and r["entity_type"].strip()] if isinstance(refs,list) else []
    identities = {(r["entity_id"],r["entity_type"].upper()) for r in scoped_refs}
    if len(identities) > 1:
        return q, False, "Có nhiều đối tượng trùng tên " + name + ". Bạn hãy xác định rõ đối tượng muốn hỏi."
    if life:
        if len(identities) != 1 or next(iter(identities))[1] != "PERSON":
            return q, False, "Bạn muốn hỏi về nhân vật nào?"
        return name + " " + life[1], False, ""
    if ref and identities:
        _, kind = next(iter(identities))
        cues = {norm(m.group(0)) for m in REF.finditer(q)}
        food = {"món này","món đó"}
        person = {"người này","người đó","nhân vật này","nhân vật đó","ông ấy","bà ấy"}
        place = {"nơi này","nơi đó","điểm này","địa điểm này","địa điểm đó",
                 "điểm đến này","chỗ này","địa phương này","địa danh này","địa danh đó"}
        if ((cues & food and kind != "FOOD")
                or (cues & person and kind != "PERSON")
                or (cues & place and kind in {"FOOD","PERSON","DYNASTY","FESTIVAL","EVENT"})):
            return q, False, "Đối tượng vừa nhắc là " + name + ". Bạn muốn hỏi tiếp về đối tượng đó hay một đối tượng khác?"
    if ref:
        if any(norm(match.group()).startswith("cây cầu ") for match in REF.finditer(q)) and not norm(name).startswith("cầu "):
            return q, False, "Bạn đang muốn hỏi về cây cầu nào?"
        def replace_reference(match):
            cue=norm(match.group(0))
            return cue.split()[0]+" "+name if cue in {"ở đó","tại đó"} else name
        q = REF.sub(replace_reference, q)
    elif REWRITE.search(q):
        facet = FACETS.get(context.get("intent"), "")
        q += " về " + (facet + " của " if facet and facet != "thuyết minh" else "") + name
    else:
        q += " về " + name
    if HISTORY_REF.search(q) and "lịch sử" not in norm(q):
        q = "Lịch sử: " + q
    return q, False, ""


def tour_scope_clarification(query, journey, recognition):
    """Validate day/place references against the authorized stored snapshot."""
    days = journey.get("days") or []
    ops_days = (journey.get("operations") or {}).get("days") or []
    day_numbers = set(map(int, DAY.findall(query)))
    if day_numbers - {row.get("day") for row in [*days, *ops_days]}:
        return "Ngày bạn hỏi không có trong hành trình đang mở. Bạn muốn hỏi ngày nào của hành trình?"
    # A new stop in an explicit change is a proposed edit. The existing
    # supplied-tour policy still decides whether the original can be changed.
    if day_numbers and CHANGE.search(query) and not re.search(r"\b(?:nếu|giả sử|thì sao|thì làm sao)\b", query, re.I):
        return ""
    names = {norm(name) for row in [*days, *ops_days]
             if not day_numbers or row.get("day") in day_numbers
             for name in row.get("places") or [] if isinstance(name, str)}
    mentioned = {norm(entity["name"]) for entity in recognition["entities"]}
    from knowledge_recognition import recognize
    for day_text, label in DAY_PLACE.findall(query):
        scoped_names = {norm(name) for row in [*days, *ops_days] if row.get("day") == int(day_text)
                        for name in row.get("places") or [] if isinstance(name, str)}
        local = recognize(label)
        selected = {norm(entity["name"]) for entity in local["entities"]} or {norm(label)}
        if local["ambiguities"] or not selected <= scoped_names:
            return "Điểm đến bạn nêu chưa khớp với ngày trong hành trình đang mở. Bạn muốn chọn ngày nào?"
        mentioned.update(selected)
    if len(day_numbers) > 1:
        return "Bạn muốn kiểm tra ngày nào trước? Hãy hỏi từng ngày để đối chiếu đúng lịch trình."
    if recognition["ambiguities"] or recognition["unresolved_specific"] or mentioned - names:
        return "Điểm đến bạn nêu chưa khớp với ngày trong hành trình đang mở. Bạn muốn chọn ngày nào hay lập một hành trình mới?"
    return ""

def _cognitive_reliability_notice(result):
    """Use concrete audit gaps only; coverage alone never establishes truth."""
    cns = result.get("central_nervous_system") if isinstance(result, dict) else None
    audit = cns.get("cognitive_control") if isinstance(cns, dict) else None
    if not isinstance(audit, dict) or audit.get("status") != "NEEDS_REVIEW":
        return ""
    typed = audit.get("typed_review")
    conflicts = typed.get("conflict_count") if isinstance(typed, dict) else None
    if type(conflicts) is int and conflicts > 0:
        return "Một số bằng chứng còn mâu thuẫn. Cần xác minh trước khi sử dụng phần thông tin liên quan."
    missing = audit.get("coverage_unknown")
    if (audit.get("day_scope_requested") is True and isinstance(missing, list)
            and any(isinstance(x, str) and x in {"weather", "route", "distance", "itinerary"} for x in missing)):
        return "Chưa đối chiếu đủ dữ liệu cho ngày hoặc điểm đến được hỏi. Cần xác nhận phần còn thiếu trước khi sử dụng."
    # These are scope diagnostics, not a determination that a fact is false.
    structure = audit.get("problem_structure")
    required = structure.get("scenario_requirements") if isinstance(structure, dict) else None
    labels = {"weather": "thời tiết", "accessibility": "khả năng tiếp cận",
              "food": "nhu cầu ăn uống", "opening_hours": "giờ hoạt động",
              "price": "ngân sách", "transport": "phương tiện",
              "accommodation": "lưu trú"}
    if isinstance(required, list) and isinstance(missing, list):
        pending = [label for dim, label in labels.items()
                   if dim in required and dim in missing]
        if pending:
            return ("Phương án còn thiếu thông tin để kiểm tra " + ", ".join(pending)
                    + ". Cần xác nhận các điều kiện này trước khi chốt chương trình.")
    return ""


def answer_reliability_notice(result):
    """Explain uncertainty without exposing internal scores or asserting certainty."""
    if not isinstance(result, dict) or not str(result.get("answer") or "").strip():
        return ""
    status = str(result.get("data_status") or "").strip().upper()
    confidence = str(result.get("confidence") or "").strip().upper()
    if status in {"UNKNOWN", "CANDIDATE", "CANDIDATE_REVIEW", "UNVERIFIED", "CONFLICT"}:
        return "Thông tin này chưa đủ căn cứ xác minh. Bạn nên kiểm tra lại trước khi sử dụng."
    cognitive_notice = _cognitive_reliability_notice(result)
    if cognitive_notice:
        return cognitive_notice
    if status == "PARTIAL":
        return "Một phần thông tin còn thiếu. Bạn nên xác nhận các nội dung chưa rõ."
    if status == "REFERENCE" and result.get("guide_help") and result.get("intent") == "HELP":
        return ""
    if status == "REFERENCE":
        return "Thông tin mang tính tham khảo; cần xác nhận điều kiện thực tế trước khi sử dụng."
    if confidence in {"LOW", "UNKNOWN"}:
        return "Độ tin cậy của thông tin còn hạn chế. Bạn nên kiểm tra lại trước khi sử dụng."
    return ""


def relevant_suggestions(result, query):
    """Generate specific next actions from the answer's actual available data.

    Suppress suggestions on unknown/candidate answers or incomplete evidence.
    Never populate a generic destination/weather fallback for unrelated topics.
    """
    answer = str(result.get("answer") or "")
    status = str(result.get("data_status") or "").upper()
    if not answer.strip() or status in {"UNKNOWN", "CANDIDATE", "CANDIDATE_REVIEW", "UNVERIFIED", "CONFLICT"} or any(g in norm(answer) for g in GAPS):
        return []
    if _cognitive_reliability_notice(result):
        return []
    names = subject_names(result)
    intent = result.get("intent")
    out = []
    ops = result.get("operations") or {}
    if ops.get("kind") == "SUPPLIED_TOUR":
        for d in ops.get("days", []):
            n = d.get("day")
            profile = d.get("operational_profile") or {}
            if profile.get("alternatives"):
                out.append(f"Nếu ngày {n} có gián đoạn thì phương án dự phòng là gì?")
            if profile.get("services"):
                out.append(f"Ngày {n} cần xác nhận dịch vụ gì?")
            if any(s.get("topics") for s in (d.get("guide_briefing") or {}).get("sites", [])):
                out.append(f"Chuẩn bị tư liệu thuyết minh ngày {n}")
        return [s for s in dict.fromkeys(out) if norm(s) != norm(query)][:3]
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
            if (isinstance(row, dict) and norm(row.get("name")) == norm(name)
                    and str(row.get("knowledge_status") or "").upper() in {"", "CURATED", "VERIFIED", "REFERENCE"}):
                for key, facet in (("history", "HISTORY"), ("culture", "CULTURE"),
                                   ("food", "FOOD"), ("overview", "DESTINATION")):
                    val = row.get(key)
                    if isinstance(val, str) and val.strip() and not any(g in norm(val) for g in GAPS):
                        fields.add(facet)
        for row in result.get("knowledge_evidence") or []:
            if (isinstance(row, dict) and norm(row.get("subject")) == norm(name) and row.get("fact")
                    and str(row.get("status") or "").upper() in {"", "VERIFIED", "REFERENCE"}):
                fields.add(str(row.get("claim_key") or "").upper())
        if intent == "HISTORY" and "HISTORY" in fields:
            out.append(f"Viết bài thuyết minh về lịch sử của {name}")
        elif intent == "GUIDE_SCRIPT" and "HISTORY" in fields:
            out.append(f"Bổ sung bối cảnh lịch sử của {name}")
        for facet in ("HISTORY", "CULTURE", "FOOD"):
            if facet in fields and facet != intent:
                out.append(f"Tìm hiểu {FACETS[facet]} của {name}")

        # Typed warehouse evidence uses topic IDs, not legacy domain names.
        # Offer a guide script only from verified facts about the same entity.
        # Never use a food/person record as a geographic recommendation.
        if intent != "GUIDE_SCRIPT":
            subject_rows = result.get("subjects") or result.get("places") or []
            kinds = {str(row.get("entity_type") or "").upper()
                     for row in subject_rows if isinstance(row, dict)
                     and norm(row.get("name")) == norm(name)}
            typed_keys = {str(row.get("claim_key") or "").lower()
                          for row in result.get("knowledge_evidence") or []
                          if isinstance(row, dict)
                          and norm(row.get("subject")) == norm(name)
                          and str(row.get("status") or "").upper() == "VERIFIED"
                          and row.get("fact") and row.get("source_urls")}
            if kinds == {"FOOD"}:
                if typed_keys & {"topic:26", "topic:26/origin"}:
                    out.append(f"Viết bài thuyết minh về {name}")
                if "topic:26/ingredients" in typed_keys and not any(x in norm(query) for x in ("nguyên liệu","thành phần","ăn kèm","ăn cùng")):
                    out.append(f"{name} có những nguyên liệu gì?")
                if "topic:26/food_preparation" in typed_keys and not any(x in norm(query) for x in ("chế biến","cách nấu")):
                    out.append(f"{name} được chế biến thế nào?")
            elif kinds == {"PERSON"} and "topic:15" in typed_keys:
                out.append(f"Viết bài thuyết minh về {name}")
            elif kinds and kinds <= {"PROVINCE", "CITY", "DISTRICT", "COMMUNE", "WARD", "SPECIAL_ZONE", "DESTINATION", "REGION"}:
                if typed_keys & {"topic:31/ethnic_composition", "topic:31/ethnic_count"}:
                    out.append(f"Viết bài thuyết minh về các dân tộc ở {name}")
                if "topic:19" in typed_keys:
                    out.append(f"Viết bài thuyết minh về lễ hội ở {name}")
    return [s for s in dict.fromkeys(out) if norm(s) != norm(query)][:3]


def operational_followup(query, journey, *, current_route_review=False, party=None):
    """Answer bounded day-specific queries from the scoped, saved tour snapshot."""
    ops = journey.get("operations") or {}
    supplied = ops.get("kind") == "SUPPLIED_TOUR"
    q = norm(query)
    refs = DAY.findall(q)
    if not refs:
        from guide_capacity import capacity_reply
        memory = dict(party or {})
        split = capacity_reply(q, party, memory=memory)
        if split:
            return {"intent":"SERVICE", "answer":split, "data_status":"REFERENCE", "_party":memory}
    # Keep supplied programmes immutable, even if asked to change a point.
    if supplied and refs and CHANGE.search(q) and not re.search(r"\b(?:nếu|giả sử|thì sao|thì làm sao)\b", q):
        return {"intent": "ITINERARY", "answer": "Đây là chương trình do lữ hành cung cấp. HDVIA giữ nguyên bản gốc; cần xác nhận nội dung thay đổi và các dịch vụ liên quan với điều hành trước khi lập bản đề xuất riêng."}
    if len(refs) != 1:
        return None
    n = int(refs[0])
    days = (ops.get("days") if supplied else journey.get("days")) or []
    if not days:
        return None
    day = next((d for d in days if d.get("day") == n), None)
    if day is None:
        return {"intent": "ITINERARY", "answer": f"Không tìm thấy ngày {n} trong chương trình đang mở. Các ngày đã nhận diện: " + ", ".join(str(d.get("day")) for d in days) + "."}
    from guide_events import adjust_day
    if (proposal := adjust_day(q, day)):
        return {"intent":"PLAN_B", "data_status":"REFERENCE", "answer":proposal}
    from guide_dialogue import day_message
    note = day_message(q, day)
    if note and not re.search(r"\b(?:mưa|bão|gió|thời tiết|khẩn cấp|cảnh báo)\b", q):
        return {"intent":"SERVICE", "data_status":"REFERENCE", "answer":note}
    profile = day.get("operational_profile") or {}
    issues = [i for i in ops.get("issues", []) if i.get("day") == n]
    lead = f"Ngày {n}" + (f" ({tour_date_label(day['date'])})" if day.get("date") else "") + ": "
    risk_result = None
    if re.search(r"\b(?:mưa|bão|gió|sương mù|thời tiết|cảnh báo|dự phòng|rủi ro|phương án|hoãn|hủy|huỷ|trễ)\b", q):
        conditional = bool(re.search(r"\b(?:nếu|lỡ|giả sử|thì)\b", q))
        weather = next((w for w in journey.get("weather_impact", []) if w.get("day") == n), {})
        from tour_briefing import day_operational_guidance
        guidance = day_operational_guidance(journey, day)
        if guidance["official"]:
            lines = ["Cảnh báo trong hồ sơ đã lưu. Kiểm tra phiên bản hiện hành trước khi đi.",
                     *guidance["official"], *guidance["backups"]]
            sources = list(dict.fromkeys(row["source_url"] for entry in (journey.get("plan_b") or [])
                                         if isinstance(entry, dict) and entry.get("day") == n
                                         for row in entry.get("official_alerts", [])
                                         if isinstance(row, dict) and isinstance(row.get("source_url"), str) and row["source_url"]))
            risk_result = {"intent":"PLAN_B","data_status":"REFERENCE","answer":lead + "\n".join(lines),
                           "sources":list(dict.fromkeys([*sources,*guidance.get("official_sources",[])]))}
        else:
            lines = ["Đây là tình huống giả định, không phải xác nhận đang xảy ra." if conditional else
                     "Theo hồ sơ đã lưu, chưa phải cập nhật trực tiếp tại thời điểm hỏi."]
            if not conditional:
                # Saved assessments can outlive a departure-date change. Only
                # display a forecast action when every forecast date matches this
                # day; official alerts above have their own separate handling.
                from datetime import date
                target_date = day.get("date")
                dates = weather.get("forecast_dates")
                try:
                    valid_day = isinstance(target_date, str) and date.fromisoformat(target_date).isoformat() == target_date
                except ValueError:
                    valid_day = False
                aligned = (valid_day and isinstance(dates, list) and bool(dates)
                           and all(d == target_date for d in dates))
                action = weather.get("action")
                # Older snapshots may have no risk level; retain their action
                # as a historical reference, never as an all-day clearance.
                legacy_reference = ("level" not in weather and not weather.get("forecast_missing_places")
                                    and aligned and len([w for w in journey.get("weather_impact", []) if w.get("day") == n]) == 1)
                actions = guidance["actions"] or ([action] if legacy_reference and isinstance(action, str) and action.strip() else [])
                if actions:
                    lines.extend(actions)
                    lines.append("Ngày dự báo trong hồ sơ: " + tour_date_label(target_date))
                    if not guidance["complete"]:
                        lines.append("Chưa đủ căn cứ đánh giá toàn bộ ngày tour.")
                else:
                    lines.append("Chưa có đánh giá thời tiết đúng ngày. Cần cập nhật dự báo trước khi sử dụng.")
            if conditional and re.search(r"\b(?:mưa|bão|gió|sương mù|thời tiết)\b", q):
                from guide_dialogue import contextual_weather
                lines.extend(contextual_weather(day, party or {}))
                lines.append("Xác nhận cảnh báo hiện hành và điều kiện tại điểm; chỉ xem xét hoạt động trong nhà hoặc điều chỉnh lịch sau khi kiểm tra dịch vụ.")
            if guidance["risky"] or guidance["forecast_contingency"]:
                lines.extend(guidance["backups"])
            else:
                for a in profile.get("alternatives", []):
                    lines.append(a["trigger"] + ". B: " + a["plan_b"] + " C: " + a["plan_c"])
                if not profile.get("alternatives"):
                    lines.append("Thống nhất phương án thay thế với điều hành; chưa xác nhận điểm hoặc dịch vụ thay thế.")
            risk_result = {"intent": "PLAN_B", "data_status": "REFERENCE", "answer": lead + "\n".join(lines)}
    wants_guide = bool(re.search(r"\b(?:thuyết minh|tư liệu)\b", q))
    wants_service = bool(re.search(r"\b(?:dịch vụ|tác nghiệp)\b", q))
    # A standalone schedule clause is a separate request; references such as
    # "thuyết minh theo lịch trình" are not. Keep the legacy schedule-only fallback.
    schedule_clause = r"(?:(?:xem|cho tôi biết|kiểm tra|xác nhận|cho xem)\s+)?(?:lịch trình|chương trình|khung giờ|đi đâu)(?:\s+(?:chi tiết|cụ thể|thế nào|ra sao|như thế nào|gì))?"
    clauses = re.split(r"\s+(?:và|đồng thời|cùng với)\s+|[,;]", q)
    wants_schedule = any(re.fullmatch(schedule_clause, DAY.sub("", clause).strip(" ?!.:"))
                         for clause in clauses)
    if not wants_schedule:
        wants_schedule = bool(re.fullmatch(
            r"nhắc lại (?:đúng )?điểm dừng(?: theo (?:lịch|chương trình)(?: tôi)? vừa gửi)?(?: nhé)?",
            DAY.sub("", q).replace("  ", " ").strip(" ?!.:"),
        ))
    if not wants_guide and risk_result is None and not wants_schedule:
        wants_service = wants_service or bool(re.search(r"\b(?:xác nhận|kiểm tra|cần chuẩn bị)\b", q))
    if wants_guide or wants_service or wants_schedule:
        lines = []
        route_sources = []
        if wants_schedule:
            text = day.get("source_text") if supplied else " → ".join(day.get("places") or [])
            if wants_guide or wants_service or risk_result is not None:
                lines.append("Lịch trình trong hồ sơ đã lưu:")
            lines.append(text or "Chưa có nội dung.")
        if wants_guide:
            route_request=bool(supplied and re.search(
                r"\b(?:thuyết minh|tư liệu)\s+(?:theo|dọc|trên)\s+(?:tuyến|hành trình|đường|xe)\b",q))
            if route_request:
                lines.append("Tư liệu thuyết minh theo chặng trong hồ sơ hành trình.")
                routes=(day.get("guide_briefing") or {}).get("routes") or []
                for leg in routes[:12]:
                    if not isinstance(leg,dict):
                        continue
                    a,b=leg.get("origin"),leg.get("destination")
                    if not isinstance(a,str) or not isinstance(b,str):
                        continue
                    # The server must rebuild the brief against current route
                    # pins before attaching a reviewed crossing or its citation.
                    if current_route_review and leg.get("corridor_status") == "VERIFIED_ADMIN_CROSSINGS":
                        evidence = leg["route_evidence"]
                        source = evidence["crossing_source"]
                        crossings = " → ".join(row["name"] for row in evidence["crossings"])
                        lines.append(f"{a} → {b} — địa giới đã đối chiếu cho chặng này gồm {crossings}. "
                                     f"Ghi công {source['attribution']} ({source['license']}).")
                        route_sources.append(source["url"])
                        continue
                    refs=leg.get("route_references") or []
                    names=[r["name"] for r in refs[:12] if isinstance(r,dict)
                           and r.get("status")=="CANDIDATE_ONLY" and isinstance(r.get("name"),str)
                           and r["name"].strip()]
                    lines.append(a+" → "+b+": "+("Địa danh tham khảo gần tuyến: "+" → ".join(names)
                        if names and leg.get("reference_status")=="ROUTE_GEOMETRY_CANDIDATES_ONLY"
                        else "Chưa có địa danh dọc tuyến đủ căn cứ."))
                if not route_sources:
                    lines.append("Chưa xác minh địa giới đi qua. Cần kiểm chứng địa danh và tư liệu trước khi biên soạn bài thuyết minh toàn tuyến.")
                else:
                    lines.append("Đối chiếu tư liệu riêng cho từng chặng trước khi biên soạn bài thuyết minh toàn tuyến.")
            else:
                lines.append("Tư liệu biên tập từ hồ sơ đã lưu.")
            sites = (day.get("guide_briefing") or {}).get("sites") or []
            # Match exact saved place names only. An explicit point request
            # may coexist with independent, bounded operational clauses.
            # Unknown/ambiguous or broad guide wording remains unfiltered.
            point_pattern = (r"(?:cần chuẩn bị\s+|chuẩn bị\s+|cho tôi\s+)?"
                             r"(?:tư liệu(?: thuyết minh)?|thuyết minh)\s+(?:về|tại)\s+(.+)")
            known_names = {norm(name): name for name in day.get("places") or []
                           if isinstance(name, str) and name.strip()}
            for site in sites:
                if isinstance(site, dict) and isinstance(site.get("name"), str) and site["name"].strip():
                    known_names.setdefault(norm(site["name"]), site["name"].strip())
            requested_names = []
            whole_request = re.fullmatch(point_pattern, DAY.sub("", q).strip(" ?!.:"))
            if whole_request and whole_request[1] in known_names:
                requested_names = [whole_request[1]]
            else:
                other_clause = r"(?:kiểm tra\s+|xác nhận\s+|cần chuẩn bị\s+)?(?:thời tiết|cảnh báo|rủi ro|phương án dự phòng|dịch vụ|tác nghiệp)(?:\s+(?:gì|thế nào|ra sao|như thế nào))?"
                for clause in clauses:
                    clause = DAY.sub("", clause).strip(" ?!.:")
                    point_request = re.fullmatch(point_pattern, clause)
                    if point_request and point_request[1] in known_names:
                        requested_names.append(point_request[1])
                    elif requested_names and clause in known_names:
                        requested_names.append(clause)
                    elif re.fullmatch(other_clause, clause) or re.fullmatch(schedule_clause, clause):
                        continue
                    else:
                        requested_names = []
                        break
            if requested_names:
                selected_sites = []
                for requested in dict.fromkeys(requested_names):
                    selected_sites.extend([site for site in sites if isinstance(site, dict)
                                           and norm(site.get("name")) == requested]
                                          or [{"name": known_names[requested], "topics": []}])
                sites = selected_sites
            guide_lines = []
            for site in sites:
                if not isinstance(site, dict) or not isinstance(site.get("name"), str) or not site["name"].strip():
                    continue
                topics = [t["topic"].strip() + ": " + t["text"].strip()
                          for t in (site.get("topics") or []) if isinstance(t, dict)
                          and isinstance(t.get("topic"), str) and t["topic"].strip()
                          and isinstance(t.get("text"), str) and t["text"].strip()]
                guide_lines.append(site["name"].strip() + ": " + ("; ".join(dict.fromkeys(topics)) or "Chưa có tư liệu đúng điểm."))
            if not route_request:
                lines.extend(dict.fromkeys(guide_lines or ["Chưa có tư liệu đúng điểm."]))
        if wants_service:
            if wants_guide or risk_result is not None:
                lines.append("Dịch vụ cần xác nhận:")
            services = [s["category"] + ": " + s["task"] for s in profile.get("services", [])]
            services += [i["message"] for i in issues]
            lines.extend(dict.fromkeys(services or ["Chưa đủ dữ liệu dịch vụ để xác nhận."]))
        if risk_result is not None:
            # Keep alert sources and reference status while answering the explicit additional requests.
            risk_result["answer"] += "\n\n" + "\n".join(lines)
            if route_sources:
                risk_result["sources"] = list(dict.fromkeys([*risk_result.get("sources", []), *route_sources]))
            return risk_result
        return {"intent": "ITINERARY", "answer": lead + "\n".join(lines),
                **({"sources": list(dict.fromkeys(route_sources))} if route_sources else {})}
    if risk_result is not None:
        return risk_result
    if re.search(r"\b(?:lịch trình|chương trình|khung giờ|đi đâu)\b", q):
        text = day.get("source_text") if supplied else " → ".join(day.get("places") or [])
        return {"intent": "ITINERARY", "answer": lead + "\n" + (text or "Chưa có nội dung.")}
    return None


def replan_departure(query, journey, analyze, *, today=None):
    """Recompute a scoped supplied tour; never reuse old forecast on failure.

    The callback is the existing journey specialist, not a second planner.
    Returns None for unrelated questions; otherwise (result, error).
    """
    from journey_operations import requested_departure, supplied_tour
    target = requested_departure(query, today)
    ops = journey.get("operations") or {}
    if not target or ops.get("kind") != "SUPPLIED_TOUR":
        return None
    original = journey.get("itinerary") or ""
    if not supplied_tour(original):
        return ({"ok":True,"intent":"ITINERARY","answer":"Chưa tìm thấy chương trình gốc để tính lại theo ngày khởi hành mới. Bạn hãy gửi lại chương trình tour.","places":[],"days":[],"data_status":"UNKNOWN","predicted_questions":[]}, None)
    result, error = analyze(journey.get("title") or "Hành Trình AI", original, start_date=target, quick_plan=True)
    if error or not isinstance(result,dict):
        return (None, error or "Chưa thể cập nhật chương trình theo ngày khởi hành mới.")
    # Equal day counts do not prove the same programme or valid new dates.
    from datetime import date, timedelta
    updated_ops = result.get("operations") or {}
    failure = (None, "Chưa thể đối chiếu đủ ngày theo chương trình gốc.")
    if (not isinstance(updated_ops, dict) or updated_ops.get("kind") != "SUPPLIED_TOUR"
            or updated_ops.get("start_date") != target):
        return failure
    old_days, new_days = ops.get("days"), updated_ops.get("days")
    if (not isinstance(old_days, list) or not isinstance(new_days, list)
            or not old_days or len(old_days) != len(new_days)):
        return failure
    try:
        start = date.fromisoformat(target)
        seen = set()
        for before, after in zip(old_days, new_days):
            if not isinstance(before, dict) or not isinstance(after, dict):
                return failure
            day = before.get("day")
            if (type(day) is not int or day < 1 or day in seen
                    or type(after.get("day")) is not int or after["day"] != day
                    or after.get("date") != (start + timedelta(days=day-1)).isoformat()):
                return failure
            seen.add(day)
            # If the original programme recorded stops, they cannot silently
            # change when the user requests only a different departure date.
            if "places" in before and before["places"] != after.get("places"):
                return failure
    except (ValueError, TypeError, OverflowError):
        return failure
    result["intent"]="ITINERARY"
    result["itinerary"]=original
    result["query"]=query
    result["answer"]=departure_answer(result, target)
    return result,None


def departure_answer(result, target, *, confirmed=False):
    from journey_operations import guide_decision_answer
    date_label = tour_date_label(target)
    status = "Đã xác nhận khởi hành ngày" if confirmed else "Phương án nếu khởi hành ngày"
    return (f"{status} {date_label}. Lịch gốc được giữ nguyên. Ngày tham quan được tính lại.\n"
            + guide_decision_answer(result))
