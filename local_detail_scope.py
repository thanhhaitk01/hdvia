"""Narrow local questions whose answer needs the original reviewed wording."""
import re
import unicodedata

from knowledge_claims import claim_citations, has_public_evidence, validate_ledger_record
from knowledge_recognition import normalize
from learning_recheck import _valid_lineage
from source_freshness import temporal_status


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


_TERM = r"[^\W\d_]+(?: [^\W\d_]+){0,5}"
_PRODUCTS = r"(?:gạch ngói|gạch|ngói|gốm|đồ gốm|gốm sứ)"
_NEGATIVE = re.compile(r"\b(?:không|chưa|chẳng|có lẽ|dự kiến|bị bác bỏ|đính chính|hoặc|có phải)\b")


def _pattern(question, place):
    """Match full questions, capture variable terms and bind them in the assertion."""
    village = re.fullmatch(
        rf"(?:ở|tại) làng nghề ({_TERM}), {place}, (?:người dân|người thợ|thợ) "
        rf"(?:dùng|sử dụng) nguyên liệu (?:gì|nào)( tại chỗ)? để làm ({_PRODUCTS})\?"
        r"( giải thích(?: cho khách)? mối liên hệ với phù sa(?: và dẫn nguồn cụ thể)?\.?)?", question)
    if village:
        name, local, product, reasoning = village.groups()
        if set(name.split()) & {"và", "hay", "ở", "tại", "nào", "gì"}:
            return None
        label = f"nguyên liệu làm {product} ở làng nghề {name}"
        # If a link to sediment was requested, both clauses must identify
        # the same material. A name or a fuel used to heat the kiln is not enough.
        pattern = (rf"(?:ở|tại) làng nghề {re.escape(name)}, {place}, (?:người thợ|thợ|người dân) "
                   rf"(?:dùng|sử dụng) (đất sét|cao lanh){local or ''} để làm {product}")
        if reasoning:
            label += " và mối liên hệ với phù sa"
            pattern += (r"\. phù sa(?: mịn)? (?:lắng đọng|bồi tụ)(?: lâu ngày)? "
                        r"(?:góp phần )?(?:hình thành|tạo nên) (?:các )?(?:mỏ |nguồn )?\1")
        return "topic:25", "CULTURE", label, pattern
    if ask := re.fullmatch(rf"vì sao có nơi ở {place} dọn (sữa chua|chè) ({_TERM}) trong hai (cốc|bát|ly)\?", question):
        base, topping, container = map(re.escape, ask.groups())
        return ("topic:26", "FOOD", "cách phục vụ riêng từng phần",
                rf"(?P<publisher>báo {_TERM}) ghi nhận một cách phục vụ {base} {topping} ở {place}\. "
                rf"{base} lạnh được để riêng để khách có thể dùng cùng {topping}(?: và {_TERM})? ấm ở {container} thứ hai")
    if ask := re.fullmatch(rf'món nào (?:ở|tại) {place} được gọi là (?:“({_TERM})”|"({_TERM})")\?', question):
        alias = re.escape(ask[1] or ask[2])
        return ("topic:26", "FOOD", "tên gọi khác của món ăn",
                rf"(?:ở|tại) {place}, (?P<item>(?:bánh|bún|phở|cơm|chè|xôi|mì|gỏi|cháo) {_TERM})"
                rf"(?: còn)? được gọi là (?:bánh |món )?(?P<alias>{alias})")
    if ask := re.fullmatch(rf"ngư dân {place} kính gọi loài vật nào là ({_TERM})\?", question):
        return ("topic:20", "RELIGION", "tên gọi tôn kính của ngư dân",
                rf"(?P<title>{re.escape(ask[1])}) là tên ngư dân {place} kính gọi (?P<animal>(?:cá|rùa|chim|cua|tôm) {_TERM})")
    if ask := re.fullmatch(rf"trong (hát {_TERM}) {place}, (hát {_TERM}) là gì\?", question):
        return ("topic:18/customs", "CULTURE", "ý nghĩa thuật ngữ trong sinh hoạt dân gian",
                rf"trong {re.escape(ask[1])} {place}, {re.escape(ask[2])} là "
                rf"(?:hình thức|nghi thức|cách) (?:giao lưu|giao tiếp|kết nghĩa|đối đáp|hát|chào hỏi)(?: giữa {_TERM}(?: với {_TERM})?)?")
    if ask := re.fullmatch(rf"(đồ chua kẹp trong bánh mì(?: {_TERM})? {place}) thường là gì\?", question):
        return ("topic:26", "FOOD", "thành phần đồ chua kẹp bánh mì",
                rf"{re.escape(ask[1])} thường (?:có|gồm) (?:củ|rau|dưa|cà) {_TERM} ngâm chua")
    return None


