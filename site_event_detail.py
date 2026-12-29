"""Exact reviewed local-event and built-heritage detail requests.

A province/city match is not a match for a site, event, or requested field.
Keep these deliberately narrow requests on an exact, source-bound facet
route, including when no eligible reviewed claim is available.
"""
from datetime import date
import re

from knowledge_claims import claim_citations, has_public_evidence, requires_curator_review, validate_ledger_record
from knowledge_recognition import normalize
from source_freshness import temporal_status


_WORD = r"[^\W\d_]+"
_NAME = rf"{_WORD}(?: {_WORD}){{0,11}}"
_ERA = rf"{_WORD}(?: {_WORD}){{0,2}}"
_COUNT = r"(?:[1-9][0-9]{0,2}|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)"
_NEGATION = re.compile(r"\b(?:không|chưa|chẳng|hoặc|hay|có lẽ|có thể|tương truyền|giả thuyết|dự kiến|thu hồi|bác bỏ|đính chính)\b")
_BATTLE = re.compile(
    rf"(?P<site>(?:khu )?di tích {_NAME}) (?:tại|ở) (?P<local>{_NAME}) "
    rf"gắn với trận (?:đánh|chiến) nào thời (?P<era>{_ERA})")
_LAYOUT = re.compile(
    rf"dãy nhà giam chính (?:tại|ở) (?:di tích )?(?P<site>nhà lao {_NAME}) "
    r"có (?:mấy|bao nhiêu) phòng và phòng cuối (?:được )?bố trí (?:ra sao|như thế nào)")
_CEREMONY = re.compile(
    rf"ngày (?P<day>[0-9]{{1,2}}) (?P<month>[0-9]{{1,2}}) (?P<year>[1-9][0-9]{{3}}) "
    rf"(?P<event>lễ chào cờ) (?:ở|tại) (?P<local>{_NAME}) "
    r"diễn ra lúc nào và ở đâu")


# Stable factual field contracts; these are not entity aliases or a new source
# of knowledge. Each pattern still needs a unique reviewed question and the
# corresponding affirmative answer shape below.
_RIVER_PAIR = re.compile(rf"(?P<site>{_NAME}) nằm giữa hai (?:dòng|con) sông nào")
_HILL = re.compile(rf"(?P<site>{_NAME}) nằm trên ngọn đồi nào")
_RIVER_ENDPOINTS = re.compile(
    rf"dòng sông dưới (?P<site>cầu {_NAME}) (?:ở|tại) (?P<local>{_NAME}) "
    r"bắt nguồn từ đâu và ra biển ở đâu")
_HERITAGE_COMPONENTS = re.compile(rf"khu di sản (?P<site>{_NAME}) có những bộ phận nào")
_NAME_MEANING = re.compile(
    rf"tên (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) "
    rf"nghĩa là gì trong tiếng (?P<language>{_WORD})")

_TEMPLE_RIVER = re.compile(
    rf"(?P<site>{_NAME} tự) (?:ở|tại) (?P<local>{_NAME}) là chùa nào nằm ven sông nào")
_ASCENDING_TEMPLES = re.compile(
    rf"lên (?P<site>núi {_NAME}) (?:ở|tại) (?P<local>{_NAME}) "
    r"khách lần lượt gặp những đền nào trên đường lên đỉnh")
_ENTRANCE_BRIDGE = re.compile(
    rf"cây cầu đá cong trên trục đường vào chính điện (?P<site>{_NAME}) tên là gì")
_STAIR_SHAPE = re.compile(
    rf"từ sân (?P<site>nhà cổ {_NAME}) (?:ở|tại) (?P<local>{_NAME}) "
    r"lối thang chính dẫn lên nhà có hình gì")

_FOUNDING_ALIAS = re.compile(rf"(?P<site>{_NAME}) xây năm nào và còn có tên gọi nào khác")
_MONARCH_LINK = re.compile(
    rf"tên (?P<site>núi {_NAME}) (?:ở|tại) (?P<local>{_NAME}) gắn với vị vua nào")
_PERSON_EVENT = re.compile(
    rf"(?P<site>núi {_NAME}) (?:ở|tại) (?P<local>{_NAME}) gắn với sự kiện gì của (?P<person>{_NAME})")
