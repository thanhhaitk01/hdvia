"""One bounded second lookup after a miss. No writes or recursive answers."""
import os
import re
import unicodedata
from datetime import date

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
        result = select_landmark_title(text, recognition, rows)
        return result if _enabled() else None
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


def select_landmark_title(question, recognition, rows):
    """Only the original approved destination title can use this architecture index."""
    text = " ".join(unicodedata.normalize("NFC", question).split())
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(question) > 180 or _DYNAMIC.search(text)
            or not re.fullmatch(r".+ có (?:nét )?gì nổi bật[?]?", text, re.I)):
        return None
    entities = recognition.get("entities") or []
    if len(entities) != 1:
        return None
    entity_id = entities[0].get("entity_id") or ""
    if not entity_id.startswith("poi:"):
        return None
    key = text.rstrip("?").casefold()
    matches = [x for x in rows if isinstance(x, dict) and x.get("entity_id") == entity_id
               and isinstance(x.get("question"), str)
               and " ".join(unicodedata.normalize("NFC", x["question"]).split()).rstrip("?").casefold() == key]
    if len(matches) != 1:
        return None
    x = matches[0]
    if (x.get("domain") != "DESTINATION" or x.get("topic_id") != "topic:27"
            or x.get("related_entity_id") is not None
            or (entities[0].get("name") and _fact_text(entities[0]["name"]) != _fact_text(x.get("entity")))
            or x.get("publication_authorized") is not True
            or x.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or x.get("status") != "VERIFIED" or not x.get("origin_candidate_ids")
            or not x.get("knowledge_id") or not x.get("revision") or not x.get("entity")
            or not isinstance(x.get("value"), str) or not x["value"].strip()):
        return None
    try:
        from learning_recheck import village_context_matches
        if not village_context_matches(x):
            return None
        result = reviewed_answer(x) if has_public_evidence(x) else None
        if result and traceable(result, x):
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
    if (row.get("entity") != subject or row.get("related_entity_id") or row.get("answer_scope")
            or not isinstance(fact, str) or not fact.strip()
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
    if primary == "ARCHITECTURE":
        # An overview may give a useful example. It does not establish
        # coverage of the requested architectural or landscape survey.
        result.update(data_status="PARTIAL", scope_incomplete=True,
                      answer_scope_gaps=["đặc điểm kiến trúc hoặc cảnh quan"],
                      answer=result["answer"] + "\n\nTư liệu này chỉ giới thiệu một ví dụ. "
                             "Cần thêm dữ kiện để mô tả đầy đủ đặc điểm của " + name + ".")
    result["answer_recovery"] = {"state": "RECOVERED", "method": "REVIEWED_VISIT_EXAMPLE"}
    return result if _enabled() else None


# Only a genuine alternative ("architecture OR landscape") permits a
# reviewed example from either category. Never relax a pure architecture,
# conjunctive, comparison, safety, price, or site-specific request.
_ALTERNATIVE_FEATURE = re.compile(
    r"(?:những )?(?:đặc điểm )?kiến trúc(?:/| hoặc )cảnh quan"
    r"(?: đáng chú ý| nổi bật)? (?:ở |của |tại )?@(?: là gì| có gì nổi bật)?")
_STRUCTURAL_FEATURE = re.compile(
    r"\b(?:kiến trúc|mặt kính|mặt ngoài|vì kèo|thanh gỗ|đỉnh tháp|cầu thang|"
    r"trục thần đạo|công trình phòng thủ|nóc nhà|trang trí trên nóc)\b", re.I)
_NAMED_FEATURE = re.compile(r"\b(?:bảo tàng|nhà cổ|nhà thờ|công trình|đền|tháp|lăng|chùa)\b", re.I)


def reviewed_feature_example(question, recognition, rows, confirm):
    """Return a sourced, explicitly incomplete example, not a city-wide claim."""
    from knowledge_claims import validate_ledger_record
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or recognition.get("unresolved_geographic_mentions")
            or len(recognition.get("entities", [])) != 1 or len(question) > 160 or "@" in question):
        return None
    entity = recognition["entities"][0]
    name, eid = entity.get("name"), entity.get("entity_id")
    if (not isinstance(name, str) or not name or not eid
            or entity.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE"}
            or entity.get("is_geographic") is not True):
        return None
    q = " ".join(unicodedata.normalize("NFC", question).casefold().split()).rstrip("?.!")
    if q.count(name.casefold()) != 1 or not _ALTERNATIVE_FEATURE.fullmatch(q.replace(name.casefold(), "@")):
        return None

    def approved(row, expected_id, subject):
        try:
            validate_ledger_record(row)
            return (row.get("entity_id") == expected_id and row.get("entity") == subject
                    and not row.get("related_entity_id") and not row.get("answer_scope")
                    and row.get("publication_authorized") is True
                    and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                    and type(row.get("revision")) is int and row.get("revision") > 0
                    and isinstance(row.get("value"), str) and bool(row["value"].strip())
                    and has_public_evidence(row))
        except (KeyError, TypeError, ValueError, AttributeError):
            return False

    # A registered attraction is a named example, NOT an alias for its city.
    # Only the already reviewed exact attraction overview is eligible.
    target, subject, focus = _SIGHTS.get(eid, (eid, name, name))
    linked = [r for r in rows if r.get("entity_id") == target and r.get("topic_id") == "overview"]
    chosen = None
    if eid != target and len(linked) == 1:
        row = linked[0]
        if (approved(row, target, subject) and row.get("domain") == "DESTINATION"
                and focus.casefold() in row["value"].casefold()
                and re.search(r"\b(?:kiến trúc|cảnh quan|đá vôi|đá cẩm thạch)\b", row["value"], re.I)):
            chosen = row
    if chosen is None:
        # An older DESTINATION label is not proof of architecture in general.
        # Admit only one exact locality's explicitly named structural example
        # from topic:27, where the reviewed question AND answer name a site.
        direct = [r for r in rows if r.get("entity_id") == eid and r.get("topic_id") == "topic:27"]
        if len(direct) != 1:
            return None
        row = direct[0]
        title = row.get("question")
        if (not approved(row, eid, name) or row.get("domain") not in {"ARCHITECTURE", "DESTINATION"}
                or not isinstance(title, str) or not row.get("origin_candidate_ids")
                or name.casefold() not in title.casefold() or name.casefold() not in row["value"].casefold()
                or not _NAMED_FEATURE.search(title) or not _NAMED_FEATURE.search(row["value"])
                or not _STRUCTURAL_FEATURE.search(row["value"])):
            return None
        chosen = row
    try:
        result = reviewed_answer(chosen)
        if not result or not traceable(result, chosen):
            return None
        ev, = result["knowledge_evidence"]
        if not confirm(chosen["entity_id"], chosen["topic_id"], ev):
            return None
    except (KeyError, TypeError, ValueError, AttributeError, RuntimeError, OSError):
        return None
    result.update(answer="Ví dụ: " + chosen["value"]
                         + "\n\nĐây là ví dụ cụ thể, chưa đủ để khái quát toàn bộ kiến trúc hoặc cảnh quan của " + name + ".",
                  data_status="PARTIAL", scope_incomplete=True,
                  answer_scope_gaps=["Tổng quan kiến trúc hoặc cảnh quan của toàn địa điểm"],
                  scope_resolution={"state":"REVIEWED_NAMED_FEATURE_EXAMPLE","new_identity_created":False},
                  adaptive_route={"strategy":"NAMED_FEATURE_ALTERNATIVE","previous_status":"UNKNOWN",
                                  "jobs":1,"additional_plans":1,"new_identity_created":False})
    return result


# A genuine person OR community question can be addressed with one
# explicitly identified community. A trade, a building, a decision or a
# mere mention of a place does not by itself identify a community.
_COMMUNITY_ALTERNATIVE = re.compile(
    r"(?:những )?nhân vật hoặc cộng đồng(?: quan trọng| tiêu biểu)? nào (?:gắn với|ở|tại) @")
# The proper name is case-sensitive, unlike the Vietnamese occupational
# prefix. The same named group must occur in both reviewed question and fact.
_UPPER_VI = "A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
_PROPER_TOKEN = rf"[{_UPPER_VI}][\w-]*"
_COMMUNITY_NAME = re.compile(
    r"(?i:\b(người dân làng biển|ngư dân|thợ tranh(?: làng)?|thợ dệt|"
    r"người trồng (?:rau|hoa)(?: ở)?|nghệ nhân(?: phường Xoan)?|người)) "
    rf"({_PROPER_TOKEN}(?: {_PROPER_TOKEN}){{0,3}})")
_COMMUNITY_ACTIVITY = re.compile(
    r"\b(?:làm nghề|nghề dệt|đánh bắt|chế biến|in nét|tô màu|tạo các hoa văn|"
    r"trồng rau|bón cho rau|ghép giống|hướng dẫn học viên|chèo đò)\b", re.I)


