"""Read a single reviewed pottery technique without identifying a new place."""
import re
import unicodedata

from knowledge_claims import claim_citations, has_public_evidence, validate_ledger_record
from learning_recheck import reviewed_answer, traceable


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _address(name):
    return r"(?:ở|tại) " + re.escape(name) + r", (?:người làm|thợ|nghệ nhân) gốm "


def craft_process_scope(question, recognition):
    if (not isinstance(question, str) or len(question) > 180 or not isinstance(recognition, dict)
            or recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or recognition.get("unresolved_geographic_mentions")):
        return None
    places = recognition.get("entities") or []
    if len(places) != 1 or not isinstance(places[0], dict):
        return None
    place = places[0]
    name, eid = _text(place.get("name")), place.get("entity_id")
    if (not name or not isinstance(eid, str) or place.get("entity_type") != "DESTINATION"
            or place.get("is_geographic") is not True
            or _text(place.get("province")) not in {"tỉnh " + name, "thành phố " + name}
            or not ((place.get("recognition_status") == "CATALOG" and eid.startswith("dst:"))
                    or (place.get("recognition_status") == "NAME_REFERENCE" and eid.startswith("rec:")))):
        return None
    # A craft label is text within the claim, never a village ID or a map pin.
    match = re.fullmatch(_address(name) + r"([^\W\d_]+(?: [^\W\d_]+){0,4}) "
                         r"tạo (?:hình|dáng) sản phẩm (?:bằng cách nào|như thế nào)\??", _text(question))
    if not match or set(match[1].split()) & {"không", "chưa", "và", "hay", "hoặc", "ở", "tại", "nào", "gì"}:
        return None
    return eid, name, match[1]


# Require a positive tool or forming action. A material, general introduction,
# unrelated second sentence or unsupported qualification cannot fill this slot.
_TOOL = r"(?:(?:đôi |bàn )?tay|khuôn(?: gỗ)?|bàn xoay)"
_FORM = r"(?:nặn|nắn|vuốt|ép|uốn)"
_TECHNIQUE = (rf"(?:dùng|sử dụng) {_TOOL} (?:để )?tạo (?:hình|dáng)(?: sản phẩm| đồ gốm)?"
              rf"|tạo (?:hình|dáng)(?: sản phẩm| đồ gốm)? bằng {_TOOL}")
_DETAIL = (rf"(?:người thợ|thợ gốm|họ) (?:dùng {_TOOL} )?{_FORM}(?: và {_FORM})? "
           r"(?:khối )?đất(?: sét)?(?: vào khuôn| thành (?:dáng )?sản phẩm)?")


def select_craft_process(question, recognition, load_rows):
    """Caller controls the active or frozen ledger scope. No publication or fallback here."""
    scope = craft_process_scope(question, recognition)
    if not scope:
        return None
    eid, name, craft = scope
    subject = _address(name) + re.escape(craft)
    # Match only the equivalent forms admitted by the same exact-scope parser.
    # Different wording must not hide a second competing claim for that scope.
    matches = [r for r in load_rows() if isinstance(r, dict) and r.get("entity_id") == eid
               and r.get("topic_id") == "topic:25" and r.get("domain") == "CULTURE"
               and craft_process_scope(r.get("question"), recognition) == scope]
    if len(matches) != 1:
        return None
    row = matches[0]
    if (_text(row.get("entity")) != name or row.get("related_entity_id") or row.get("event_year") is not None
            or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or type(row.get("revision")) is not int
            or not re.fullmatch(subject + rf" (?:{_TECHNIQUE})(?:\. {_DETAIL})?\.?", _text(row.get("value")))):
        return None
    try:
        validate_ledger_record(row)
        if not has_public_evidence(row):
            return None
        sources = claim_citations(row)
        if (len(sources) != len(row["sources"]) or any(
                type(item.get("revision")) is not int or item.get("status") != "VERIFIED"
                or item.get("entity_id") != eid
                or item.get("topic_id") != row["topic_id"] or item.get("revision") != row["revision"]
                for item in sources)):
            return None
        result = reviewed_answer(row)
        return result if result and traceable(result, row) else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None