_FOUNDING_PURPOSE = re.compile(rf"(?P<site>{_NAME}) được lập vào thời gian nào và để làm gì")
_FOUNDING_ROLE = re.compile(
    rf"(?P<person>{_NAME}) giữ vai trò gì khi (?P<site>{_NAME}) thành lập (?:ở|tại) (?P<local>{_NAME})")
_HISTORICAL_PRESS = re.compile(rf"tờ báo nào từng được làm bí mật ngay trong (?P<site>{_NAME})")
_SCENT_MATERIAL = re.compile(
    rf"(?P<site>hương {_NAME}) (?:ở|tại) (?P<local>{_NAME}) có mùi thơm đặc trưng từ đâu")


# Interpretation questions require the named object/group and the specific
# relation. Parent-topic rows without this scope cannot answer them.
_DESIGN_INSPIRATION = re.compile(rf"(?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) lấy cảm hứng từ hình tượng nào")
_FUNDING_PURPOSE = re.compile(rf"ai (?:đã )?góp tiền xây (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) và để làm gì")
_CRAFT_DUAL_USE = re.compile(rf"(?P<site>tranh {_NAME}) (?:ở|tại) (?P<local>{_NAME}) chỉ dùng để thờ cúng hay còn dùng để trang trí")
_PERFORMANCE_STAGES = re.compile(rf"một cuộc (?P<site>(?:hát|múa) {_NAME}) (?:ở|tại) (?P<local>{_NAME}) thường có những chặng nào")
_LIVELIHOOD_TOURISM = re.compile(rf"một số ngư dân (?P<group>{_NAME}) trên (?P<local>{_NAME}) có sinh kế gì gắn với du lịch")
_ROOF_MATERIAL = re.compile(rf"người (?P<group>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) dùng loại ngói nào lợp nhà sàn truyền thống")
_INTERPRETATION_KINDS = {"DESIGN_INSPIRATION", "FUNDING_PURPOSE", "CRAFT_DUAL_USE", "PERFORMANCE_STAGES", "LIVELIHOOD_TOURISM", "ROOF_MATERIAL"}
_UNRESOLVED_VALUE = re.compile(r"\b(?:nào|gì|ai|chưa rõ|không rõ|nơi khác|đang chờ|tạm ghi|vân vân|bất kỳ|bất cứ|này|đó|kia)\b")


def _contains(text, name):
    return bool(name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text))