def reviewed_community_example(question, recognition, rows, confirm):
    """Recover one reviewed named community, without ranking or extrapolation."""
    from knowledge_claims import validate_ledger_record
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or recognition.get("unresolved_geographic_mentions")
            or len(recognition.get("entities", [])) != 1 or len(question) > 160 or "@" in question):
        return None
    entity = recognition["entities"][0]
    name, eid = entity.get("name"), entity.get("entity_id")
    if (not isinstance(name, str) or not name or not eid
            or entity.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE"}
            or entity.get("is_geographic") is not True):
        return None
    q = " ".join(unicodedata.normalize("NFC", question).casefold().split()).rstrip("?.!")
    if q.count(name.casefold()) != 1 or not _COMMUNITY_ALTERNATIVE.fullmatch(q.replace(name.casefold(), "@")):
        return None
    by_topic = {}
    for row in rows:
        if row.get("entity_id") == eid:
            by_topic.setdefault(row.get("topic_id"), []).append(row)
    for key in sorted(by_topic, key=str):
        same = by_topic[key]
        if len(same) != 1:
            continue
        row = same[0]
        try:
            validate_ledger_record(row)
            title, fact = row.get("question"), row.get("value")
            if (row.get("entity") != name or row.get("domain") != "PEOPLE" or row.get("answer_scope")
                    or row.get("related_entity_id") or row.get("publication_authorized") is not True
                    or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                    or type(row.get("revision")) is not int or row["revision"] <= 0
                    or not row.get("origin_candidate_ids") or not has_public_evidence(row)
                    or not isinstance(title, str) or not isinstance(fact, str)):
                continue
            def describes_group(sentence):
                if (not re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", sentence, re.I)
                        or not _COMMUNITY_ACTIVITY.search(sentence)):
                    return False
                for prefix, group in _COMMUNITY_NAME.findall(sentence):
                    if (group.casefold() == name.casefold()
                            or not re.search(r"(?<!\w)" + re.escape(group) + r"(?!\w)", title, re.I)):
                        continue
                    # Bare 'người [name]' can describe a person rather than
                    # a community. Require a reviewed explicit group scope.
                    if prefix.casefold() == "người" and not re.search(
                            r"\bcộng đồng người " + re.escape(group) + r"(?!\w)",
                            str(row.get("scope") or ""), re.I):
                        continue
                    return True
                return False
            if not any(describes_group(sentence) for sentence in re.split(r"(?<=[.!?;])\s+", fact)):
                continue
            result = reviewed_answer(row)
            if not result or not traceable(result, row):
                continue
            ev, = result["knowledge_evidence"]
            if not confirm(eid, key, ev):
                continue
        except (KeyError, TypeError, ValueError, AttributeError, RuntimeError, OSError):
            continue
        result.update(answer="Ví dụ về cộng đồng địa phương: " + fact
                             + "\n\nChưa đủ dữ liệu để tổng hợp hoặc xếp hạng các nhân vật và cộng đồng của " + name + ".",
                      data_status="PARTIAL", scope_incomplete=True,
                      answer_scope_gaps=["Tổng quan các nhân vật và cộng đồng địa phương"],
                      scope_resolution={"state":"REVIEWED_NAMED_COMMUNITY_EXAMPLE","new_identity_created":False},
                      adaptive_route={"strategy":"NAMED_COMMUNITY_ALTERNATIVE","previous_status":"UNKNOWN",
                                      "jobs":1,"additional_plans":1,"new_identity_created":False})
        return result
    return None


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


# Short catalogue labels and complete WHC property names have the same
# identity only for these explicit bindings. Components are never aliases.
_WHC_PROPERTIES = {
    "1328": ("rec:f6b64b02f16bd5dde164", "Hoàng thành Thăng Long", "Khu trung tâm Hoàng thành Thăng Long – Hà Nội"),
    "1438": ("rec:31276d8c0860d96fe2e0", "Tràng An", "Quần thể danh thắng Tràng An"),
    "1732": ("rec:50358c62107817b9cc64", "Yên Tử", "Quần thể di tích và danh thắng Yên Tử – Vĩnh Nghiêm – Côn Sơn, Kiếp Bạc"),
    "951": ("dst:phong-nha", "Phong Nha – Kẻ Bàng", "Vườn quốc gia Phong Nha – Kẻ Bàng"),
}
_HERITAGE.update({name.casefold(): (code, eid, label, eid)
                  for code, (eid, label, full) in _WHC_PROPERTIES.items() for name in (label, full)})

_HERITAGE_LOCALITY_LABEL = {"678": "Huế", "949": "Mỹ Sơn"}
_WHC_INSCRIPTION_ID = re.compile(r"whc:unesco-([1-9][0-9]*):inscription")
_INSCRIPTION_VERB = r"(?:ghi danh|công nhận|ghi vào|đưa|xếp)"
_INSCRIPTION_LIST = r"(?: (?:vào danh sách |là )?di sản(?: văn hóa)? thế giới)?"


def _property_text(text):
    return re.sub(r"\s*[-–—]\s*", " – ", _fact_text(text))


def _plain_vietnamese(text):
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).replace("đ", "d")


def _canonical_property(site):
    """Expand only registered property names, never a bare city name."""
    names = set()
    for title, (_, _, official, _) in _HERITAGE.items():
        aliases = {title, title.removeprefix("quần thể di tích "), title.replace(" – ", " ")}
        if any(site in (name, _plain_vietnamese(name)) for name in aliases):
            names.add(official)
    return _property_text(next(iter(names))) if len(names) == 1 else site


def _inscription_request(question):
    """Parse a single date question or an explicit year to check."""
    if not isinstance(question, str) or len(question) > 180:
        return None
    text = _property_text(question)
    # Only strip accents from the grammar for an unaccented request. Keep
    # punctuation, negation checks and the original reviewed text intact.
    plain = text.replace("–", "-").isascii()
    excluded = r"[,;.!?]|\b(?:và|hay|hoặc|so sánh|chưa|không)\b"

    def match_title(pattern):
        match = re.fullmatch(_plain_vietnamese(pattern) if plain else pattern, text)
        if match and not re.search(_plain_vietnamese(excluded) if plain else excluded, match[1]):
            return match

    tail = r"(?: vào| từ)? (?:năm nào|năm bao nhiêu|khi nào)"
    patterns = (
        r"(.+?) được unesco " + _INSCRIPTION_VERB + _INSCRIPTION_LIST + tail,
        r"(?:năm nào|năm bao nhiêu|khi nào) unesco " + _INSCRIPTION_VERB + r" (.+?)" + _INSCRIPTION_LIST,
        r"unesco " + _INSCRIPTION_VERB + r" (.+?)" + _INSCRIPTION_LIST + tail,
    )
    for pattern in patterns:
        if match := match_title(pattern):
            return match[1], None
    confirmations = (
        r"(.+?) được unesco " + _INSCRIPTION_VERB + _INSCRIPTION_LIST
        + r"(?: vào| từ)? năm ([12]\d{3}),? (?:đúng|phải) không",
        r"unesco " + _INSCRIPTION_VERB + r" (.+?)" + _INSCRIPTION_LIST
        + r" có phải(?: vào| từ)? năm ([12]\d{3}) không",
        r"unesco " + _INSCRIPTION_VERB + r" (.+?)" + _INSCRIPTION_LIST
        + r"(?: vào| từ)? năm ([12]\d{3}),? (?:đúng|phải) không",
    )
    for pattern in confirmations:
        if match := match_title(pattern):
            return match[1], match[2]
    return None


def inscription_target(question):
    request = _inscription_request(question)
    return request[0] if request else None


def unverified_heritage_premise(question):
    if not isinstance(question, str) or len(question) > 240:
        return None
    text = _fact_text(question)
    if (re.search(r"\b(?:unesco|di sản(?: văn hóa)? thế giới)\b", text)
            and re.search(r"\b(?:chưa|không) (?:được )?(?:unesco )?(?:ghi danh|công nhận)\b", text)):
        return "Chưa có đủ căn cứ xác nhận mệnh đề phủ định về việc UNESCO ghi danh. Cần đối chiếu hồ sơ của đúng di sản."
    if any(re.fullmatch(re.escape(title) + r" (?:được )?xây dựng(?: vào| từ)? (?:năm nào|năm bao nhiêu|khi nào|bao giờ)", text)
           for title in _HERITAGE):
        return "Chưa có đủ nguồn xác nhận mốc xây dựng theo phạm vi bạn hỏi. Năm UNESCO ghi danh là một mốc khác."
    return None


def reviewed_heritage_inscription(question, recognition, rows):
    if not _enabled():
        return None
    result = select_heritage_inscription(question, recognition, rows)
    return result if _enabled() else None


def _affirmative_inscription(value, names):
    """Read an affirmative inscription date tied to this exact property."""
    property_names = "(" + "|".join(re.escape(name) for name in sorted(names)) + ")"
    inscription_date = r"(?: vào| từ)? năm ([1-9][0-9]{3})"
    statement = re.compile(
        r"(?:" + property_names + r" (?:đã )?được unesco " + _INSCRIPTION_VERB
        + r"|unesco (?:đã )?" + _INSCRIPTION_VERB + " " + property_names + ")"
        + _INSCRIPTION_LIST + inscription_date
    )
    statements = {}
    for sentence in _evidence_sentences(value):
        clause = _property_text(sentence.rstrip("！？。；;"))
        corrective = re.search(r"\b(?:đính chính|sửa lại|thay cho|thu hồi|cải chính)\b", clause)
        if corrective:
            return None
        if match := statement.fullmatch(clause):
            if "?" in sentence or "？" in sentence:
                return None
            statements.setdefault(match[3], (sentence, match[1] or match[2]))
        elif re.search(r"\b(?:unesco|ghi danh)\b", clause) and (
                re.search(r"\b(?:không|chưa|chẳng|dự kiến|có thể)\b", clause)
                or sentence.endswith(("?", "？"))):
            # A typed inscription row with a denial or correction is not an
            # affirmative source of record, even if one sentence parses.
            return None
    if len(statements) == 1:
        (year, (fact, property_name)), = statements.items()
        if 1978 <= int(year) <= date.today().year:
            return year, fact, property_name
    return None


def _approved_inscription(row, entity_id, subject, number):
    official = "https://whc.unesco.org/en/list/" + number
    registered = _WHC_PROPERTIES.get(number)
    if registered and registered[:2] != (entity_id, subject):
        return False
    return (row.get("entity_id") == entity_id
            and row.get("entity") in (subject, _HERITAGE_LOCALITY_LABEL.get(number, subject))
            and row.get("heritage_subject") == subject
            and row.get("topic_id") == "topic:16/inscription"
            and row.get("domain") == "HERITAGE_INSCRIPTION"
            and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
            and row.get("publication_authorized") is True
            and type(row.get("revision")) is int and row["revision"] >= 1
            and has_public_evidence(row)
            and all(url in (official, official + "/") for url in claim_source_urls(row)))