def detail_job(query, recognition):
    if (not isinstance(query, str) or len(query) > 240 or recognition.get("purpose") != "LOOKUP"
            or recognition.get("unresolved_specific") or recognition.get("ambiguities")
            or recognition.get("unresolved_geographic_mentions")):
        return None
    entities = recognition.get("entities") or ()
    mentions = recognition.get("mention_spans") or ()
    if len(entities) != 1 or len(mentions) != 1:
        return None
    entity, span = entities[0], mentions[0]
    if (entity.get("is_geographic") is not True or not entity.get("entity_id")
            or entity.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE"}
            or span.get("entity_id") != entity["entity_id"]):
        return None
    surface = " ".join(normalize(query).split()[span["start"]:span["end"]])
    question = _text(query)
    if not surface or _NEGATIVE.search(question):
        return None
    detail = _pattern(question, re.escape(surface))
    if not detail:
        return None
    topic, domain, label, pattern = detail
    return {"entity": entity, "facet": topic, "strict": True, "label": label,
            "local_detail": (question, domain, pattern)}


def _current(record):
    return (record.get("status") == "VERIFIED" and not record.get("conflicts")
            and not record.get("conflict_count") and not record.get("related_entity_id")
            and record.get("publication_authorized", True) is True
            and record.get("curator_approved_for_publication", True) is True
            and record.get("rights_status", "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION")
            == "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            and record.get("identity_resolution_status", "SAME_ENTITY_CONFIRMED") == "SAME_ENTITY_CONFIRMED"
            and temporal_status(record) == "CURRENT_OR_UNDATED")


def _specific_name(name, *, dish=False):
    if re.search(r"\b(?:bất k[ỳì]|này|đó|kia|ấy|nọ|vô danh|hay|hoặc|khác|ở đây|vân vân|tương tự|"
                 r"đại loại|bên trên|như trên|bất cứ|chưa rõ|có thể|dường như)\b", name):
        return False
    # Some food names explicitly enumerate a pair of named dishes.
    if "và" in name.split():
        parts = name.split(" và ")
        return (dish and len(parts) == 2 and parts[0] != parts[1]
                and all(re.fullmatch(r"(?:bánh|bún|phở|cơm|chè|xôi|mì|gỏi|cháo) " + _TERM, p)
                        and "và" not in p.split() for p in parts))
    return True


def stored_name_supported(row):
    """A name that fails its original question cannot become a general fact."""
    question = row.get("question")
    if (not isinstance(question, str) or
            not _text(question).startswith(("ngư dân ", "món nào ở ", "món nào tại "))):
        return True
    from knowledge_recognition import recognize
    job = detail_job(question, recognize(question))
    return job is None or supports_detail(row, job)


def supports_detail(row, job):
    """Validate each contributor before the normal facet and dispatch checks."""
    question, domain, pattern = job["local_detail"]
    if (_text(row.get("question")) != question or row.get("entity") != job["entity"]["name"]
            or row.get("entity_id") != job["entity"]["entity_id"] or row.get("topic_id") != job["facet"]
            or row.get("domain") != domain or row.get("event_year") is not None
            or row.get("publication_authorized") is not True or row.get("curator_approved_for_publication") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("identity_resolution_status") != "SAME_ENTITY_CONFIRMED"
            or row.get("rights_status") != "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            or not _text(row.get("scope"))
            or row.get("event_date") is not None or not row.get("origin_candidate_ids") or not _valid_lineage(row)
            or not row.get("knowledge_id") or type(row.get("revision")) is not int):
        return False
    value = _text(row.get("value"))
    if (len(value) > 500 or _NEGATIVE.search(value)
            or re.search(r"\b(?:gì|nào|ai|tạm ghi|chỗ trống|đang chờ)\b", value)):
        return False
    match = re.fullmatch(pattern + r"\.?", value)
    if not match:
        return False
    groups = match.groupdict()
    scope = _text(row["scope"])
    if "publisher" in groups:
        if not re.fullmatch(r"cách phục vụ (?:từng )?được ghi nhận ở một quán"
                            r"(?:, không khái quát thành thông lệ toàn vùng)?", scope):
            return False
    elif _NEGATIVE.search(scope):
        return False
    if "animal" in groups and (groups["animal"] == groups["title"]
                               or not _specific_name(groups["animal"])):
        return False
    if "item" in groups:
        item = groups["item"].removesuffix(" còn")
        if (not _specific_name(item, dish=True)
                or item.removeprefix("bánh ") == groups["alias"].removeprefix("bánh ")):
            return False
    try:
        validate_ledger_record(row)
        if not _current(row) or not has_public_evidence(row):
            return False
        sources = claim_citations(row)
        if "publisher" in groups and not any(_text(s.get("source")) == groups["publisher"] for s in sources):
            return False
        return (len(sources) == len(row["sources"]) == len(row["provenance"])
                and all(_current(item) and _text(item.get("locator")) and _text(item.get("source"))
                        and item.get("review_method") == "PUBLISHER_PAGE_TEXT"
                        and type(item.get("revision")) is int
                        and all(item.get(k) == row[k] for k in ("entity_id", "topic_id", "revision"))
                        for item in sources))
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def unique_question(rows, job):
    # Be stricter about competing versions than accepting an exact quotation.
    key = normalize(job["local_detail"][0])
    return sum(normalize(r.get("question")) == key for r in rows) == 1