def site_detail_plan(query, recognition):
    if (not isinstance(query, str) or not 0 < len(query) <= 280
            or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities")
            or recognition.get("unresolved_geographic_mentions")):
        return None
    entities = recognition.get("entities") or []
    spans = recognition.get("mention_spans") or []
    if len(entities) != 1 or len(spans) != 1:
        return None
    entity = entities[0]
    if (entity.get("is_geographic") is not True
            or entity.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE"}
            or not entity.get("entity_id") or spans[0].get("entity_id") != entity["entity_id"]):
        return None
    question = normalize(query)
    # Decompose only independently parsed field contracts; never search
    # arbitrary nearby prose or relax an unresolved entity.
    from reviewed_field_decomposition import parse_field
    unresolved = recognition.get("unresolved_specific") or []
    if not unresolved and (field := parse_field(query)):
        if field["local"] != normalize(entity["name"]):
            return None
        job = {"entity": entity, "facet": field["facet"], "label": field["label"], "strict": True,
               "site_detail": {"kind": "FIELD_BUNDLE", "question": question, "parts": field}, "year": None}
        return {"action": "LOOKUP", "scope_mode": "EXACT_DETAIL", "duration_minutes": None,
                "topics": [field["facet"]], "excluded_topics": [], "jobs": [job],
                "site_detail_intent": field["intent"], "specialist_detail_scope": True,
                "shared_qualified_gap_scope": True, "year": None}
    from ranked_local_fields import parse_request, can_bind_unindexed
    if field := parse_request(query, entity["name"]):
        if unresolved and not can_bind_unindexed(field, unresolved):
            return None
        job = {"entity": entity, "facet": field["facet"], "label": field["label"], "strict": True,
               "site_detail": {"kind": "RANKED_LOCAL_FIELD", "question": question, "parts": field},
               "year": None}
        return {"action": "LOOKUP", "scope_mode": "EXACT_DETAIL", "duration_minutes": None,
                "topics": [field["facet"]], "excluded_topics": [], "jobs": [job],
                "site_detail_intent": field["intent"], "specialist_detail_scope": True,
                "shared_qualified_gap_scope": True, "year": None}
    if unresolved:
        return None
    # The one explicit either/both use contract asks for both roles; it is
    # not permission to treat other alternatives as definite factual claims.
    if _NEGATION.search(question) and not (_CRAFT_DUAL_USE.fullmatch(question)
            and not _NEGATION.search(question.replace(" hay còn dùng để trang trí", ""))):
        return None
    matched = None
    for kind, pattern, facet, intent, label in (
            ("BATTLE_ASSOCIATION", _BATTLE, "topic:12", "HISTORY", "trận đánh gắn với di tích"),
            ("ROOM_LAYOUT", _LAYOUT, "topic:27", "ARCHITECTURE", "số phòng và bố trí phòng cuối"),
            ("DATED_CEREMONY", _CEREMONY, "topic:12", "HISTORY", "giờ và địa điểm nghi lễ"),
            ("RIVER_PAIR", _RIVER_PAIR, "topic:01", "GEOGRAPHY", "hai dòng sông"),
            ("HILL", _HILL, "topic:01", "GEOGRAPHY", "tên ngọn đồi"),
            ("RIVER_ENDPOINTS", _RIVER_ENDPOINTS, "topic:01", "GEOGRAPHY", "nguồn và cửa sông"),
            ("HERITAGE_COMPONENTS", _HERITAGE_COMPONENTS, "topic:27", "ARCHITECTURE", "các bộ phận di sản"),
            ("NAME_MEANING", _NAME_MEANING, "topic:10", "CULTURE", "nghĩa tên gọi"),
            ("TEMPLE_RIVER", _TEMPLE_RIVER, "topic:01", "GEOGRAPHY", "tên chùa và dòng sông"),
            ("ASCENDING_TEMPLES", _ASCENDING_TEMPLES, "topic:01", "GEOGRAPHY", "thứ tự các đền"),
            ("ENTRANCE_BRIDGE", _ENTRANCE_BRIDGE, "topic:27", "ARCHITECTURE", "tên cầu dẫn vào chính điện"),
            ("STAIR_SHAPE", _STAIR_SHAPE, "topic:27", "ARCHITECTURE", "hình dáng cầu thang"),
            ("FOUNDING_ALIAS", _FOUNDING_ALIAS, "topic:12", "HISTORY", "năm xây dựng và tên gọi khác"),
            ("MONARCH_LINK", _MONARCH_LINK, "topic:12", "HISTORY", "vị vua gắn với tên địa danh"),
            ("PERSON_EVENT", _PERSON_EVENT, "topic:12", "HISTORY", "sự kiện lịch sử của nhân vật"),
            ("FOUNDING_PURPOSE", _FOUNDING_PURPOSE, "topic:12", "HISTORY", "thời gian và mục đích thành lập"),
            ("FOUNDING_ROLE", _FOUNDING_ROLE, "topic:12", "HISTORY", "vai trò khi tổ chức thành lập"),
            ("HISTORICAL_PRESS", _HISTORICAL_PRESS, "topic:12", "HISTORY", "tên ấn phẩm lịch sử"),
            ("SCENT_MATERIAL", _SCENT_MATERIAL, "topic:25", "CULTURE", "nguồn nguyên liệu tạo hương"),
            ("DESIGN_INSPIRATION", _DESIGN_INSPIRATION, "topic:27", "ARCHITECTURE", "hình tượng tạo cảm hứng kiến trúc"),
            ("FUNDING_PURPOSE", _FUNDING_PURPOSE, "topic:15", "PEOPLE", "người góp tiền và mục đích xây dựng"),
            ("CRAFT_DUAL_USE", _CRAFT_DUAL_USE, "topic:18", "CULTURE", "công dụng thờ cúng và trang trí"),
            ("PERFORMANCE_STAGES", _PERFORMANCE_STAGES, "topic:22", "CULTURE", "trình tự các chặng diễn xướng"),
            ("LIVELIHOOD_TOURISM", _LIVELIHOOD_TOURISM, "topic:17", "PEOPLE", "sinh kế du lịch của nhóm ngư dân"),
            ("ROOF_MATERIAL", _ROOF_MATERIAL, "topic:27", "ARCHITECTURE", "loại ngói lợp nhà sàn")):
        if match := pattern.fullmatch(question):
            matched = (kind, match.groupdict(), facet, intent, label)
            break
    if not matched:
        return None
    kind, parts, facet, intent, label = matched
    name = normalize(entity.get("name"))
    scope = parts.get("local") or parts.get("site") or ""
    if not _contains(scope, name):
        # A qualified exact landmark may be recognized with its city as
        # one span. Still bind the canonical landmark, not the city alone.
        if kind not in {"DESIGN_INSPIRATION", "FUNDING_PURPOSE"} or parts.get("site") != name:
            return None
    # Never allow a list or an alternative site/locality to be silently reduced.
    if any(re.search(r"\b(?:và|hoặc|hay)\b", value) for value in parts.values()):
        return None
    requested_date = None
    if kind == "DATED_CEREMONY":
        try:
            requested_date = date(int(parts["year"]), int(parts["month"]), int(parts["day"]))
        except ValueError:
            return None
        if requested_date >= date.today() or parts["local"] != name:
            return None
    job = {"entity": entity, "facet": facet, "label": label, "strict": True,
           "site_detail": {"kind": kind, "question": question, "parts": parts,
                           "date": requested_date.isoformat() if requested_date else None},
           # A dated ceremony is checked against its explicit day, not a
           # separate event_year metadata field that older reviewed rows omit.
           "year": None}
    if kind == "CRAFT_DUAL_USE":
        job["required_roles"] = (("công dụng thờ cúng", r"\btho cung\b"),
                                 ("công dụng trang trí", r"\btrang tri\b"))
    return {"action": "LOOKUP", "scope_mode": "EXACT_DETAIL", "duration_minutes": None,
            "topics": [facet], "excluded_topics": [], "jobs": [job],
            "site_detail_intent": intent, "specialist_detail_scope": True,
            "shared_qualified_gap_scope": True,
            "year": str(requested_date.year) if requested_date else None}