def select_heritage_inscription(question, recognition, rows):
    """Select from the supplied current claims without network or writes."""
    if (recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")):
        return None
    request = _inscription_request(question)
    if not request:
        return None
    target, stated_year = request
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
    known = _HERITAGE.get(title)
    if not known and not locality:
        known = _HERITAGE.get(_canonical_property(title))
    if known:
        number, eid, subject, parent = known
        if len(entities) != 1 or not ids <= {eid, parent}:
            return None
    rows = tuple(rows() if callable(rows) else rows)
    if not known:
        # Require a unique exact WHC subject in the current ledger, never an
        # overview or a generic province match. The year comes from evidence.
        candidates = [(r, code[1]) for r in rows if isinstance(r, dict)
                      and _property_text(r.get("heritage_subject")) == title
                      and (code := _WHC_INSCRIPTION_ID.fullmatch(str(r.get("knowledge_id", ""))))
                      and _approved_inscription(r, r.get("entity_id"), r["heritage_subject"], code[1])]
        if len(candidates) != 1:
            return None
        candidate, number = candidates[0]
        subject, eid = candidate["heritage_subject"], candidate["entity_id"]
        if locality:
            if (eid != "rec:13a136a0b4f20e3604ed"
                    or not ids <= {eid, "rec:2fa6d438d79eb4403b39"}):
                return None
        elif ids != {eid}:
            return None
    key = "whc:unesco-" + number + ":inscription"
    matching = [row for row in rows if isinstance(row, dict) and row.get("knowledge_id") == key]
    if len(matching) != 1 or not _approved_inscription(matching[0], eid, subject, number):
        return None
    row = matching[0]
    names = {_property_text(subject), *(alias for alias, spec in _HERITAGE.items() if spec[2] == subject)}
    inscription = _affirmative_inscription(row.get("value"), names)
    if not inscription:
        return None
    year, fact, property_name = inscription
    # Compare all approved claims with the same identity and WHC evidence.
    # Different IDs or higher revisions do not resolve a disagreement.
    if any(
            isinstance(other, dict) and other is not row and _approved_inscription(other, eid, subject, number)
            and (_affirmative_inscription(other.get("value"), names) or (None,))[0] != year for other in rows
    ):
        return None
    result = reviewed_answer(row)
    if not result or not traceable(result, row):
        return None
    # The downstream date check binds to the exact name in the certificate.
    registered = _WHC_PROPERTIES.get(number)
    certificate = registered[2] if registered and registered[2].casefold() == property_name else subject
    result["knowledge_evidence"][0].update(subject=certificate, fact=fact)
    prefix = "" if not stated_year else "Đúng. " if stated_year == year else "Không đúng. "
    result["answer"] = prefix + fact
    return result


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


def _evidence_sentences(value):
    if not isinstance(value, str):
        return []
    return [part.strip() for part in re.findall(r"[^.!?;！？。；]+[.!?;！？。；]*", value) if part.strip()]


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
        from reviewed_static_fields import museum_intro, direct_museum_evidence
        if museum_intro(row) and not direct_museum_evidence(row, recognition):
            return None
        result = reviewed_answer(row)
        return result if result and traceable(result, row) and _enabled() else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def coastal_production_request(question):
    from answer_focus import prepared_phrase_matcher

    matches = prepared_phrase_matcher(question)
    return matches("làng chài nào") and matches("làm nước mắm", "sản xuất nước mắm", "nghề làm mắm")


_SEAT = r"(?:ghế ngồi|chỗ ngồi|ghế nghỉ(?: chân)?)"
_IN_SITE = r"(?:hai bên cầu|trên cầu|trong cầu|trên lối đi của cầu)"
_SEATING_QUALIFIERS = (
    ("sức chứa hoặc số ghế", ("bao nhiêu", "cùng lúc", "sức chứa")),
    ("chất liệu ghế", ("bằng đá", "bằng gỗ", "bằng kim loại", "chất liệu")),
    ("khả năng tiếp cận", ("người khuyết tật", "xe lăn", "tiếp cận")),
    ("chỗ ngồi dành riêng", ("dành riêng", "người lớn tuổi", "người cao tuổi")),
    ("chỗ sạc", ("chỗ sạc", "ổ sạc", "ổ điện")),
    ("phí sử dụng", ("miễn phí", "trả phí", "có phí")),
    ("mái che hoặc chỗ tránh mưa", ("mái che", "tránh mưa")),
    ("chỗ ngồi khi trời mưa", ("ngày mưa", "trời mưa", "khi mưa")),
    ("chỗ ngồi cho trẻ em", ("trẻ em", "trẻ nhỏ")),
    ("dịch vụ bán nước", ("bán nước",)),
    ("thời điểm được hỏi", ("về đêm", "ban đêm", "hôm nay", "hiện nay", "sau khi")),
)


def _current_seat_statement(statement, name):
    """Admit an explicit current seating statement bound to the on-site subject."""
    from knowledge_recognition import normalize

    if not isinstance(statement, str) or any(mark in statement for mark in "?!;？；"):
        return False
    text = normalize(statement)
    verb = r"(?:không )?có (?:bố trí )?"
    subject = re.escape(normalize(name))
    # The full proposition must bind the seats to the site, rather than
    # accepting an arbitrary sentence mentioning seats under this record ID.
    return bool(re.fullmatch(
        rf"(?:{subject} {verb}{_SEAT}(?: (?:ở )?{_IN_SITE})?|"
        rf"{_IN_SITE} {verb}{_SEAT}|"
        rf"(?:tư liệu|hồ sơ)(?: thử)? xác nhận {_SEAT} (?:ở )?{_IN_SITE})"
        r"(?: cho (?:khách|du khách))?", text))


def _seating_gaps(question, recognition):
    from answer_focus import prepared_phrase_matcher
    from knowledge_recognition import normalize

    words = normalize(question, fold=True).split()
    for span in reversed(recognition["mention_spans"]):
        del words[span["start"]:span["end"]]
    request = " ".join(words)
    if re.fullmatch(
        r"(?:(?:o|tai|(?:du )?khach (?:di )?qua|khi tham quan) )?"
        r"co (?:ghe ngoi|cho ngoi|ghe nghi(?: chan)?)(?: cho (?:du )?khach)?"
        r"(?: hay)?(?: khong| chu)?(?: a| vay| nhi)?", request
    ):
        return []
    matches = prepared_phrase_matcher(request)
    gaps = [label for label, cues in _SEATING_QUALIFIERS if matches(*cues)]
    capacity = _SEATING_QUALIFIERS[0][0]
    if re.search(r"\b(?:\d+|(?:mot|hai|ba|bon|nam|sau|bay|tam|chin) (?:tram|chuc|muoi)) "
                 r"(?:khach|nguoi|ghe|cho)\b", request) and capacity not in gaps:
        gaps.insert(0, capacity)
    if re.search(r"\b(?:sau|truoc|luc|tu) \d{1,2} gio\b", request):
        label = _SEATING_QUALIFIERS[-1][0]
        if label not in gaps:
            gaps.append(label)
    return gaps or ["điều kiện cụ thể trong câu hỏi"]


def reviewed_visitor_seating(question, recognition, entity, rows):
    """Use seating excerpts bound to the exact site and published revision."""
    from knowledge_synthesis import collect_facet

    matching = [row for row in rows if row.get("entity_id") == entity["entity_id"]
                and _fact_text(row.get("entity")) == _fact_text(entity["name"])
                and row.get("topic_id") == "topic:27" and row.get("domain") == "ARCHITECTURE"
                and row.get("publication_authorized") is True
                and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                and type(row.get("revision")) is int and row["revision"] > 0
                and row.get("status") == "VERIFIED" and has_public_evidence(row)
                and row.get("architecture_annotations")]
    facts, conflicts = collect_facet(matching, lambda row: row.get("value"), "topic:27")
    if conflicts:
        return None
    seats = [fact for fact in facts if fact["slot"].split(":")[1:2] in (["seat"], ["seats"], ["seating"])
             and _current_seat_statement(fact["value"], entity["name"])
             and fact["source_urls"] and fact["claim_revisions"]]
    if len(seats) != 1:
        return None
    fact = seats[0]
    evidence = {**fact, "fact": fact["value"], "status": "VERIFIED", "subject": entity["name"],
                "entity_id": entity["entity_id"], "claim_key": "topic:27"}
    gaps = _seating_gaps(question, recognition)
    answer = f"{entity['name']}: {fact['value']}"
    if gaps:
        answer += "\nChưa có đủ chứng cứ để xác nhận thêm về " + ", ".join(gaps) + "."
    return {"answer": answer, "data_status": "PARTIAL" if gaps else "VERIFIED",
            "confidence": "MEDIUM" if gaps else "HIGH", "sources": fact["source_urls"],
            "knowledge_evidence": [evidence], **({"answer_scope_gaps": gaps} if gaps else {})}


def coastal_community_target(question, recognition):
    """Select community identity, separately from demographic measurements."""
    entities = recognition.get("entities") or []
    if coastal_production_request(question):
        # In a question asking which community, “làng chài” is the type sought.
        entities = [entity for entity in entities if _fact_text(entity.get("name")) != "làng chài"]
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(entities) != 1
            or not entities[0].get("is_geographic") or len(question) > 180):
        return None
    place = _fact_text(entities[0].get("name"))
    if coastal_production_request(question):
        from answer_focus import request_phrase

        return entities[0] if place and request_phrase(question, "của " + place, "ở " + place, "tại " + place) else None
    return entities[0] if _coastal_scope(question, place) else None


def _coastal_scope(question, place):
    """Match only the same place and kind of community, with optional polite framing."""
    from knowledge_recognition import fishing_village_request

    text = _fact_text(question)
    if not place or len(text) > 180:
        return None
    match = re.fullmatch(r"(?:có thể tìm hiểu |nên tìm hiểu |tìm hiểu )?"
                         r"(cộng đồng (?:dân cư )?ven biển|làng chài) nào (?:ở|tại) " + re.escape(place), text)
    if match:
        return match[1].replace("dân cư ", "")
    # A recommendation or a superlative needs evidence for that exact request.
    # A plain village identity, or a different recommendation, cannot supply it.
    return fishing_village_request(text, place)


def _archipelago_location_match(question, entity):
    """Allow plain Vietnamese in the request only, never in the relation proof."""
    from knowledge_recognition import normalize

    if entity.get("entity_type") != "ARCHIPELAGO":
        return None
    subject = normalize(entity["name"], fold=True)
    # Match an open location question only. Named alternatives and other
    # administrative levels require separate evidence.
    where = r"(?:nam )?(?:o|tai)"
    level = r"(?:dia phuong|tinh|thanh pho|tinh thanh|tinh (?:(?:hay|hoac) )?thanh pho)"
    lookup = rf" (?:{where} dau|(?:thuoc|{where}) (?P<level>{level}) nao)(?: vay| nhi| a)?"
    return re.fullmatch(re.escape(subject) + lookup, normalize(question, fold=True)) if subject else None


def archipelago_location_question(question, entity):
    return _archipelago_location_match(question, entity) is not None


