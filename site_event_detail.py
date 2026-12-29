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


def _contains(text, name):
    return bool(name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text))


def site_detail_plan(query, recognition):
    if (not isinstance(query, str) or not 0 < len(query) <= 280
            or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or recognition.get("unresolved_geographic_mentions")):
        return None
    entities = recognition.get("entities") or []
    spans = recognition.get("mention_spans") or []
    if len(entities) != 1 or len(spans) != 1:
        return None
    entity = entities[0]
    if (entity.get("is_geographic") is not True
            or entity.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE"}
            or not entity.get("entity_id") or spans[0]["entity_id"] != entity["entity_id"]):
        return None
    question = normalize(query)
    if _NEGATION.search(question):
        return None
    matched = None
    for kind, pattern, facet, intent, label in (
            ("BATTLE_ASSOCIATION", _BATTLE, "topic:12", "HISTORY", "trận đánh gắn với di tích"),
            ("ROOM_LAYOUT", _LAYOUT, "topic:27", "ARCHITECTURE", "số phòng và bố trí phòng cuối"),
            ("DATED_CEREMONY", _CEREMONY, "topic:12", "HISTORY", "giờ và địa điểm nghi lễ")):
        if match := pattern.fullmatch(question):
            matched = (kind, match.groupdict(), facet, intent, label)
            break
    if not matched:
        return None
    kind, parts, facet, intent, label = matched
    name = normalize(entity.get("name"))
    scope = parts.get("local") or parts.get("site") or ""
    if not _contains(scope, name):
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
    return {"action": "LOOKUP", "scope_mode": "EXACT_DETAIL", "duration_minutes": None,
            "topics": [facet], "excluded_topics": [], "jobs": [job],
            "site_detail_intent": intent, "specialist_detail_scope": True,
            "shared_qualified_gap_scope": True,
            "year": str(requested_date.year) if requested_date else None}


def _eligible(row, job):
    entity = job["entity"]
    if (row.get("entity_id") != entity["entity_id"] or row.get("entity") != entity["name"]
            or row.get("topic_id") != job["facet"] or row.get("related_entity_id")
            or normalize(row.get("question")) != job["site_detail"]["question"]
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
    return sum(normalize(row.get("question")) == job["site_detail"]["question"] for row in rows) == 1


def supports_site_detail(row, job):
    if not _eligible(row, job):
        return False
    detail = job["site_detail"]
    parts = detail["parts"]
    raw = row["value"].strip()
    value = normalize(raw)
    if _NEGATION.search(value) or re.search(r"[?？]", raw):
        return False
    kind = detail["kind"]
    # Do not join unrelated sentences into a positive claim. The built-
    # heritage format has exactly two affirmative sentences; the historical
    # event formats each have just one.
    sentences = re.split(r"\.\s+", raw.removesuffix("."))
    if (len(sentences) != (2 if kind == "ROOM_LAYOUT" else 1)
            or any(re.search(r"[.!?;\n]", sentence) for sentence in sentences)):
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