def _eligible(row, job):
    entity = job["entity"]
    detail = job["site_detail"]
    if detail["kind"] == "FIELD_BUNDLE":
        from reviewed_field_decomposition import cross_field_lineage
        question_matches = cross_field_lineage(row, detail["parts"])
    elif detail["kind"] == "RANKED_LOCAL_FIELD":
        from ranked_local_fields import same_request
        question_matches = same_request(row, detail["parts"])
    else:
        question_matches = normalize(row.get("question")) == detail["question"]
    if (row.get("entity_id") != entity["entity_id"] or row.get("entity") != entity["name"]
            or row.get("topic_id") != job["facet"] or row.get("related_entity_id")
            or not question_matches
            or row.get("publication_authorized") is not True
            or row.get("curator_approved_for_publication") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("identity_resolution_status") != "SAME_ENTITY_CONFIRMED"
            or row.get("rights_status") != "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            or row.get("conflicts") or row.get("conflict_count")
            or type(row.get("revision")) is not int or row["revision"] < 1
            or not isinstance(row.get("origin_candidate_ids"), list)
            or not row["origin_candidate_ids"]
            or not isinstance(row.get("scope"), str) or not row["scope"].strip()
            or not isinstance(row.get("value"), str) or len(row["value"]) > 500):
        return False
    try:
        validate_ledger_record(row)
        if not has_public_evidence(row):
            return False
        urls = row["sources"]
        citations = claim_citations(row)
        if (len(set(urls)) != len(urls) or len(citations) != len(urls)
                or len(row["provenance"]) != len(urls)):
            return False
        return all(
            item.get("status") == "VERIFIED"
            and not requires_curator_review(item)
            and not item.get("conflicts") and not item.get("conflict_count")
            and temporal_status(item) == "CURRENT_OR_UNDATED"
            and item.get("review_method") in {"PUBLISHER_PAGE_TEXT", "INDEXED_PUBLISHER_EXCERPT"}
            and all(isinstance(item.get(k), str) and item[k].strip() for k in ("source", "locator"))
            and type(item.get("revision")) is int
            and all(item.get(k) == row[k] for k in ("entity_id", "topic_id", "revision"))
            for item in citations)
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def unique_site_question(rows, job):
    detail = job["site_detail"]
    if detail["kind"] == "FIELD_BUNDLE":
        from reviewed_field_decomposition import compatible_source_question, competing_field_assertion
        return sum(compatible_source_question(row, detail["parts"])
                   or competing_field_assertion(row, detail["parts"]) for row in rows) == 1
    if detail["kind"] == "RANKED_LOCAL_FIELD":
        from ranked_local_fields import competing
        return sum(competing(row, detail["parts"]) for row in rows) == 1
    return sum(normalize(row.get("question")) == detail["question"] for row in rows) == 1