# Extra denial forms only veto a matching, traceable administrative relation.
# They never expand the affirmative wording eligible to answer a question.
_ARCHIPELAGO_NOUN = r"(?:một )?(?:quần đảo|cụm đảo)"
_ARCHIPELAGO_LOCATION = (
    r"(?:(?:thuộc|ở|tại|nằm ở|nằm tại|nằm trong|trực thuộc)"
    r"(?: (?:địa phận|địa bàn|vùng biển)(?: của)?)?|nằm trên địa bàn(?: của)?)"
)
_ARCHIPELAGO_AFFIRMATION = rf"(?:là {_ARCHIPELAGO_NOUN} )?{_ARCHIPELAGO_LOCATION}"
_ARCHIPELAGO_PRESENT = r"(?:hiện(?: tại| nay)?|nay|bây giờ)"
_ARCHIPELAGO_DENIAL = (
    rf"(?:là {_ARCHIPELAGO_NOUN} )?"
    r"(?:(?:không|chẳng|chả)(?: hề)?(?: còn)?|chưa(?: từng| bao giờ)?|đâu có) "
    rf"(?:phải )?(?:là {_ARCHIPELAGO_NOUN} )?"
    rf"(?:{_ARCHIPELAGO_LOCATION}|thuộc về|thuộc quyền quản lý hành chính của"
    r"|(?:nằm trong|thuộc) (?:phạm vi|địa giới) hành chính(?: của)?)"
)


def select_archipelago_location(question, entity, load_rows):
    """Read the exact reviewed archipelago-to-province relation."""
    from province_data import CURRENT_BY_CODE

    lookup = _archipelago_location_match(question, entity)
    if not lookup:
        return None
    subject = _fact_text(entity["name"])
    label = re.escape(subject)
    # A present-time marker may qualify a veto, never a new positive answer.
    denial_subject = rf"(?:{_ARCHIPELAGO_PRESENT},? {label}|{label}(?: {_ARCHIPELAGO_PRESENT})?)"
    relation = (rf"(?:{label} {_ARCHIPELAGO_AFFIRMATION}|"
                rf"(?P<denied>{denial_subject} {_ARCHIPELAGO_DENIAL})) ")

    matches = []
    denied_parents = set()
    for row in load_rows():
        if (row.get("entity_id") != entity["entity_id"] or _fact_text(row.get("entity")) != subject
                or row.get("topic_id") not in {"topic:01", "topic:14"}
                or row.get("domain") not in {"GEOGRAPHY", "ADMIN"}
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or not has_public_evidence(row)):
            continue
        parent = str(row.get("related_entity_id") or "")
        province = CURRENT_BY_CODE.get(parent.removeprefix("adm:")) if parent.startswith("adm:") else None
        if not province:
            continue
        name = re.sub(r"^(?:tỉnh|thành phố) ", "", _fact_text(province["name"]))
        qualifier = r"(?:thành phố |tp |tp\. ?)?" if province["type"] == "thành phố" else r"(?:tỉnh )?"
        value = row.get("value")
        if not isinstance(value, str) or re.search(r"[?？]", value):
            continue
        statement = re.fullmatch(relation + qualifier + re.escape(name) + r"(?:, việt nam)?",
                                 _fact_text(value))
        if not statement:
            continue
        result = reviewed_answer(row)
        if not result or not traceable(result, row):
            continue
        if statement["denied"]:
            denied_parents.add(parent)
        else:
            matches.append((parent, row["knowledge_id"], result))
    parents = {parent for parent, _, _ in matches}
    if len(parents) != 1 or parents & denied_parents:
        return None
    # Check the requested level after resolving conflicts across all parents.
    parent_code = matches[0][0].removeprefix("adm:")
    if lookup["level"] == "thanh pho" and CURRENT_BY_CODE[parent_code]["type"] != "thành phố":
        return None
    from qa.frozen_answer_scope import stopped_reference_answer, stopped_review_enabled

    ordered = [result for _, _, result in sorted(matches, key=lambda match: match[1])]
    if stopped_review_enabled():
        ordered = [result for candidate in ordered if (result := stopped_reference_answer(candidate))]
    if not ordered:
        return None
    return {**ordered[0], "sources": list(dict.fromkeys(url for item in ordered for url in item["sources"])),
            "knowledge_evidence": [row for item in ordered for row in item["knowledge_evidence"]]}


def reviewed_coastal_community(question, entity, load_rows):
    if not _enabled():
        return None
    result = select_coastal_community(question, entity, load_rows)
    return result if _enabled() else None


def _village_description_supported(scope, place, value):
    """A matched question label alone cannot certify a village recommendation."""
    from knowledge_recognition import _VILLAGE_DESCRIPTION, normalize, recognize

    # Preserve the existing paths for plain identity and occupational questions.
    if not scope or scope in {"làng chài", "cộng đồng ven biển"}:
        return True
    if len(value) > 240:
        return False
    text = " ".join(unicodedata.normalize("NFC", value).casefold().split())
    claim = re.fullmatch(
        rf"(?P<name>làng chài [\w -]{{1,60}}?) (?:là (?:một )?làng chài )?"
        rf"(?:(?P<description>{_VILLAGE_DESCRIPTION}) )?(?:ở|tại) {re.escape(place)}\.?", text)
    if not claim:
        return False
    names = recognize(claim["name"])["entities"]
    if (len(names) != 1 or names[0].get("entity_type") != "LANDMARK"
            or _fact_text(names[0].get("name")) != claim["name"]):
        return False
    # The adjective in a recommendation must occur in the approved fact.
    # Bare identity claims cannot satisfy superlatives or a visit suggestion.
    wording = normalize(scope, fold=True)
    tail = wording.split("lang chai", 1)[-1].removeprefix(" nao")
    requested = re.split(r" (?:o|tai) ", tail, maxsplit=1)[0].strip()
    shown = normalize(claim["description"], fold=True)
    return shown == requested and (bool(shown) or "goi y" not in wording)


def _village_request_supported(question, scope, entity, row):
    from knowledge_recognition import normalize, recognize
    from learning_recheck import village_context_matches

    wording = normalize(question, fold=True)
    specific = "lang chai" in wording
    if not village_context_matches(row, require_named=specific):
        return False
    value = row["value"]
    if specific and (value.rstrip().endswith("?") or re.search(
            r"\b(?:khong|chua|chang|phu nhan)\b", normalize(value, fold=True))):
        return False
    if coastal_production_request(question):
        # A simple positive statement cannot resolve a denial, a process or
        # a duration. Keep unsupported clauses on the missing-evidence path.
        place = re.escape(normalize(entity["name"], fold=True))
        activity = r"(?:lam nuoc mam|san xuat nuoc mam|(?:co )?nghe lam mam)"
        if not re.fullmatch(rf"lang chai nao (?:o|tai|cua) {place} {activity}", wording):
            return False
        required = r"(?:lam|san xuat) nuoc mam" if "nuoc mam" in wording else r"nghe lam mam"
        # Bind the activity to the village itself, not to another sentence.
        statement = normalize(value, fold=True)
        named = [e for e in recognize(value)["entities"] if e["entity_type"] == "LANDMARK"]
        if len(named) != 1:
            return False
        village = re.escape(normalize(named[0]["name"], fold=True)) + " "
        locality = rf"(?:o|tai|cua) {place}"
        action = rf"(?:(?:gan voi|co) )?{required}"
        return bool(re.fullmatch(rf"{village}(?:{locality} {action}|{action} {locality})", statement)
                    and len(_evidence_sentences(value)) == 1)
    return _village_description_supported(scope, _fact_text(entity["name"]), value)


def _coastal_livelihood_scope(question, place, scope, row):
    """Cross-facet reuse only for the exact reviewed coastal community question.

    A livelihood claim can name a community without belonging to topic:17.
    Preserve its topic, publication status, source and revision; never relabel it
    or use it for process, duration, price, recommendations or other localities.
    """
    if row.get("topic_id") == "topic:17":
        return True
    if (row.get("topic_id") != "topic:31" or scope != "cộng đồng ven biển"
            or _fact_text(row.get("question")) != _fact_text(question)):
        return False
    from learning_recheck import village_context_matches
    value = row.get("value")
    if not isinstance(value, str) or "?" in value or "？" in value or len(_evidence_sentences(value)) != 1:
        return False
    text = _fact_text(value)
    if re.search(r"\b(?:không|chẳng|chưa|phủ nhận)\b", text):
        return False
    # An explicit positive, local, named community must be present in the fact.
    return (bool(re.search(r"\b(?:ở|tại) " + re.escape(place) + r"(?:\b|,)", text))
            and bool(re.search(r"\blàng chài .{1,80} là nơi (?:có thể )?tìm hiểu\b", text))
            and village_context_matches(row, require_named=True))


def select_coastal_community(question, entity, load_rows, *, confirm=None):
    """Select reviewed community evidence for this place and exact question."""
    place = _fact_text(entity["name"])
    scope = _coastal_scope(question, place)
    matches = {}
    for row in load_rows():
        if (not isinstance(row, dict) or row.get("entity_id") != entity["entity_id"]
                or _fact_text(row.get("entity")) != _fact_text(entity["name"])
                or row.get("domain") != "PEOPLE"
                or not _coastal_livelihood_scope(question, place, scope, row)
                or row.get("related_entity_id") is not None
                or (_fact_text(row.get("question")) != _fact_text(question)
                    and (not scope or _coastal_scope(row.get("question"), place) != scope))
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or type(row.get("revision")) is not int or row["revision"] < 1
                or not isinstance(row.get("value"), str) or not row["value"].strip()
                or not has_public_evidence(row)):
            continue
        if not _village_request_supported(question, scope, entity, row):
            return None
        result = reviewed_answer(row)
        if result and traceable(result, row):
            matches[row["knowledge_id"], row["revision"]] = result
    if len({item["answer"] for item in matches.values()}) != 1:
        return None
    ordered = [matches[key] for key in sorted(matches)]
    # Each source must pass the same single-row check before merging evidence.
    if confirm is not None and not all(confirm(item) for item in ordered):
        return None
    return {**ordered[0], "sources": list(dict.fromkeys(url for result in ordered for url in result["sources"])),
            "knowledge_evidence": [evidence for result in ordered for evidence in result["knowledge_evidence"]]}


