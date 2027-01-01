"""One current destination, exact location and provincial identity only.

Natural geography, a named place's former names and its administrative
parent have separate authorities. A generic city, river or nearby-POI
record cannot answer one of these narrower questions.
"""
import re

from answer_recovery import _enabled
from coverage_registry import current_province_for_place
from knowledge_recognition import normalize
from reviewed_overview import _supported


_FIELDS = {
    "topic:01/location": ("GEOGRAPHY", "Vị trí"),
    "topic:14/province": ("ADMIN", "Đơn vị hành chính cấp tỉnh"),
    "topic:10/aliases": ("HISTORY", "Tên gọi khác"),
}
_UNIT = r"(?:don vi hanh chinh(?: cap tinh)?|tinh(?: thanh(?: pho)?)?)"
_PAIR = re.compile(
    rf"@ (?:nam )?(?:chinh xac )?o dau (?:va )?(?:thuoc|nam trong) {_UNIT} nao"
    r"(?: (?:va )?con (?:co ten goi|duoc goi) (?:khac )?la gi)?")
_LIST = re.compile(
    rf"vi tri(?: chinh xac| dia ly)? (?:va )?{_UNIT}"
    r"(?: (?:va )?(?:cac |nhung )?ten (?:goi )?khac)? (?:cua )?@(?: la gi)?")
_WHERE = re.compile(
    r"(?:@ (?:nam )?(?:chinh xac )?o dau|vi tri(?: chinh xac| dia ly)? (?:cua )?@(?: la gi| o dau)?)")
_ANCHOR = re.compile(
    r"\b(?:sông|vịnh|cao nguyên|biên giới với|giáp|hồ|núi|đảo|biển) ([^\W\d_]+)")
_ALIAS = re.compile(
    r"\b(?:tên|Tên|gọi là|biệt danh) ([^\W\d_]+|“[^”]{2,80}”)"
    r"|\b([^\W\d_]+) là (?:tên gọi|cách gọi xưa)")


def _location_fields(masked):
    body = normalize(masked, fold=True)
    body = re.sub(r"\bzzsubjectboundaryzz(?: zzsubjectboundaryzz)*\b", "@", body)
    body = re.sub(r"^(?:xin |hay )?(?:cho (?:toi |minh )?(?:hoi|biet)|gioi thieu ve) ", "", body)
    if _WHERE.fullmatch(body):
        return ("topic:01/location",)
    if _PAIR.fullmatch(body) or _LIST.fullmatch(body):
        return tuple(_FIELDS) if "ten " in body or "duoc goi" in body else tuple(_FIELDS)[:2]
    if re.fullmatch(rf"@ (?:thuoc|nam trong) {_UNIT} nao", body):
        return ("topic:14/province",)
    return ()


def _validated(row, entity, topic, province):
    value = row.get("value")
    if (row.get("entity_id") != entity["entity_id"] or row.get("entity") != entity["name"]
            or row.get("topic_id") != topic or row.get("domain") != _FIELDS[topic][0]
            or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("verification_method") != "MANUAL_AUTHORITATIVE_SOURCE_REVIEW"
            or row.get("evidence_grade") != "AUTHORITATIVE_SOURCE_SCOPED"
            or row.get("related_entity_id") or row.get("answer_scope") or row.get("valid_to")
            or row.get("question") or not isinstance(value, str) or not 0 < len(value) <= 600
            or not _supported(row)):
        return False
    # Require the exact printed names in addition to the ledger IDs. For a
    # changed unit (e.g. a province becoming a municipality) an old record
    # must not match just because the name of the destination hasn't changed.
    text = " " + normalize(value) + " "
    if " " + normalize(entity["name"]) + " " not in text:
        return False
    if topic == "topic:14/province":
        name = re.escape(normalize(province["name"]))
        return bool(re.search(rf" (?:thuộc {name}|{name} (?:là (?:đơn vị hành chính (?:cấp tỉnh )?)?)?trực thuộc trung ương) ", text))
    if topic == "topic:01/location":
        # A region alone is insufficient. Require a named geographic anchor.
        return bool(re.search(r" nằm (?:ở|trên|bên|trong|giữa|ven) ", text)
                    and any(name[0].isupper() for name in _ANCHOR.findall(value)))
    return any((after or before)[0].isupper() or after.startswith("“")
               for after, before in _ALIAS.findall(value.replace(entity["name"], "")))


def location_answer(masked, recognition):
    """Fail back to the dated registry unless every requested field verifies."""
    subjects = recognition.get("entities") or ()
    if (len(subjects) != 1 or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or recognition.get("unresolved_geographic_mentions")
            or len(recognition.get("mention_spans") or ()) != 1 or not _enabled()):
        return None
    subject = subjects[0]
    if (not subject.get("is_geographic") or subject.get("entity_type") not in {"DESTINATION", "PROVINCE"}
            or subject.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE"}):
        return None
    topics = _location_fields(masked)
    province = current_province_for_place(subject) if topics else None
    if not province:
        return None
    from knowledge_cognition import _typed_index, _synthesize_facets
    index = _typed_index()[1]
    jobs = []
    for topic in topics:
        rows = index.get((subject["entity_id"], topic), ())
        if len(rows) != 1 or not _validated(rows[0], subject, topic, province):
            return None
        jobs.append({"facet": topic, "entity": subject, "strict": True, "label": _FIELDS[topic][1]})
    plan = {"action": "LOOKUP", "jobs": jobs, "topics": list(topics), "scope_mode": "SHARED",
            "duration_minutes": None}
    result = _synthesize_facets(plan, index, allow_catalog=False)
    if result["data_status"] == "VERIFIED" and len(result["knowledge_evidence"]) == len(topics):
        # Self-contained sentences already identify the place and scope.
        result["answer"] = "\n\n".join(e["fact"] for e in result["knowledge_evidence"])
        return result
    return None