def site_field_projection(row, job):
    """Exact excerpt only from a fully eligible approved record."""
    if job["site_detail"]["kind"] not in {"FIELD_BUNDLE", "RANKED_LOCAL_FIELD"} or not _eligible(row, job):
        return None
    if job["site_detail"]["kind"] == "RANKED_LOCAL_FIELD":
        from ranked_local_fields import project
        return project(row, job["site_detail"]["parts"])
    from reviewed_field_decomposition import project_field
    return project_field(row, job["site_detail"]["parts"])



def site_partial_craft_projection(row, job):
    """An independently reviewed single use is evidence, not a full answer.

    Retain only the exact affirmative role and let synthesis hold the other.
    The full-field support predicate remains unchanged.
    """
    detail = job.get("site_detail", {})
    if detail.get("kind") != "CRAFT_DUAL_USE" or not _eligible(row, job):
        return None
    if (row.get("domain") != "CULTURE" or row.get("event_year") is not None
            or row.get("event_date") is not None):
        return None
    raw = row["value"].strip()
    value = normalize(raw)
    if (_NEGATION.search(value) or _UNRESOLVED_VALUE.search(value)
            or re.search(r"[!?;\n]", raw) or "." in raw.removesuffix(".")):
        return None
    site, local = (re.escape(detail["parts"][key]) for key in ("site", "local"))
    if re.fullmatch(rf"(?:ở|tại) {local} {site} có loại dùng (?:trong|để) (?:thờ cúng|trang trí)", value):
        return raw
    return None