def unconfirmed_landmark_locality(question, recognition):
    """Avoid treating an unmatched locality qualifier as a second subject."""
    from knowledge_recognition import normalize

    entities = recognition.get("entities") or []
    if len(entities) != 2 or recognition.get("purpose") != "LOOKUP":
        return False
    landmarks = [e for e in entities if e.get("entity_type") == "LANDMARK"
                 and e.get("recognition_status") == "NAME_REFERENCE"]
    localities = [e for e in entities if e.get("entity_type") in {"PROVINCE", "DESTINATION"}
                 and e.get("is_geographic")]
    if len(landmarks) != 1 or len(localities) != 1:
        return False
    text = _fact_text(question)
    folded = normalize(text, fold=True)
    if re.search(r"[,;.!?]", text) or re.search(r"\b(?:va|hay|hoac|so sanh)\b", folded):
        return False
    spans = {item["entity_id"]: item for item in recognition.get("mention_spans", [])}
    landmark = spans.get(landmarks[0]["entity_id"])
    locality = spans.get(localities[0]["entity_id"])
    if not landmark or not locality:
        return False
    connective = " ".join(folded.split()[landmark["end"]:locality["start"]])
    return bool(re.fullmatch(
        r"(?:co (?:net )?gi noi bat |co |(?:co )?phai (?:la )?)?(?:nam )?(?:o|tai|thuoc)", connective))


def performance_venue_question(question):
    """Distinguish an explicit named art and venue from general local culture."""
    return bool(len(question) <= 180 and re.fullmatch(
        r"(?:hát|múa|hò) [^,;.!?]{1,65}? (?:có )?(?:thường )?(?:được )?"
        r"(?:diễn xướng|trình diễn) (?:ở|tại) [^,;.!?]{1,85} không", _fact_text(question),
    ))


_PERFORMANCE_REQUESTS = {
    "không gian diễn xướng": r"không gian(?: diễn xướng| biểu diễn)?|nơi (?:diễn xướng|biểu diễn)|(?:ở|tại) đâu|địa điểm biểu diễn",
    "nghi lễ": r"nghi (?:lễ|thức)",
    "dịp tổ chức": r"(?:dịp (?:nào|lễ|hội)|lễ hội nào|ngày hội nào|khi nào)",
    "ý nghĩa cộng đồng": r"(?:ý nghĩa|vai trò|giá trị)\b[^;.!?]*\bcộng đồng",
}
_PERFORMANCE_FACTS = {
    "nghi lễ": r"(?:gắn với|trong|theo|thực hiện) nghi (?:lễ|thức) \S|nghi (?:lễ|thức)\b.*\blà \S",
    "dịp tổ chức": r"(?:vào|trong|nhân) (?:dịp|lễ hội|ngày hội) \S",
    "ý nghĩa cộng đồng": r"(?:gắn kết|gìn giữ|kết nối|ý nghĩa|vai trò|giá trị)\b.*\bcộng đồng",
}
_PERFORMANCE_VENUE = "không gian diễn xướng"
_ART_FORM = "loại hình diễn xướng"
_ART_BELIEF = "tín ngưỡng"
_ART_TRANSFER = "chuyển danh sách di sản"
_PERFORMANCE_UNCERTAIN = re.compile(
    r"[?？]|\b(?:không (?!gian\b)|chưa|dự kiến|có thể|đính chính)\b", re.I)
_PERFORMANCE_DENIAL = re.compile(r"\b(?:không (?!gian\b)|chưa)\b", re.I)


def _performance_venue_patterns(art, locality):
    """Recognize the art as the performance in a bounded venue relation."""
    subject = re.escape(art) + rf"(?: (?:của )?{re.escape(locality)})?"
    at = r"(?:tại|ở|trong)"
    frame = rf"(?:(?:ở|tại|trong văn hóa|trong truyền thống) {re.escape(locality)}, )?"
    action = r"(?:diễn xướng|biểu diễn|trình diễn)"
    designation = rf"(?:không gian|nơi|địa điểm)(?: để)? {action}"
    venue = (r"(?P<venue>(?:đình|miếu|đền|chùa|điện|sân|quảng trường|nhà|cung|làng|bến|"
             r"khu|hội trường|rạp|trung tâm|hang|công viên|sân khấu)\b[^,;.!?]{0,70}?)")
    # A following place can be an unfamiliar name. Exclude time and cultural
    # context introduced by the same prepositions before matching it.
    place = (r"(?P<venue>(?!(?:một |những |các )?(?:dịp|lễ|nghi (?:lễ|thức)|ngày|kỳ|buổi|"
             r"phiên|mùa|giờ|lúc|văn hóa|truyền thống|đời sống|cộng đồng|sinh hoạt)\b)[^,;.!?]{1,70}?)")
    performance = rf"{subject} (?:thường )?(?:(?:không|chưa) )?(?:được )?{action}"
    return tuple(re.compile(pattern) for pattern in (
        rf"{frame}{venue} (?:(?:không|chưa) phải )?là (?:một |những |các )?"
        rf"{designation} (?:của )?(?:loại hình )?{subject}",
        rf"{frame}{venue} (?:(?:không|chưa) phải )?là nơi {performance}",
        rf"{at} {place}, {performance}",
        rf"{frame}(?:{performance}|{designation} (?:của )?{subject}|"
        rf"{subject} có {designation}) (?:chủ yếu )?{at} {place}",
    ))


def _performance_venue_key(text, patterns):
    for pattern in patterns:
        if matched := pattern.fullmatch(text):
            return matched["venue"]
    return None


def _performance_spelling(value, plain):
    """Fold grammar for a plain request without changing reviewed source text."""
    if not plain:
        return value
    return "".join(c for c in unicodedata.normalize("NFD", value)
                   if not unicodedata.combining(c)).replace("đ", "d")


def _art_profile_request(text):
    """Match one explicit request. A venue or a ritual cannot stand in for a belief."""
    art = r"(?P<art>(?:hát|hò|múa) [^\W\d_]+(?: [^\W\d_]+){0,4}?)"
    years = r"(?P<first>[12]\d{3}) và (?P<second>[12]\d{3})"
    for facet, pattern in (
        (_ART_FORM, art + r" là (?:gì|loại hình (?:nghệ thuật|diễn xướng) gì)"),
        (_ART_BELIEF, art + r" (?:gắn|có liên hệ) với tín ngưỡng (?:nào|gì)"),
        (_ART_BELIEF, r"tín ngưỡng nào gắn với " + art),
        (_ART_TRANSFER, r"(?:vì sao|tại sao) có hai (?:mốc|mốc năm) " + years + r" khi nói về " + art),
        (_ART_TRANSFER, r"hai mốc (?:năm )?" + years + r" có ý nghĩa gì (?:với|đối với) " + art),
    ):
        match = re.fullmatch(pattern, text)
        if match and not re.search(r"\b(?:và|hay|hoặc|không|chưa)\b", match["art"]):
            if facet == _ART_TRANSFER and not int(match["first"]) < int(match["second"]) <= date.today().year:
                return None
            return match["art"], facet
    return None


def _profile_evidence(art, name, facet, question, sentences):
    """Bind the subject directly to its predicate, never to a passing mention."""
    subject = re.escape(art) + rf"(?: (?:ở |tại |của )?{re.escape(name)})?"
    if any(_PERFORMANCE_UNCERTAIN.search(s) or re.search(r"\b(?:được cho là|có lẽ|có khả năng|bác bỏ)\b", s, re.I)
           for s in sentences):
        return []
    if facet == _ART_TRANSFER:
        # Do not join an anaphoric second sentence across records or revisions.
        years = re.findall(r"\b[12]\d{3}\b", question)
        if len(years) != 2 or len(sentences) != 2:
            return []
        inscription = (rf"năm {years[0]}, unesco ghi (?:danh )?{subject} vào danh sách "
                       r"di sản văn hóa phi vật thể cần bảo vệ khẩn cấp")
        transfer = (rf"năm {years[1]}, unesco chuyển (?:di sản này|{subject}) sang danh sách "
                    r"(?:di sản văn hóa phi vật thể )?đại diện của nhân loại")
        if (re.fullmatch(inscription, _fact_text(sentences[0]))
                and re.fullmatch(transfer, _fact_text(sentences[1]))):
            return list(enumerate(sentences))
        return []
    if facet == _ART_FORM:
        relation = r"là (?:một )?(?:hình thức|loại hình) (?:diễn xướng|nghệ thuật|ca hát)(?: [^;?!]+)?"
    else:
        relation = r"(?:gắn|có liên hệ) với tín ngưỡng [^;?!]+"
    pattern = re.compile(rf"{subject} {relation}")
    matches = [(i, s) for i, s in enumerate(sentences) if pattern.fullmatch(_fact_text(s))]
    return matches if len(matches) == 1 else []


def performance_target(question, locality=None):
    """Separate the art, explicit locality and requested dimensions."""
    if not isinstance(question, str) or len(question) > 180:
        return None
    text = _fact_text(question)
    plain = text.isascii()
    # "mua", "ho" and "hat" are also ordinary words. A generic location
    # question alone cannot distinguish shopping or a lake from an art form.
    if plain and not re.search(
            r"\b(?:khong gian|dien xuong|bieu dien|trinh dien|nghi le|nghi thuc|dip le|le hoi|cong dong)\b", text):
        return None
    excluded = r"\b(?:chương trình|buổi biểu diễn|kiến trúc|xây dựng)\b"
    if re.search(_performance_spelling(_DYNAMIC.pattern + "|" + excluded, plain), text):
        return None
    locality = _fact_text(locality)
    if locality:
        place = r"\b(?:(?:ở|tại|của) )?(?:tỉnh |thành phố )?" + re.escape(locality) + r"\b,? ?"
        text, count = re.subn(_performance_spelling(place, plain), " ", text)
        locality = locality if count == 1 else ""
    text = " ".join(text.split())
    if locality and (profile := _art_profile_request(text)):
        art, facet = profile
        return art, locality, (facet,)
    art_pattern = (
        r"\b((?:hát|múa|hò) [^\W\d_]+(?: [^\W\d_]+){0,5}?)"
        r"(?= (?:thường|được|diễn xướng|biểu diễn|trình diễn|gắn|có|ở|tại|vào|trong|ra)\b|[,;.!?]|$)"
    )
    art = re.search(_performance_spelling(art_pattern, plain), text)
    facets = tuple(label for label, pattern in _PERFORMANCE_REQUESTS.items()
                   if re.search(r"\b(?:" + _performance_spelling(pattern, plain) + r")\b", text))
    if art and facets:
        # Restore the art form only. A name that is itself ambiguous after
        # accent removal must not silently match a different performance.
        form, title = art[1].split(" ", 1)
        form = {"hat": "hát", "mua": "múa", "ho": "hò"}.get(form, form)
        return form + " " + title, locality, facets
    return None


