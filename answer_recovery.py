"""One bounded second lookup after a miss. No writes or recursive answers."""
import os
import re
import unicodedata

from learning_recheck import introduction, traceable, _title, reviewed_answer
from knowledge_claims import has_public_evidence, claim_source_urls

# Preserve every word of the subject. Only remove conversational framing.
_FRAME = re.compile(
    r"(?:(?:bạn |anh |chị )?(?:có thể )?(?:giới thiệu|kể|nói|chia sẻ)"
    r"(?: cho (?:tôi|mình|em|anh))?(?: một chút| đôi nét)? về |"
    r"(?:tôi|mình|em) muốn biết (?:thêm )?về )"
    r"(.+?)(?: nhé| nha| được không| giúp (?:mình|tôi))?[?.!]?", re.I)
_DYNAMIC = re.compile(
    r"\b(?:giá|vé|mở cửa|đóng cửa|hôm nay|ngày mai|bây giờ|hiện tại|"
    r"thời tiết|cảnh báo|an toàn|đường đi|lịch trình|so sánh|chi phí)\b", re.I)


def _enabled():
    return (os.getenv("HDVIA_AUTOMATION_STOP") == "0"
            and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1")


def recover(question, recognition, rows):
    if (not _enabled()
            or recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(question) > 180):
        return None
    text = " ".join(unicodedata.normalize("NFC", question).split())
    if _DYNAMIC.search(text):
        return None
    if re.fullmatch(r".+ có (?:nét )?gì nổi bật[?]?", text, re.I):
        return _exact_landmark(text, recognition, rows)
    match = _FRAME.fullmatch(text)
    if not match:
        return None
    subject = match[1].strip()
    if not subject or _title(subject) != subject.casefold():
        return None
    try:
        result = introduction(subject, recognition, rows)
        if not result:
            return None
        verified = [row for row in rows if isinstance(row.get("question"), str)
                    and _title(row["question"]) == subject.casefold()
                    and row.get("publication_authorized") is True
                    and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                    and traceable(result, row)]
        if len(verified) != 1 or not _enabled():
            return None
        return result
    except (KeyError, TypeError, ValueError, AttributeError):
        return None



def reviewed_unindexed_intro(question, recognition, rows):
    """A source-reviewed, exact site question may be answered without inventing a POI."""
    if (not _enabled() or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or len(question) > 180):
        return None
    unresolved = recognition.get("unresolved_specific") or []
    entities = recognition.get("entities") or []
    if len(unresolved) != 1 or len(entities) != 1 or not entities[0].get("is_geographic"):
        return None
    entity = entities[0]
    name, eid = entity.get("name"), entity.get("entity_id")
    if (not isinstance(name, str) or not name or not eid
            or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    text = " ".join(unicodedata.normalize("NFC", question).split())
    if _DYNAMIC.search(text):
        return None
    match = re.fullmatch(r"giới thiệu về (.+?) (?:ở|tại) " + re.escape(name) + r"[?.!]?", text, re.I)
    if not match:
        return None
    subject = match[1].casefold()
    marker = unresolved[0]
    if not isinstance(marker, str) or not subject.startswith(marker.casefold() + " "):
        return None
    # This is an evidence lookup, not a geographic identity resolution. Require
    # a unique reviewed original question with the exact explicit locality.
    key = text.casefold().rstrip("?.!")
    selected = [r for r in rows if isinstance(r, dict)
                and isinstance(r.get("question"), str)
                and " ".join(r["question"].split()).casefold().rstrip("?.!") == key
                and r.get("entity_id") == eid and r.get("entity") == name]
    if len(selected) != 1:
        return None
    row = selected[0]
    try:
        if (row.get("status") != "VERIFIED" or not has_public_evidence(row)
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or row.get("publication_authorized") is not True or not row.get("origin_candidate_ids")):
            return None
        result = introduction(text, {**recognition, "unresolved_specific": []}, selected)
        if result and traceable(result, row) and _enabled():
            return result
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return None


def _exact_landmark(text, recognition, rows):
    """A landmark overview can be indexed as architecture. Require the original question."""
    entities = recognition.get("entities") or []
    if len(entities) != 1:
        return None
    entity_id = entities[0].get("entity_id") or ""
    if not entity_id.startswith("poi:"):
        return None
    key = text.rstrip("?").casefold()
    matches = [x for x in rows if isinstance(x, dict) and x.get("entity_id") == entity_id
               and isinstance(x.get("question"), str)
               and " ".join(x["question"].split()).rstrip("?").casefold() == key]
    if len(matches) != 1:
        return None
    x = matches[0]
    if (x.get("domain") != "DESTINATION" or x.get("topic_id") != "topic:27"
            or x.get("publication_authorized") is not True
            or x.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or x.get("status") != "VERIFIED" or not x.get("origin_candidate_ids")
            or not x.get("knowledge_id") or not x.get("revision") or not x.get("entity")
            or not isinstance(x.get("value"), str) or not x["value"].strip()):
        return None
    try:
        result = reviewed_answer(x) if has_public_evidence(x) else None
        if result and traceable(result, x) and _enabled():
            return result
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return None


# These links select a named attraction, never an alias for the whole city.
_SIGHTS = {
    "dst:hoi-an": ("rec:a88e364283ff0feb5bd6", "Phố cổ Hội An", "Phố cổ Hội An"),
    "dst:ha-long": ("rec:6b47a29bc2d37589f2b7", "Vịnh Hạ Long", "Vịnh Hạ Long"),
    "dst:da-lat": ("rec:4edd0c1afecbb4ee05c1", "Lâm Đồng", "ga Đà Lạt"),
}
_EXPERIENCE = re.compile(
    r"(?:du khách |tôi |mình )?(?:nên )?(?:"
    r"(?:đến |ở |tới )?@ (?:có gì (?:hay|thú vị|đáng xem)|nên (?:đi đâu|xem gì|trải nghiệm gì))|"
    r"(?:đi đâu|chơi gì|trải nghiệm gì|tham quan gì|xem gì) (?:khi đến |tại |ở )?@|"
    r"trải nghiệm (?:nổi bật |thú vị )?(?:và cách tham quan (?:hiệu quả )?)?(?:ở |tại )?@(?: là gì)?|"
    r"trải nghiệm @ như thế nào(?: và điểm nào (?:đáng|nên) ưu tiên)?)")
_LANDSCAPE = re.compile(
    r"(?:những )?(?:đặc điểm )?(?:kiến trúc(?:/| hoặc ))?cảnh quan"
    r"(?: đáng chú ý| nổi bật)? (?:ở |của |tại )?@(?: là gì| có gì nổi bật)?")
_METHODS = (
    (("đá cẩm thạch", "đá vôi", "núi lửa"), "Từ điểm quan sát, hãy thử mô tả hình dáng và màu sắc của đá trước khi nghe thuyết minh."),
    (("kiến trúc", "bố cục", "quần thể di tích"), "Khi tham quan, hãy nhìn tổng thể trước rồi chọn một chi tiết kiến trúc để quan sát kỹ."),
    (("đường sắt", "địa đạo"), "Hãy chọn một dấu tích cụ thể và thử hình dung người xưa đã sử dụng nó như thế nào."),
)


def broad_visit(question, recognition, primary, rows):
    """Offer a sourced example for a broad request, preserving the actual evidence subject."""
    if (not _enabled()
            or recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(question) > 160
            or len(recognition.get("entities", [])) != 1 or "@" in question):
        return None
    entity = recognition["entities"][0]
    name, eid = entity.get("name"), entity.get("entity_id")
    if not name or not eid or not entity.get("is_geographic"):
        return None
    q = " ".join(question.casefold().split()).rstrip("?.!")
    if q.count(name.casefold()) != 1:
        return None
    scope = q.replace(name.casefold(), "@")
    pattern = {"TOURISM": _EXPERIENCE, "ARCHITECTURE": _LANDSCAPE}.get(primary)
    if not pattern or not pattern.fullmatch(scope):
        return None
    target, subject, focus = _SIGHTS.get(eid, (eid, name, name))
    choices = [x for x in rows if x.get("entity_id") == target and x.get("topic_id") == "overview"]
    if len(choices) != 1:
        return None
    row = choices[0]
    fact = row.get("value")
    if (row.get("entity") != subject or not isinstance(fact, str) or not fact.strip()
            or (eid != target and focus.casefold() not in fact.casefold() and focus != subject)
            or not row.get("knowledge_id") or not row.get("revision")
            or row.get("publication_authorized") is not True or row.get("status") != "VERIFIED"
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"):
        return None
    try:
        result = reviewed_answer(row) if has_public_evidence(row) else None
        if not result or not traceable(result, row):
            return None
    except (KeyError, TypeError, AttributeError, ValueError):
        return None
    text = fact.casefold()
    if primary == "ARCHITECTURE":
        if not any(t in text for t in ("đá vôi", "đá cẩm thạch", "cảnh quan", "kiến trúc")):
            return None
        if "kiến trúc" not in scope and "cảnh quan" not in text and "đá" not in text:
            return None
    tip = next((hint for terms, hint in _METHODS if any(t in text for t in terms)), None)
    if not tip:
        return None
    result["answer"] = fact + "\n\nGợi ý trải nghiệm — " + tip
    result["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_VISIT_EXAMPLE"}
    return result if _enabled() else None


# Specific World Heritage property names, not city-wide aliases. Vietnamese
# names are corroborated by Cục Di sản văn hóa's official World Heritage list
# (https://dsvh.gov.vn/di-san-van-hoa-va-thien-nhien-the-gioi-1754).
# The dates themselves must always come from the currently approved ledger.
_HERITAGE = {
    "phố cổ hội an": ("948", "rec:a88e364283ff0feb5bd6", "Phố cổ Hội An", "dst:hoi-an"),
    "khu phố cổ hội an": ("948", "rec:a88e364283ff0feb5bd6", "Phố cổ Hội An", "dst:hoi-an"),
    "đô thị cổ hội an": ("948", "rec:a88e364283ff0feb5bd6", "Phố cổ Hội An", "dst:hoi-an"),
    "quần thể di tích cố đô huế": ("678", "dst:hue", "Quần thể di tích Cố đô Huế", "dst:hue"),
    "thánh địa mỹ sơn": ("949", "dst:my-son", "Thánh địa Mỹ Sơn", "dst:my-son"),
    "khu di tích chăm mỹ sơn": ("949", "dst:my-son", "Thánh địa Mỹ Sơn", "dst:my-son"),
}


def inscription_target(question):
    """Parse a single request about a UNESCO inscription date."""
    if not isinstance(question, str) or len(question) > 180:
        return None
    text = _fact_text(question)
    if re.search(r"[,;.!?]|\b(?:và|hay|hoặc|so sánh)\b", text):
        return None
    suffix = r"(?: (?:vào danh sách |là )?di sản(?: văn hóa)? thế giới)?"
    match = re.fullmatch(r"(.+?) được unesco (?:ghi danh|công nhận)" + suffix + r"(?: vào| từ)? (?:năm nào|khi nào)", text)
    if not match:
        match = re.fullmatch(r"(?:năm nào|khi nào) unesco (?:ghi danh|công nhận) (.+?)" + suffix, text)
    return match[1] if match else None


def reviewed_heritage_inscription(question, recognition, rows):
    if not _enabled():
        return None
    result = select_heritage_inscription(question, recognition, rows)
    return result if _enabled() else None


def select_heritage_inscription(question, recognition, rows):
    """Select from the supplied current claims without network or writes."""
    if (recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")):
        return None
    target = inscription_target(question)
    if not target:
        return None
    entities = recognition.get("entities") or []
    if not entities or any(not e.get("is_geographic") or
                           e.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"
                           for e in entities):
        return None
    ids = {e.get("entity_id") for e in entities}
    locality = re.fullmatch(r"(.+?) (?:ở|tại) (.+)", target)
    title = locality[1] if locality else target
    if locality and (title, locality[2]) != ("thành nhà hồ", "thanh hóa"):
        return None
    if title in _HERITAGE:
        number, eid, subject, parent = _HERITAGE[title]
        if len(entities) != 1 or not ids <= {eid, parent}:
            return None
    else:
        # Require a unique exact WHC subject in the current ledger, never an
        # overview or a generic province match. The year comes from evidence.
        rows = rows() if callable(rows) else rows
        candidates = [r for r in rows if isinstance(r, dict)
                      and r.get("topic_id") == "topic:16/inscription"
                      and _fact_text(r.get("heritage_subject")) == title]
        if len(candidates) != 1:
            return None
        candidate = candidates[0]
        subject, eid = candidate["heritage_subject"], candidate.get("entity_id")
        code = re.fullmatch(r"whc:unesco-([1-9][0-9]*):inscription",
                            str(candidate.get("knowledge_id", "")))
        if not code or not eid or candidate.get("entity") != subject:
            return None
        number = code[1]
        if locality:
            if (eid != "rec:13a136a0b4f20e3604ed"
                    or not ids <= {eid, "rec:2fa6d438d79eb4403b39"}):
                return None
        elif ids != {eid}:
            return None
    key = "whc:unesco-" + number + ":inscription"
    rows = rows() if callable(rows) else rows
    matching = [row for row in rows if isinstance(row, dict) and row.get("knowledge_id") == key]
    if len(matching) != 1:
        return None
    row = matching[0]
    if (row.get("entity_id") != eid or row.get("entity") != subject
            or row.get("heritage_subject") != subject
            or row.get("topic_id") != "topic:16/inscription"
            or row.get("domain") != "HERITAGE_INSCRIPTION"
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("publication_authorized") is not True
            or type(row.get("revision")) is not int or row["revision"] < 1
            or not isinstance(row.get("value"), str) or not row["value"].strip()):
        return None
    if not has_public_evidence(row):
        return None
    official = "https://whc.unesco.org/en/list/" + number
    if not any(url.rstrip("/") == official for url in claim_source_urls(row)):
        return None
    result = reviewed_answer(row)
    return result if result and traceable(result, row) else None


# Bind a narrowly scoped alias to the reviewed question, never to an answer.
_LOCAL_FACTS = (
    (r"quốc dân đại hội tân trào (?:diễn ra vào thời gian nào|họp ngày nào)",
     "quốc dân đại hội tân trào diễn ra vào thời gian nào", "topic:12", "HISTORY",
     "Tuyên Quang", "rec:b17486ba275f4c8d1038", ()),
    (r"đền thượng (?:ở|tại) phú thọ nằm ở đâu",
     "đền thượng ở phú thọ nằm ở đâu", "topic:21", "CULTURE",
     "Phú Thọ", "rec:073521106b76957a5fd3", ("đền",)),
)


def _fact_text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split()).rstrip("?.!")


def reviewed_local_fact(question, recognition, load_rows):
    """Only serve an exact, unique, approved current claim. No geographic inference."""
    if (not _enabled() or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or not isinstance(question, str) or len(question) > 180):
        return None
    text = _fact_text(question)
    for pattern, original, topic, domain, name, eid, markers in _LOCAL_FACTS:
        if not re.fullmatch(pattern, text):
            continue
        entities = recognition.get("entities") or []
        unresolved = tuple(recognition.get("unresolved_specific") or ())
        if unresolved and unresolved != markers:
            return None
        if len(entities) > 1 or any(
                not isinstance(e, dict) or e.get("entity_id") != eid or not e.get("is_geographic")
                or e.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION" for e in entities):
            return None
        rows = [r for r in load_rows() if isinstance(r, dict)
                and _fact_text(r.get("question")) == original]
        if len(rows) != 1:
            return None
        row = rows[0]
        if (row.get("entity_id") != eid or row.get("entity") != name
                or row.get("topic_id") != topic or row.get("domain") not in ("DESTINATION", domain)
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or not row.get("origin_candidate_ids") or row.get("related_entity_id")
                or type(row.get("revision")) is not int or row["revision"] < 1
                or not isinstance(row.get("value"), str) or not row["value"].strip()):
            return None
        try:
            if not has_public_evidence(row):
                return None
            result = reviewed_answer(row)
            return result if result and traceable(result, row) and _enabled() else None
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
    return None


# Cache only an index of the last immutable tuple returned by load_typed_claims.
# Always fetch the current tuple first. Never cache a user query or an answer.
_last_subject_index = (None, {})
_INTRO_SUBJECT = re.compile(
    r"(?:giới thiệu(?: cho (?:tôi|mình))?(?: về)?|cho (?:tôi|mình) biết về|"
    r"kể(?: cho (?:tôi|mình))? về|tôi muốn tìm hiểu về|thông tin về|"
    r"nói đôi nét về|bạn có thể giới thiệu về) (.+?)(?: được không| nhé| nha)?"
)


def _subject_key(text, locality):
    match = _INTRO_SUBJECT.fullmatch(_fact_text(text))
    if not match:
        return None
    # Keep the locality explicit. Only normalize the final locality preposition.
    named = re.fullmatch(r"(.+?) (?:ở|tại) " + re.escape(locality), match[1])
    return named[1] if named else None


def _subject_index(rows):
    global _last_subject_index
    previous, index = _last_subject_index
    if isinstance(rows, tuple) and previous is rows:
        return index
    index = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("origin_candidate_ids"):
            continue
        eid, place = row.get("entity_id"), _fact_text(row.get("entity"))
        if not isinstance(eid, str) or not place:
            continue
        question = _fact_text(row.get("question"))
        if not question.startswith("giới thiệu ") or len(question) > 180:
            continue
        subject = _subject_key(question, place)
        if subject:
            index.setdefault((eid, place, subject), []).append(row)
    if isinstance(rows, tuple):
        _last_subject_index = (rows, index)
    return index


def reviewed_subject(question, recognition, load_rows):
    """Resolve a reviewed title plus its explicit province without inferring a new POI."""
    if (not _enabled() or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or len(question) > 180):
        return None
    entities = recognition.get("entities") or ()
    if len(entities) != 1 or not isinstance(entities[0], dict):
        return None
    entity = entities[0]
    eid, place = entity.get("entity_id"), _fact_text(entity.get("name"))
    if (not entity.get("is_geographic") or not isinstance(eid, str) or not eid or not place
            or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    text = _fact_text(question)
    if _DYNAMIC.search(text):
        return None
    subject = _subject_key(text, place)
    markers = recognition.get("unresolved_specific") or []
    if (not subject or len(markers) > 1 or
            (markers and (not _fact_text(markers[0]) or
                          not subject.startswith(_fact_text(markers[0]) + " ")))):
        return None
    matches = _subject_index(load_rows()).get((eid, place, subject), ())
    if len(matches) != 1:
        return None
    row = matches[0]
    if (row.get("topic_id") not in {"topic:16", "topic:18", "topic:25", "topic:27"}
            or row.get("related_entity_id") or type(row.get("revision")) is not int
            or row["revision"] < 1 or not isinstance(row.get("value"), str)
            or not row["value"].strip() or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"):
        return None
    try:
        if not has_public_evidence(row):
            return None
        result = reviewed_answer(row)
        return result if result and traceable(result, row) and _enabled() else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def coastal_community_target(question, recognition):
    """Select community identity, separately from demographic measurements."""
    entities = recognition.get("entities") or []
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(entities) != 1
            or not entities[0].get("is_geographic") or len(question) > 180):
        return None
    place = _fact_text(entities[0].get("name"))
    pattern = r"(?:có thể tìm hiểu |nên tìm hiểu |tìm hiểu )?(?:cộng đồng (?:dân cư )?ven biển|làng chài) nào (?:ở|tại) "
    return entities[0] if place and re.fullmatch(pattern + re.escape(place), _fact_text(question)) else None


def reviewed_coastal_community(question, entity, load_rows):
    if not _enabled():
        return None
    result = select_coastal_community(question, entity, load_rows)
    return result if _enabled() else None


def select_coastal_community(question, entity, load_rows):
    """Select a current, reviewed claim for this place and exact question."""
    matches = [row for row in load_rows() if isinstance(row, dict)
               and row.get("entity_id") == entity["entity_id"]
               and _fact_text(row.get("entity")) == _fact_text(entity["name"])
               and row.get("topic_id") in {"topic:17", "topic:31"}
               and row.get("domain") == "PEOPLE" and row.get("related_entity_id") is None
               and _fact_text(row.get("question")) == _fact_text(question)]
    if len(matches) != 1:
        return None
    row = matches[0]
    if (row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or type(row.get("revision")) is not int or row["revision"] < 1
            or not isinstance(row.get("value"), str) or not row["value"].strip()
            or not has_public_evidence(row)):
        return None
    result = reviewed_answer(row)
    return result if result and traceable(result, row) else None


def unconfirmed_landmark_locality(question, recognition):
    """Avoid treating an unmatched locality qualifier as a second subject."""
    entities = recognition.get("entities") or []
    if len(entities) != 2 or recognition.get("purpose") != "LOOKUP":
        return False
    landmarks = [e for e in entities if e.get("entity_type") == "LANDMARK"
                 and e.get("recognition_status") == "NAME_REFERENCE"]
    localities = [e for e in entities if e.get("entity_type") in {"PROVINCE", "DESTINATION"}
                 and e.get("is_geographic")]
    if len(landmarks) != 1 or len(localities) != 1:
        return False
    name, place = (_fact_text(e.get("name")) for e in (landmarks[0], localities[0]))
    text = _fact_text(question)
    if not name or not place or re.search(r"[,;.!?]|\b(?:và|hay|hoặc|so sánh)\b", text):
        return False
    return bool(re.search(r"\b" + re.escape(name)
                          + r"(?: có nét gì nổi bật| có gì nổi bật)? (?:ở|tại) "
                          + re.escape(place) + r"\b", text))


def performance_target(question):
    """Recognize an explicit venue-and-ritual question before opening the ledger."""
    return re.fullmatch(
        r"((?:hát|múa|hò) [\w ]{1,45}?) (?:ở|tại) (.+?) (?:gắn với|có) "
        r"(?:không gian diễn xướng và nghi lễ|nghi lễ và không gian diễn xướng) nào",
        _fact_text(question),
    ) if isinstance(question, str) and len(question) <= 180 else None


def reviewed_performance_context(question, recognition, load_rows):
    """Only return an attested art form, venue and ritual in the same local claim."""
    if (not _enabled() or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or len(question) > 180):
        return None
    entities = recognition.get("entities") or []
    if len(entities) != 1 or not entities[0].get("is_geographic"):
        return None
    entity = entities[0]
    name, eid = _fact_text(entity.get("name")), entity.get("entity_id")
    if not name or not eid or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
        return None
    match = performance_target(question)
    if not match or match[2] != name:
        return None
    art = match[1]
    candidates = []
    for row in load_rows():
        if (row.get("entity_id") != eid or _fact_text(row.get("entity")) != name
                or row.get("domain") != "CULTURE" or row.get("topic_id") not in {"topic:18", "topic:22"}
                or row.get("related_entity_id")):
            continue
        value = _fact_text(row.get("value"))
        sentences = re.split(r"[.!?]", value)
        if all(any(term in sentence and re.search(r"\b" + re.escape(art) + r"\b", sentence)
                   for sentence in sentences) for term in ("không gian diễn xướng", "nghi lễ")):
            candidates.append(row)
    if len(candidates) != 1:
        return None
    row = candidates[0]
    if (row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or type(row.get("revision")) is not int or row["revision"] < 1
            or not has_public_evidence(row)):
        return None
    result = reviewed_answer(row)
    return result if result and traceable(result, row) and _enabled() else None


def craft_village_scope(question, recognition):
    """Bind an explicit locality and craft. No place guess or inferred POI."""
    if (not _enabled() or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or not isinstance(question, str) or len(question) > 180):
        return None
    entities = recognition.get("entities") or []
    if len(entities) != 1 or not isinstance(entities[0], dict):
        return None
    entity = entities[0]
    name, eid = _fact_text(entity.get("name")), entity.get("entity_id")
    if (not name or not eid or not entity.get("is_geographic")
            or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    text = _fact_text(question)
    if _DYNAMIC.search(text):
        return None
    place = r"(?:ở|tại) " + re.escape(name)
    ask = r"làng nào nổi tiếng (?:với|về) nghề làm ([^\W\d_]+(?: [^\W\d_]+){0,3})"
    for pattern in (place + r",? " + ask, ask + " " + place,
                    place + r",? nếu khách hỏi " + ask + r" thì tôi nên kể tên làng nào"):
        found = re.fullmatch(pattern, text)
        if found and not set(found[1].split()).intersection({"và", "hay", "hoặc", "ở", "tại"}):
            return eid, name, found[1]
    return None


def reviewed_craft_village(scope, load_rows):
    if not scope or not _enabled():
        return None
    eid, name, craft = scope
    # Require a positive assertion in a single sentence about that village craft.
    assertion = re.compile(r"\blàng nổi tiếng (?:với|về) nghề làm " + re.escape(craft) + r"[.!]?$")
    matches = []
    for row in load_rows():
        if (not isinstance(row, dict) or row.get("entity_id") != eid
                or _fact_text(row.get("entity")) != name or row.get("topic_id") != "topic:25"
                or row.get("domain") != "CULTURE" or row.get("related_entity_id")
                or not row.get("origin_candidate_ids")
                or _subject_key(row.get("question"), name) != "làng nghề"):
            continue
        value = _fact_text(row.get("value"))
        for sentence in re.split(r"[.!?]", value):
            if (assertion.search(sentence.strip()) and not re.search(
                    r"\b(?:không|chưa|chẳng|đâu phải|từng|có thể)\b", sentence)):
                matches.append(row)
                break
    if len(matches) != 1:
        return None
    row = matches[0]
    if (row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or type(row.get("revision")) is not int or row["revision"] < 1
            or not has_public_evidence(row)):
        return None
    result = reviewed_answer(row)
    return result if result and traceable(result, row) and _enabled() else None