def supports_site_detail(row, job):
    if job["site_detail"]["kind"] == "FIELD_BUNDLE":
        return bool(site_field_projection(row, job))
    if not _eligible(row, job):
        return False
    detail = job["site_detail"]
    parts = detail["parts"]
    raw = row["value"].strip()
    value = normalize(raw)
    if _NEGATION.search(value) or re.search(r"[?？]", raw):
        return False
    kind = detail["kind"]
    if kind in _INTERPRETATION_KINDS:
        return _interpretation_assertion(row, job, raw, value, kind, parts)
    # Do not join unrelated sentences into a positive claim. The built-
    # heritage format has exactly two affirmative sentences; the historical
    # event formats each have just one.
    sentences = re.split(r"\.\s+", raw.removesuffix("."))
    if (len(sentences) != (2 if kind in {"ROOM_LAYOUT", "FOUNDING_ALIAS"} else 1)
            or any(re.search(r"[.!?;\n]", sentence) for sentence in sentences)):
        return False
    if kind in {"FOUNDING_ALIAS", "MONARCH_LINK", "PERSON_EVENT", "FOUNDING_PURPOSE",
                "FOUNDING_ROLE", "HISTORICAL_PRESS", "SCENT_MATERIAL"}:
        site = re.escape(parts["site"])
        local = re.escape(parts.get("local", ""))
        person = re.escape(parts.get("person", ""))
        yr = r"[1-9][0-9]{2,3}"
        if kind == "SCENT_MATERIAL":
            if (row.get("domain") != "CULTURE" or row.get("event_year") is not None
                    or row.get("event_date") is not None):
                return False
            return bool(re.fullmatch(
                rf"{site} (?:ở|tại) {local} có mùi thơm từ {_NAME}(?: trong đó có {_NAME})?", value))
        if row.get("domain") != "HISTORY":
            return False
        if kind == "FOUNDING_ALIAS":
            province = normalize(job["entity"].get("province", ""))
            suffix = (rf"(?: (?:ở|tại) {re.escape(province)})?"
                      if province and parts["site"] == normalize(job["entity"]["name"]) else "")
            match = re.fullmatch(
                rf"{_NAME} cho xây {site}{suffix} (?:vào )?năm (?P<year>{yr}) "
                rf"(?P<alias>{_NAME}) là một tên gọi khác của (?:kinh thành|di tích|công trình) này", value)
            return bool(match and match["alias"] != parts["site"]
                        and int(match["year"]) <= date.today().year
                        and row.get("event_year") in (None, int(match["year"]))
                        and not row.get("event_date"))
        if kind == "MONARCH_LINK":
            match = re.fullmatch(
                rf"tên {site} (?:ở|tại) {local} gắn với bài thơ của vua {_NAME} "
                rf"được khắc trên vách núi năm (?P<year>{yr})", value)
            return bool(match and row.get("event_year") in (None, int(match["year"])) and int(match["year"]) <= date.today().year and not row.get("event_date"))
        if kind == "PERSON_EVENT":
            match = re.fullmatch(
                rf"năm (?P<year>{yr}) {person} lên ngôi hoàng đế ở {site} (?:tại|ở) {local} "
                rf"và lấy niên hiệu {_NAME}", value)
            return bool(match and row.get("event_year") in (None, int(match["year"])) and int(match["year"]) <= date.today().year and not row.get("event_date"))
        if kind == "FOUNDING_PURPOSE":
            match = re.fullmatch(
                rf"{_NAME} lập {site} (?:trong giai đoạn|vào năm|năm) (?P<first>{yr})"
                rf"(?: (?P<last>{yr}))? để {_NAME}", value)
            return bool(match and (not match["last"] or int(match["first"]) <= int(match["last"]))
                        and int(match["last"] or match["first"]) <= date.today().year
                        and row.get("event_year") in (None, int(match["first"])) and not row.get("event_date"))
        if kind == "FOUNDING_ROLE":
            match = re.fullmatch(
                rf"khi {site} được thành lập (?:ở|tại) {local} ngày (?P<day>[0-9]{{1,2}}) "
                rf"(?P<month>[0-9]{{1,2}}) (?P<year>{yr}) {person} là {_NAME}", value)
            if not match:
                return False
            try:
                actual = date(int(match["year"]), int(match["month"]), int(match["day"]))
            except ValueError:
                return False
            return (actual < date.today() and row.get("event_year") in (None, actual.year)
                    and row.get("event_date") in (None, actual.isoformat()))
        if kind == "HISTORICAL_PRESS":
            match = re.fullmatch(
                rf"từ tháng (?P<month>[0-9]{{1,2}}) (?P<year>{yr}) {_NAME} bị giam tại {site} "
                rf"bí mật xuất bản báo {_NAME}", value)
            return bool(match and 1 <= int(match["month"]) <= 12
                        and row.get("event_year") in (None, int(match["year"])) and int(match["year"]) <= date.today().year and not row.get("event_date"))
        return False
    if kind in {"RIVER_PAIR", "HILL", "RIVER_ENDPOINTS", "HERITAGE_COMPONENTS", "NAME_MEANING",
                "TEMPLE_RIVER", "ASCENDING_TEMPLES", "ENTRANCE_BRIDGE", "STAIR_SHAPE"}:
        if row.get("event_year") is not None or row.get("event_date") is not None:
            return False
        site = re.escape(parts["site"])
        local = re.escape(parts.get("local", ""))
        # A location qualifier not present in the question is permissible only
        # for a named catalog site with the matching registered province.
        entity = job["entity"]
        province = normalize(entity.get("province", ""))
        province_suffix = (
            rf"(?: (?:ở|tại) {re.escape(province)})?"
            if province and parts["site"] == normalize(entity["name"]) else ""
        )
        if kind == "RIVER_PAIR":
            if row.get("domain") != "GEOGRAPHY":
                return False
            match = re.fullmatch(
                rf"(?:vùng đồng bằng nơi xây )?{site}{province_suffix} "
                rf"nằm giữa hai (?:con|dòng) sông (?:là )?sông (?P<a>{_NAME}) và sông (?P<b>{_NAME})", value)
            return bool(match and match["a"] != match["b"]
                        and not any(re.search(r"\b(?:và|hay|hoặc)\b", match[k]) for k in ("a", "b")))
        if kind == "HILL":
            return row.get("domain") == "GEOGRAPHY" and bool(re.fullmatch(
                rf"{site} nằm trên (?:ngọn )?đồi {_NAME}", value))
        if kind == "RIVER_ENDPOINTS":
            return row.get("domain") == "GEOGRAPHY" and bool(re.fullmatch(
                rf"sông {_NAME} (?:ở|tại) {local} bắt nguồn từ {_NAME} "
                rf"chảy dưới {site} rồi đổ ra biển (?:tại|ở) {_NAME}", value))
        if kind == "HERITAGE_COMPONENTS":
            if row.get("domain") not in {"DESTINATION", "ARCHITECTURE"} or "architecture_annotations" in row:
                return False
            # Punctuation is significant: require at least two distinct
            # named components, not a free-form explanation.
            prefix = re.compile(
                rf"phạm vi di sản {site}{province_suffix} gồm ")
            match = prefix.match(value)
            if not match or " và " not in value[match.end():]:
                return False
            # Extract the original list to preserve comma boundaries.
            raw_list = re.split(r"\bgồm\b", raw.removesuffix("."), flags=re.IGNORECASE)
            if len(raw_list) != 2:
                return False
            components = [normalize(c) for c in re.split(r",|\bvà\b", raw_list[1], flags=re.IGNORECASE)]
            return (len(components) >= 2 and len(set(components)) == len(components)
                    and all(re.fullmatch(_NAME, c) for c in components))
        if kind == "NAME_MEANING":
            return row.get("domain") == "HERITAGE" and bool(re.fullmatch(
                rf"trong tiếng {re.escape(parts['language'])} tên {site} (?:ở|tại) {local} "
                rf"có nghĩa là {_NAME}", value))
        if kind == "TEMPLE_RIVER":
            return row.get("domain") == "GEOGRAPHY" and bool(re.fullmatch(
                rf"{site} là tên gọi khác của chùa {_NAME} (?:ở|tại) {local} "
                rf"bên bờ (?:nam|bắc|đông|tây) sông {_NAME}", value))
        if kind == "ASCENDING_TEMPLES":
            if row.get("domain") != "GEOGRAPHY":
                return False
            match = re.fullmatch(
                rf"ở khu đền {_NAME} (?:tại|ở) {local} ba ngôi đền trên {site} "
                rf"lần lượt từ thấp lên cao là đền (?P<a>{_NAME}) đền (?P<b>{_NAME}) và đền (?P<c>{_NAME})", value)
            return bool(match and len({match[k] for k in ("a", "b", "c")}) == 3
                        and all(not re.search(r"\b(?:đền|và)\b", match[k]) for k in ("a", "b", "c")))
        if kind in {"ENTRANCE_BRIDGE", "STAIR_SHAPE"}:
            if row.get("domain") not in {"DESTINATION", "ARCHITECTURE"} or "architecture_annotations" in row:
                return False
            if kind == "ENTRANCE_BRIDGE":
                return bool(re.fullmatch(
                    rf"cây cầu đá cong ở lối vào chính điện {site} tên là {_NAME}(?: còn gọi là cầu {_NAME})?", value))
            return bool(re.fullmatch(
                rf"trước {site} (?:ở|tại) {local} {_COUNT} cầu thang hình {_NAME} "
                rf"dẫn từ sân lên (?:gian giữa|nhà|hiên)", value))
        return False
    if kind == "BATTLE_ASSOCIATION":
        if row.get("domain") != "HISTORY":
            return False
        site, locality, era = (re.escape(parts[k]) for k in ("site", "local", "era"))
        match = re.fullmatch(
            rf"{site} (?:ở|tại) {locality} gắn với (?:chiến thắng|trận đánh|trận chiến) "
            rf"(?P<description>{_NAME}(?: {_NAME})?) năm (?P<year>[1-9][0-9]{{2,3}})", value)
        if not match or not re.search(rf"\b(?:nhà|thời|triều) {era}\b", match["description"]):
            return False
        return row.get("event_year") in (None, int(match["year"])) and not row.get("event_date")
    if kind == "ROOM_LAYOUT":
        # A legacy DESTINATION-labelled claim can support this specific
        # architecture question only after the full original question,
        # site, two requested fields and every citation have been checked.
        if (row.get("domain") not in {"DESTINATION", "ARCHITECTURE"}
                or "architecture_annotations" in row or row.get("event_year") is not None
                or row.get("event_date") is not None):
            return False
        site = re.escape(parts["site"])
        return bool(re.fullmatch(
            rf"dãy nhà giam chính (?:tại|ở) (?:di tích )?{site} có {_COUNT} phòng "
            rf"phòng cuối (?:được )?chia thành {_COUNT} (?:xà lim|phòng nhỏ)", value))
    if kind == "DATED_CEREMONY":
        if row.get("domain") != "HISTORY":
            return False
        event = re.escape(parts["event"])
        match = re.fullmatch(
            rf"lúc (?P<hour>[0-9]{{1,2}}) giờ(?: (?P<minute>[0-9]{{1,2}}) phút)? "
            rf"ngày (?P<day>[0-9]{{1,2}}) (?P<month>[0-9]{{1,2}}) (?P<year>[1-9][0-9]{{3}}) "
            rf"{event} diễn ra (?:ở|tại) (?P<venue>{_NAME})", value)
        if not match or int(match["hour"]) > 23 or int(match["minute"] or 0) > 59:
            return False
        try:
            actual = date(int(match["year"]), int(match["month"]), int(match["day"]))
        except ValueError:
            return False
        venue = match["venue"]
        return (actual.isoformat() == detail["date"] and _contains(venue, parts["local"])
                and venue != parts["local"] and row.get("event_date") in (None, detail["date"])
                and row.get("event_year") in (None, actual.year))
    return False