def performance_gap_answer(gaps, *, locality):
    if set(gaps) == {_PERFORMANCE_VENUE, "nghi lễ"}:
        gaps = (_PERFORMANCE_VENUE + " và nghi lễ",)
    text = "Chưa có đủ nguồn đã đối chiếu về " + "; ".join(gaps) + "."
    if not locality:
        text += " Bạn muốn hỏi về địa phương nào?"
    return {"answer": text, "confidence": "LOW", "data_status": "UNKNOWN",
            "sources": [], "knowledge_evidence": [], "answer_scope_gaps": list(gaps)}


def reviewed_performance_context(question, recognition, load_rows, *, include_partial=False):
    if not _enabled():
        return None
    result = select_performance_context(question, recognition, load_rows)
    return result if result and _enabled() and (include_partial or result["data_status"] == "VERIFIED") else None


def select_performance_context(question, recognition, load_rows):
    """Select approved local evidence for each requested performance dimension."""
    from qa.frozen_answer_scope import stopped_reference_answer, stopped_review_enabled
    from knowledge_recognition import recognize

    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific")):
        return None
    entities = recognition.get("entities") or []
    if len(entities) != 1 or not entities[0].get("is_geographic"):
        return None
    entity = entities[0]
    name, eid = _fact_text(entity.get("name")), entity.get("entity_id")
    if not name or not eid or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
        return None
    explicit = recognize(question)
    if explicit["ambiguities"] or any(
        mention["is_geographic"] and _fact_text(mention["name"]) != name
        for mention in explicit["entities"]
    ):
        return None
    target = performance_target(question, name)
    if not target or target[1] != name:
        return None
    art, _, facets = target
    art_pattern = re.compile(r"\b" + re.escape(art) + r"\b")
    venue_patterns = _performance_venue_patterns(art, name) if _PERFORMANCE_VENUE in facets else ()
    rejected_venues = set()
    candidates = {facet: {} for facet in facets}
    stopped = stopped_review_enabled()
    for row in load_rows():
        if (not isinstance(row, dict) or row.get("entity_id") != eid or _fact_text(row.get("entity")) != name
                or row.get("domain") != "CULTURE" or row.get("topic_id") not in {"topic:18", "topic:22"}
                or row.get("related_entity_id") or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION" or not has_public_evidence(row)):
            continue
        result = reviewed_answer(row)
        if not result or not traceable(result, row) or (stopped and not stopped_reference_answer(result)):
            continue
        sentences = _evidence_sentences(row.get("value"))
        for facet in facets:
            if facet in {_ART_FORM, _ART_BELIEF, _ART_TRANSFER}:
                if row.get("topic_id") != "topic:22" or row.get("event_year") is not None:
                    continue
                snippets = _profile_evidence(art, name, facet, question, sentences)
                if snippets:
                    fact = tuple(_fact_text(s) for _, s in snippets)
                    candidates[facet].setdefault(fact, []).append((row["knowledge_id"], snippets, result))
                continue
            accepted = []
            keys = set()
            uncertain = False
            for index, sentence in enumerate(sentences):
                text = _fact_text(sentence)
                # A conflicting or speculative statement about this facet
                # in the same record makes that record unsuitable for it.
                if facet == _PERFORMANCE_VENUE:
                    key = _performance_venue_key(text, venue_patterns)
                elif art_pattern.search(text) and re.search(_PERFORMANCE_FACTS[facet], text):
                    key = text
                else:
                    key = None
                if not key:
                    continue
                if _PERFORMANCE_UNCERTAIN.search(sentence):
                    uncertain = True
                    if facet == _PERFORMANCE_VENUE and _PERFORMANCE_DENIAL.search(sentence):
                        rejected_venues.add(key)
                    continue
                accepted.append((index, sentence))
                keys.add(key)
            if accepted and not uncertain:
                fact = (tuple(sorted(keys)) if facet == _PERFORMANCE_VENUE
                        else tuple(_fact_text(sentence) for _, sentence in accepted))
                candidates[facet].setdefault(fact, []).append((row["knowledge_id"], accepted, result))

    gaps = [facet for facet, group in candidates.items()
            if len(group) != 1 or (facet == _PERFORMANCE_VENUE and rejected_venues.intersection(next(iter(group))))]
    if len(gaps) == len(facets):
        return None
    excerpts, evidence = {}, {}
    for facet, group in candidates.items():
        if facet in gaps:
            continue
        for kid, snippets, result in sorted(next(iter(group.values())), key=lambda item: item[0]):
            witness = evidence.setdefault(kid, {**result["knowledge_evidence"][0], "performance_facets": [], "facts": []})
            witness["performance_facets"].append(facet)
            for index, sentence in snippets:
                excerpts.setdefault(_fact_text(sentence), (kid, index, sentence))
                if sentence not in witness["facts"]:
                    witness["facts"].append(sentence)
    witnesses = [evidence[kid] for kid in sorted(evidence)]
    for witness in witnesses:
        witness["fact"] = " ".join(witness.pop("facts"))
    answer = " ".join(sentence for _, _, sentence in sorted(excerpts.values()))
    if gaps:
        answer += "\n\n" + performance_gap_answer(gaps, locality=True)["answer"]
    return {"answer": answer, "confidence": "MEDIUM", "data_status": "PARTIAL" if gaps else "VERIFIED",
            "sources": list(dict.fromkeys(url for witness in witnesses for url in witness["source_urls"])),
            "knowledge_evidence": witnesses, "scope_incomplete": bool(gaps), "answer_scope_gaps": gaps}


def site_observation_scope(question, recognition):
    """A point of interest, its locality and one stable observation."""
    from knowledge_recognition import recognize

    if (len(question) > 190 or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or _DYNAMIC.search(question)):
        return None
    text = _fact_text(question)
    match = re.fullmatch(
        r"(?:khi tham quan|khi ghé thăm|khi đến) ([\w –-]{3,70}?) (?:ở|tại) ([\w ]{2,50}), "
        r"(?:du khách|khách tham quan|tôi) có thể (?:quan sát|tìm thấy|phân biệt|nhận ra) "
        r"[^.,;?!]{1,82}", text)
    if not match or not re.search(r"\b(?:nào|gì|ra sao)\b", text):
        return None
    site, locality = match.groups()
    city = recognize(locality)
    if city.get("ambiguities") or len(city["entities"]) != 1:
        return None
    entity = city["entities"][0]
    if (not entity.get("is_geographic") or _fact_text(entity["name"]) != locality
            or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    # A recognition alias may absorb the place. A catalogued parent, when
    # available, must agree. Do not mint a new landmark ID from this text.
    for mention in recognition.get("entities", ()):
        if mention.get("entity_id") == entity["entity_id"]:
            continue
        parent = _fact_text(mention.get("parent_destination"))
        if (_fact_text(mention["name"]) != site or (parent and parent != locality)
                or mention.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
            return None
    return site, entity


def reviewed_site_observation(question, scope, load_rows):
    from qa.frozen_answer_scope import stopped_reference_answer, stopped_review_enabled

    stopped = stopped_review_enabled()
    if not stopped and not _enabled():
        return None
    site, city = scope
    name = _fact_text(city["name"])
    matches = []
    for row in load_rows():
        if not isinstance(row, dict):
            continue
        if (row.get("entity_id") != city["entity_id"] or _fact_text(row.get("entity")) != name
                or _fact_text(row.get("question")) != _fact_text(question)
                or _fact_text(row.get("claim_subject")) != site or row.get("related_entity_id")
                or row.get("topic_id") != "topic:40" or row.get("domain") != "TOURISM"
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or row.get("event_year") is not None or not has_public_evidence(row)):
            continue
        raw = row.get("value")
        if not isinstance(raw, str) or re.search(r"[?？]", raw) or _fact_text(raw) == _fact_text(question):
            return None
        text = _fact_text(raw)
        focus = _fact_text(question).split(", ", 1)[-1]
        details = ("hoa văn", "tượng", "bia", "mái", "màu", "cột", "cổng", "ngói", "phù điêu")
        if any(re.search(r"\b" + term + r"\b", focus) and not re.search(r"\b" + term + r"\b", text)
               for term in details):
            return None
        if (_DYNAMIC.search(text) or re.search(r"\b(?:chưa|không|dự kiến|sắp tới)\b", text)
                or not re.search(r"\b" + re.escape(site) + r"\b[^.;!?]{0,70}\b(?:ở|tại) "
                                 + re.escape(name) + r"\b", text)
                or not re.search(r"\b(?:quan sát|nhìn|phân biệt|nhận ra|tìm thấy)\b", text)):
            return None
        result = reviewed_answer(row)
        if not result or not traceable(result, row):
            return None
        matches.append(result)
    if len(matches) != 1:
        return None
    return stopped_reference_answer(matches[0]) if stopped else (matches[0] if _enabled() else None)


def local_practice_target(question, recognition):
    """Separate a named local practice from a general administrative lookup."""
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(question) > 180 or _DYNAMIC.search(question)):
        return None
    entities = recognition.get("entities") or []
    if (len(entities) not in (1, 2) or not all(entity.get("is_geographic") for entity in entities)
            or any(entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION" for entity in entities)
            or entities[0].get("entity_type") != "DESTINATION"):
        return None
    text = _fact_text(question)
    local = re.escape(_fact_text(entities[0]["name"]))
    if len(entities) == 1:
        title = r"([^\W\d_]+(?: [^\W\d_]+){1,6})"
        belief = re.fullmatch(r"(ngư dân|diêm dân|cư dân|người dân) " + local
                              + r" (?:gửi gắm |gửi )?(?:ước nguyện|mong ước) gì (?:vào|trong) lễ (?:hội )?"
                              + title, text)
        if belief:
            return "RELIGION", "topic:20", "RELIGION_BELIEF", belief.groups()
        ritual = re.fullmatch(r"(?:nghi )?lễ (rước|cúng) " + title + r" (?:ở|tại) " + local
                              + r" có (?:nét gì đặc trưng|gì đặc biệt|đặc điểm gì)", text)
        if ritual:
            return "CULTURE", "topic:18", "CULTURE", ritual.groups()
        return None

    # A qualifier can narrow a community claim only when the reviewed fact
    # itself names both places together. Never infer the relation from a code.
    site, parent = entities
    if (parent.get("entity_type") != "PROVINCE" or not site.get("admin_code")
            or parent["entity_id"] != "adm:" + site["admin_code"] or parent["name"] != site.get("province")):
        return None
    address = local + r" (?:ở|tại) " + re.escape(_fact_text(parent["name"]))
    trade = re.fullmatch(r"(diêm dân|ngư dân|người dân|nông dân) " + address
                         + r" (làm muối|trồng lúa|đánh bắt cá) (?:bằng cách nào|như thế nào)", text)
    if trade:
        return "PEOPLE", "topic:17", "PEOPLE", trade.groups()
    farm = re.fullmatch(r"(?:một )?(nghề nông|nghề thủ công|nghề truyền thống) "
                        r"(?:gắn với (?:đời sống )?|của )(người dân|cư dân) "
                        r"(?:trên|ở|tại) (đảo )?" + address + r" là gì", text)
    if farm:
        place = (farm[3] or "") + _fact_text(site["name"])
        return "PEOPLE", "topic:17", "PEOPLE", (farm[2], place, farm[1])
    return None


def reviewed_local_practice(question, entities, target, load_rows):
    """Preserve the original reviewed subject, question, provenance and revision."""
    from qa.frozen_answer_scope import stopped_reference_answer, stopped_review_enabled

    stopped = stopped_review_enabled()
    if not stopped and not _enabled():
        return None
    intent, topic, domain, terms = target
    local, subject = _fact_text(entities[0]["name"]), entities[-1]
    matches = []
    for row in load_rows():
        if not isinstance(row, dict):
            continue
        if (row.get("entity_id") != subject["entity_id"] or _fact_text(row.get("entity")) != _fact_text(subject["name"])
                or row.get("topic_id") != topic or row.get("domain") != domain or row.get("related_entity_id")
                or _fact_text(row.get("question")) != _fact_text(question) or row.get("event_year") is not None
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION" or not has_public_evidence(row)):
            continue
        raw = row.get("value")
        if not isinstance(raw, str) or re.search(r"[?？]", raw) or _fact_text(raw) == _fact_text(question):
            return None
        value = _fact_text(row.get("value"))
        if (not value or _DYNAMIC.search(value) or re.search(r"\b(?:không|chưa|dự kiến|sắp tới|kế hoạch)\b", value)
                or not re.search(r"\b" + re.escape(local) + r"\b", value)):
            return None
        for term in terms:
            if term == "làm muối":
                if not (re.search(r"\b(?:ruộng|làm|sản xuất) muối\b", value)
                        and re.search(r"\b(?:dẫn|phơi|kết tinh|cho bay hơi|cô đặc)\b", value)):
                    return None
            elif not re.search(r"\b" + re.escape(term) + r"\b", value):
                return None
        if intent == "PEOPLE":
            from knowledge_recognition import normalize

            if (not _identified_local_example(row) or _fact_text(row.get("claim_subject")) != local
                    or row["claim_slot"] != "community:" + normalize(local, fold=True).replace(" ", "-")
                    or not re.search(r"\b" + re.escape(local + ", " + _fact_text(subject["name"])) + r"\b", value)):
                return None
        elif intent == "RELIGION" and not re.search(r"\b(?:ước nguyện|mong ước|cầu mong|ước mong)\b", value):
            return None
        result = reviewed_answer(row)
        if not result or not traceable(result, row):
            return None
        matches.append(result)
    if len(matches) != 1:
        return None
    if stopped:
        return stopped_reference_answer(matches[0])
    return matches[0] if _enabled() else None


def _people_terms(*phrases):
    """Match accented or genuinely plain tokens, not other accented words."""
    from knowledge_recognition import normalize

    return "(?:" + "|".join(" ".join(
        "(?:" + re.escape(word) + "|" + re.escape(plain) + ")" if word != plain else re.escape(word)
        for word in phrase.split() for plain in (normalize(word, fold=True),))
        for phrase in phrases) + ")"


_PEOPLE_NOUN = _people_terms("nhân vật", "cộng đồng")
_PEOPLE_NUMBERS = dict(zip(("mot", "hai", "ba", "bon", "nam", "sau", "bay", "tam", "chin", "muoi"), range(1, 11)))
_PEOPLE_QUANTITY = "(?:" + _people_terms("một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín", "mười", "các", "những") + r"|[1-9][0-9]{0,2})"
_PEOPLE_DETAIL = _people_terms("cụ thể", "tiêu biểu", "quan trọng", "lịch sử", "cư dân", "dân cư")
_PEOPLE_JOIN = _people_terms("và", "cùng với", "cùng", "hay", "hoặc")
_PEOPLE_VERB = _people_terms("nêu", "kể tên", "cho biết", "giới thiệu")
_PEOPLE_PAIR = re.compile(
    rf"\b(?:(?P<left_qty>{_PEOPLE_QUANTITY}) )?(?P<left>{_PEOPLE_NOUN})"
    rf"(?: {_PEOPLE_DETAIL}){{0,2}} (?P<join>{_PEOPLE_JOIN}) (?:{_PEOPLE_VERB} )?"
    rf"(?:(?P<right_qty>{_PEOPLE_QUANTITY}) )?(?P<right>{_PEOPLE_NOUN})"
    rf"(?: {_PEOPLE_DETAIL}){{0,2}}\b")


def _local_people_pair(question):
    from knowledge_recognition import normalize

    text = normalize(question)
    for match in _PEOPLE_PAIR.finditer(text):
        if normalize(match["left"], fold=True) != normalize(match["right"], fold=True):
            return match
    return None


def local_people_topics(question):
    from answer_focus import request_phrase

    # Quantifiers and specificity belong to their own coordinated nouns.
    # Do not fall back to one topic before checking the complete pair.
    if _local_people_pair(question):
        return ("topic:15", "topic:17")
    if request_phrase(question, "cộng đồng cụ thể", "cộng đồng nào",
                      "cộng đồng cư dân nào", "cộng đồng dân cư nào",
                      "nhóm người nào", "nhóm cư dân nào"):
        return ("topic:17",)
    if (request_phrase(question, "tên một nhân vật", "nhân vật lịch sử nào", "nhân vật tiêu biểu nào")
            and not request_phrase(question, "hoặc sự kiện", "hay sự kiện", "và sự kiện")):
        return ("topic:15",)
    return ()


def _identified_local_example(row):
    topic = row["topic_id"]
    prefix, domains = (("person:", {"HISTORY", "PEOPLE"}) if topic == "topic:15"
                       else ("community:", {"PEOPLE", "CULTURE"}))
    label = _fact_text(row.get("claim_subject"))
    text = _fact_text(row.get("value"))
    return (row.get("domain") in domains
            and re.fullmatch(re.escape(prefix) + r"[a-z0-9][a-z0-9_-]{0,54}", str(row.get("claim_slot", "")))
            and label not in {"người dân", "cư dân", "cộng đồng", "nhân vật"}
            and len(label.split()) >= 2
            and re.search(r"\b" + re.escape(label) + r"\b", text))


def _traditional_ritual(row):
    text = _fact_text(row.get("value"))
    return (row.get("domain") == "FESTIVAL" and "nghi lễ" in text
            and re.search(r"\b(?:truyền thống|theo lệ|ngày lệ|thường)\b", text)
            and not re.search(r"\b(?:kế hoạch|dự kiến|sắp tới|chương trình công bố|lịch tổ chức)\b", text))


def _local_people_limits(question, entity, topics):
    from answer_focus import request_phrase
    from knowledge_recognition import normalize

    topics = tuple(dict.fromkeys(topics))
    pair = _local_people_pair(question)
    single_example = request_phrase(question, "một ví dụ")
    caps = {topic: 5 for topic in topics}
    required = {topic: 1 for topic in topics}
    quantified = set()
    choice = False

    def quantity(raw):
        value = normalize(raw, fold=True)
        return int(value) if value.isascii() and value.isdecimal() else _PEOPLE_NUMBERS.get(value)

    def apply(topic, raw):
        n = quantity(raw)
        if n:
            required[topic] = n
            caps[topic] = min(5, n)
            quantified.add(topic)

    if pair and set(topics) == {"topic:15", "topic:17"}:
        for side in ("left", "right"):
            topic = "topic:15" if normalize(pair[side], fold=True) == "nhan vat" else "topic:17"
            apply(topic, pair[side + "_qty"])
        # Check the complete normalized request, not just an OR inside it.
        q = normalize(question, fold=True)
        subject = normalize(entity["name"], fold=True)
        if subject:
            q = re.sub(r"(?<!\w)" + re.escape(subject) + r"(?!\w)", " zzsubjectzz ", q)
        q = " ".join(q.split())
        folded_pair = _PEOPLE_PAIR.search(q)
        if folded_pair and normalize(pair["join"], fold=True) in {"hoac", "hay"}:
            prefix, suffix = q[:folded_pair.start()].strip(), q[folded_pair.end():].strip()
            choice = (bool(re.fullmatch(
                r"(?:(?:o|tai) zzsubjectzz )?(?:(?:hay|vui long|xin) )?"
                r"(?:(?:neu|ke ten|cho biet|gioi thieu)(?: ve)?(?: mot vi du(?: ve)?)?|"
                r"mot vi du(?: ve)?)?", prefix))
                and bool(re.fullmatch(
                    r"(?:nao(?: |$))?(?:(?:gan voi|lien quan den|o|tai|cua) zzsubjectzz)?"
                    r"(?: la gi)?", suffix)))
        if single_example:
            for topic in topics:
                if topic not in quantified:
                    caps[topic] = 1
                    quantified.add(topic)
    else:
        text = normalize(question)
        for topic in topics:
            noun = _people_terms("nhân vật") if topic == "topic:15" else _people_terms("cộng đồng")
            match = re.search(rf"\b({_PEOPLE_QUANTITY}) {noun}\b", text)
            if match:
                apply(topic, match[1])
            elif single_example or request_phrase(question, "tên một", "một cộng đồng", "một nhân vật"):
                caps[topic] = 1
                quantified.add(topic)
    return caps, required, min(5, sum(caps.values())), choice, bool(quantified)


def reviewed_local_example(entity, topics, load_rows, *, ritual=False, question=""):
    """Read exact reviewed examples, withholding conflicts on one subject."""
    from collections import defaultdict
    from qa.frozen_answer_scope import stopped_reference_answer, stopped_review_enabled

    stopped = stopped_review_enabled()
    if not stopped and not _enabled():
        return None
    accepts = _traditional_ritual if ritual else _identified_local_example
    rows = [
        row for row in load_rows()
        if row.get("entity_id") == entity["entity_id"]
        and _fact_text(row.get("entity")) == _fact_text(entity["name"])
        and row.get("topic_id") in topics and not row.get("related_entity_id") and not row.get("answer_scope")
        and row.get("publication_authorized") is True
        and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
        and has_public_evidence(row) and accepts(row)
    ]
    def checked(row):
        result = reviewed_answer(row)
        if not result or not traceable(result, row):
            return None
        if stopped:
            return stopped_reference_answer(result)
        return result if _enabled() else None

    if ritual:
        return checked(rows[0]) if len(rows) == 1 else None

    # Identical evidence can agree despite independent IDs. Divergent values
    # for the same subject or slot require review; other examples remain usable.
    by_subject = defaultdict(set)
    by_slot = defaultdict(set)
    candidates = []
    for row in rows:
        result = checked(row)
        if result:
            subject = (row["topic_id"], _fact_text(row["claim_subject"]))
            slot = (row["topic_id"], row["claim_slot"])
            fact = _fact_text(row["value"])
            by_subject[subject].add(fact)
            by_slot[slot].add((subject, fact))
            # The frozen ledger compares the published label and time scope
            # exactly, even if two records have identical visible content.
            scope = tuple(row.get(k) for k in ("entity", "valid_from", "valid_to", "event_year", "event_date",
                                              "rights_verified", "claim_subject"))
            candidates.append((subject, slot, fact, row["knowledge_id"], result, scope))
    # First reserve space for a traceable example of every requested
    # topic. A long person list must not crowd out community evidence.
    eligible = [item for item in sorted(candidates, key=lambda item: item[:4])
                if len(by_subject[item[0]]) == 1 and len(by_slot[item[1]]) == 1]
    caps, required, limit, choice, quantified = _local_people_limits(question, entity, topics)
    # Count distinct subjects. Collect the supporting revisions separately.
    by_topic = defaultdict(list)
    seen_subjects = set()
    for item in eligible:
        if item[0] not in seen_subjects:
            seen_subjects.add(item[0])
            by_topic[item[0][0]].append(item)
    order = list(dict.fromkeys(topics))
    if choice and quantified:
        # Numeric alternatives require one *complete* branch, not a mix of
        # individually insufficient alternatives. Prefer an adequate branch.
        available = [t for t in order if by_topic[t]]
        if available:
            order = [max(available, key=lambda t: (
                min(len(by_topic[t]), caps[t]) >= required[t],
                min(len(by_topic[t]), caps[t]) / required[t]))]
            limit = min(limit, caps[order[0]])

    chosen = {}
    chosen_counts = defaultdict(int)
    selected_scope = {}

    def reserve(item):
        topic, _ = item[0]
        if item[0] not in chosen and chosen_counts[topic] < caps[topic] and len(chosen) < limit:
            chosen[item[0]] = item[4]["answer"]
            selected_scope[item[0]] = item[5]
            chosen_counts[topic] += 1

    # Allocate requested minima round-robin before adding optional examples.
    # The fixed five-example safety/display bound cannot certify larger asks.
    for i in range(max(min(5, required[t]) for t in order)):
        for topic in order:
            if i < required[topic] and i < len(by_topic[topic]):
                reserve(by_topic[topic][i])
    for topic in order:
        for item in by_topic[topic]:
            reserve(item)
    if not chosen:
        return None

    # A fact is printed once. Keep every independently checked revision
    # supporting that exact wording, never a merely normalized near-match.
    support = defaultdict(list)
    for subject, _, _, _, result, scope in eligible:
        if result["answer"] == chosen.get(subject) and scope == selected_scope[subject]:
            support[subject].extend(result["knowledge_evidence"])
    evidence, sources = [], []
    for subject in chosen:
        items = support[subject]
        refs = {}
        for item in items:
            for ref in item["claim_revisions"]:
                if refs.setdefault(ref["knowledge_id"], ref) != ref:
                    return None
        urls = list(dict.fromkeys(url for item in items for url in item["source_urls"]))
        evidence.append(dict(items[0], claim_ids=list(refs), claim_revisions=list(refs.values()), source_urls=urls))
        sources.extend(urls)
    covered = {topic for topic, _ in chosen}
    labels = {"topic:15": "nhân vật", "topic:17": "cộng đồng cụ thể"}
    missing = [labels[topic] if chosen_counts[topic] == 0 else
               f"thêm {required[topic]-chosen_counts[topic]} {labels[topic]}"
               for topic in order if chosen_counts[topic] < required[topic]]
    alternatives = {"operator": "ANY", "requested_topics": list(topics),
                    "selected_topics": [topic for topic in topics if topic in covered]} if choice else None
    if choice and any(chosen_counts[t] >= required[t] for t in topics):
        missing = []
    answer = "\n".join(chosen.values())
    if missing:
        answer += "\nChưa có đủ nguồn đã đối chiếu về " + ", ".join(missing) + "."
    return {"answer": answer, "confidence": "MEDIUM",
            "data_status": "PARTIAL" if missing else "VERIFIED",
            "knowledge_evidence": evidence, "sources": list(dict.fromkeys(sources)),
            **({"answer_scope_gaps": missing} if missing else {}),
            **({"alternative_scope": alternatives} if alternatives else {})}


def _nearby_relation_disputed(value, origin, target):
    """A typed relation cannot overrule a denial or an uncertain observation."""
    if not isinstance(value, str) or not value.strip() or re.search(r"[?？]", value):
        return True
    # Mask proper names first. A word inside a place name is not a denial.
    folded = _fact_text(value)
    for name in sorted((origin, target), key=len, reverse=True):
        folded = re.sub(r"(?<!\w)" + re.escape(_fact_text(name)) + r"(?!\w)", " @ ", folded)
    from knowledge_recognition import normalize
    if re.search(r"\b(?:chưa|chẳng(?! hạn\b)|nếu|nhầm|sai|không(?! gian\b))\b", folded):
        return True
    # Diacritic folding would conflate chùa/chưa, Sài/sai, chặng/chẳng, nêu/nếu.
    folded = re.sub(r"\b(?:chùa|sài|chặng|nêu|nhằm|chẳng hạn)\b", " ", folded)
    text = normalize(folded, fold=True)
    return bool(re.search(
        r"\b(?:khong(?! gian\b)|chua (?:the|duoc|xac|co|du|ro|nam|gan)|sai|nham|bac bo|phu nhan|dinh chinh|"
        r"thieu can cu|thieu chung cu|thieu bang chung|nghi van|con tranh cai|"
        r"can (?:kiem tra|xac nhan|xac minh|doi chieu)|tin don|co le|"
        r"gia dinh rang|neu|gia su|cach xa|o xa|nam xa)\b", text))


def _nearby_pair_asserted(value, origin, target):
    """Require a complete proximity statement about these exact two places."""
    if _nearby_relation_disputed(value, origin, target):
        return False
    # Preserve Vietnamese diacritics and the full statement. Neither a pair
    # of mentions nor a clause extracted from a retraction proves proximity.
    text = " ".join(unicodedata.normalize("NFC", value).casefold().split())
    first, second = _fact_text(origin), _fact_text(target)
    if not first or not second or first == second:
        return False
    frame = r"(?:(?:trong|theo) (?:hồ sơ|tài liệu|bản ghi|mô phỏng), )?"
    relation = (
        r"(?:(?:nằm |ở )?(?:ngay |rất )?gần"
        r"|(?:(?:nằm |ở )?trong |thuộc |ở )?(?:(?:vùng|khu vực) )?lân cận(?: của)?"
        r"|là (?:một )?(?:địa điểm|địa danh|điểm tham quan) (?:gần|lân cận(?: của)?))"
    )
    return any(re.fullmatch(frame + re.escape(left) + " " + relation + " "
                            + re.escape(right) + r"[.!]?", text)
               for left, right in ((first, second), (second, first)))


def select_nearby_relation(question, anchor, load_rows):
    """Use explicit dated proximity evidence for one exact geographical anchor."""
    from datetime import date, datetime

    from knowledge_recognition import recognize
    from weather_tour_analysis import LOCAL

    text = _fact_text(question)
    if re.search(r"\b(?:hôm nay|ngày mai|hiện tại|đường bộ|thời gian đi)\b|\b\d{1,2}[/-]\d{1,2}\b", text):
        return None
    today = datetime.now(LOCAL).date()
    years = set(re.findall(r"\b(?:năm )?([12]\d{3})\b", text))
    candidates = []
    for row in load_rows():
        if (row.get("entity_id") != anchor["entity_id"] or _fact_text(row.get("entity")) != _fact_text(anchor["name"])
                or row.get("domain") != "GEOGRAPHY" or row.get("topic_id") != "topic:01"
                or row.get("claim_scope") != "NEARBY_POI_RELATION"
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION" or not has_public_evidence(row)
                or not isinstance(row.get("value"), str) or not row["value"].strip()):
            continue
        mark = row.get("as_of")
        try:
            observed = date.fromisoformat(mark)
        except (TypeError, ValueError):
            continue
        if mark != observed.isoformat() or observed > today or (years and years != {mark[:4]}):
            continue
        name = row.get("related_entity_name")
        if not isinstance(name, str) or not name.strip():
            continue
        rec = recognize(name)
        places = rec["entities"]
        if (len(places) == 1 and not rec.get("ambiguities") and not rec.get("unresolved_specific")
                and _fact_text(name) == _fact_text(places[0]["name"]) and places[0].get("is_geographic")
                and places[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"
                and row.get("related_entity_id") == places[0]["entity_id"] != anchor["entity_id"]):
            candidates.append((row, places[0]["name"]))
    if len(candidates) != 1:
        return None
    row, other = candidates[0]
    # Preserve ambiguity if two records conflict. Never pick the favourable one.
    if not _nearby_pair_asserted(row["value"], anchor["name"], other):
        return None
    answer = reviewed_answer(row)
    if not answer or not traceable(answer, row):
        return None
    answer["answer"] = (f"Hồ sơ ngày {row['as_of']} ghi nhận {other} lân cận {anchor['name']}. "
                        + answer["answer"] + " Cần kiểm tra khoảng cách đường bộ và thời gian di chuyển riêng.")
    answer["knowledge_evidence"][0].update(related_entity_id=row["related_entity_id"], as_of=row["as_of"])
    return answer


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