def _interpretation_assertion(row, job, raw, value, kind, parts):
    """Check complete source statements; no inferred facts or facet relabeling."""
    if row.get("event_year") is not None or row.get("event_date") is not None:
        return False
    checked = value.replace("trong đó có", "") if kind == "PERFORMANCE_STAGES" else value
    if _UNRESOLVED_VALUE.search(checked) or re.search(r"[!?;\n]", raw):
        return False
    site, local, group = (re.escape(parts.get(k, "")) for k in ("site", "local", "group"))
    domain = row.get("domain")
    sentences = re.split(r"\.\s+", raw.removesuffix("."))
    if kind == "PERFORMANCE_STAGES":
        if domain != "CULTURE" or len(sentences) != 4:
            return False
        first, second, third, fourth = map(normalize, sentences)
        if not re.fullmatch(rf"một cuộc {site}(?: truyền thống)? (?:ở|tại) {local} có ba chặng", first):
            return False
        start = re.fullmatch(rf"mở đầu là (?P<stage>{_NAME})", second)
        middle = re.fullmatch(rf"tiếp đến là (?P<stage>{_NAME}?)(?: trong đó có {_NAME}(?: và {_NAME})?)?", third)
        end = re.fullmatch(rf"cuối cùng là (?P<stage>{_NAME})", fourth)
        return bool(start and middle and end and len({m["stage"].removeprefix("phần ") for m in (start, middle, end)}) == 3)
    if len(sentences) != 1:
        return False
    if kind == "DESIGN_INSPIRATION":
        if domain not in {"DESTINATION", "ARCHITECTURE"} or "architecture_annotations" in row:
            return False
        match = re.fullmatch(rf"hình dáng {site}(?: bắc qua sông {_NAME})? (?:ở|tại) {local} "
                             rf"(?:được )?lấy cảm hứng từ (?P<motif>{_NAME})", value)
        return bool(match and match["motif"] not in (parts["site"], parts["local"], "hình tượng", "một hình tượng", "hình tượng khác"))
    if kind == "FUNDING_PURPOSE":
        return domain == "PEOPLE" and bool(re.fullmatch(
            rf"(?:ở|tại) {local} (?:ông|bà) {_NAME} góp tiền (?:dựng|xây) {site} để "
            rf"(?:người dân|dân làng|khách|lữ khách) (?:dễ |có thể )?"
            rf"(?:qua sông|qua suối|đi lại|qua lại|đi qua cầu|nghỉ chân)(?: và có chỗ nghỉ chân)?", value))
    if kind == "CRAFT_DUAL_USE":
        return domain == "CULTURE" and bool(re.fullmatch(
            rf"(?:ở|tại) {local} {site} có cả loại dùng (?:trong|để) thờ cúng và loại dùng để trang trí", value))
    if kind == "LIVELIHOOD_TOURISM":
        return domain == "PEOPLE" and bool(re.fullmatch(
            rf"một số (?:gia đình )?ngư dân {group} làm nghề {_NAME} đưa khách tham quan làng chài trên {local}", value))
    if kind == "ROOF_MATERIAL":
        if domain not in {"DESTINATION", "ARCHITECTURE"} or "architecture_annotations" in row:
            return False
        match = re.fullmatch(rf"người {group} (?:ở|tại) {local} dùng ngói (?P<material>{_NAME}) để lợp mái nhà sàn truyền thống", value)
        return bool(match and match["material"] not in {"loại ngói", "một loại ngói", "khác", "thường"})
    return False
