"""Read-only admission of a separately captured, narrowly authorized provider observation."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
import os
import re
import unicodedata
from copy import deepcopy

from answer_focus import request_phrase, route_request_fields
from knowledge_claims import public_source_url
from knowledge_recognition import normalize, recognize
from selfqa_catalog import fingerprint

_limits = {"WEATHER": 6, "ROUTE": 6, "SAFETY": 6, "RISK": 6, "CURRENT": 24,
           "SERVICE": 24, "EVENT": 24, "FESTIVAL": 24, "CURRENT_EVENTS": 24,
           "CURRENT_STATUS": 24, "ACCOMMODATION": 24, "TRANSPORT": 6, "PLAN_B": 6}
_provider_snapshot = ContextVar("operational_review_snapshot", default={})
_serving_at = ContextVar("operational_review_serving_at", default=None)


# Validate the written ISO offset first. fromisoformat can carry invalid
# offset minutes into the next hour, moving a capture across a review cutoff.
_ISO_OFFSET = re.compile(r"(?:Z|[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?)\Z")


def _instant(value):
    if not isinstance(value, str) or not _ISO_OFFSET.search(value):
        return None
    try:
        instant = datetime.fromisoformat(value)
        return instant if instant.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def _text(value):
    return isinstance(value, str) and bool(value.strip())


@contextmanager
def provider_review_scope(records, *, approved_sources, serving_at=None):
    """Use a detached adapter receipt. An answer or caller-supplied answer metadata is never a receipt.

    The runner supplies sources independently of the response and a captured successful
    request binding with the request digest, ordered subjects and revision. No transport
    callbacks, retries or authorization changes run here.
    """
    if serving_at is not None and (serving_at.utcoffset() is None or not _isolated_serving_allowed()):
        raise ValueError("Provider replay requires stopped isolated QA")
    allowed = frozenset(approved_sources)
    entries = {}
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("Invalid captured provider receipt")
        key = row.get("receipt_id")
        if (not _text(key) or key in entries or row.get("source_url") not in allowed
                or not public_source_url(row.get("source_url"))):
            raise ValueError("Unapproved or duplicate provider receipt")
        entries[key] = deepcopy(row)
    token = _provider_snapshot.set(entries)
    clock = _serving_at.set(serving_at)
    try:
        yield
    finally:
        _serving_at.reset(clock)
        _provider_snapshot.reset(token)


def receipt_window(receipt, instant):
    start, end, fetched = (_instant(receipt.get(key)) for key in ("valid_from", "valid_to", "observed_at"))
    limit = _limits.get(receipt.get("domain"))
    return bool(start and end and fetched and limit and instant.utcoffset() is not None
                and start <= instant < end and fetched <= instant
                and instant - fetched <= timedelta(hours=limit) and end - start <= timedelta(hours=limit))


def _isolated_serving_allowed():
    return (os.getenv("VERCEL_ENV") == "qa" and os.getenv("HDVIA_AUTOMATION_STOP") == "1"
            and os.getenv("HDVIA_PRODUCTION_LEDGER_READ") == "0"
            and not any(os.getenv(k) for k in ("VERCEL", "DATABASE_URL", "POSTGRES_URL",
                                               "HDVIA_PRODUCTION_KNOWLEDGE_READ_URL")))


def _scope(query):
    recognized = recognize(query)
    entities = recognized.get("entities") or []
    if recognized.get("ambiguities") or recognized.get("unresolved_specific"):
        return []
    return entities


def _required_fields(query, domain):
    if domain == "ROUTE":
        return route_request_fields(query)
    text = normalize(query, fold=True)
    if domain == "WEATHER":
        checks = {"temperature": r"nhiet do|bao nhieu do", "humidity": r"do am",
                  "rain": r"luong mua|xac suat mua", "wind": r"toc do gio|suc gio"}
    else:
        return set()
    return {key for key, pattern in checks.items() if re.search(rf"\b(?:{pattern})\b", text)}


def _destination_point(entity):
    """Only use a local journey point if its canonical label resolves to this exact destination."""
    if (entity.get("entity_type") != "DESTINATION" or entity.get("kind") != "tourism-hub"
            or entity.get("is_geographic") is not True or not _text(entity.get("name"))):
        return None
    from journey_engine.engine import CACHED_PLACES_BY_NAME

    point = CACHED_PLACES_BY_NAME.get(entity["name"].casefold())
    if not point or point[0] != entity["name"]:
        return None
    matches = _scope(point[0])
    if len(matches) != 1 or matches[0]["entity_id"] != entity.get("entity_id"):
        return None
    return point[1:]


def _coordinates(entities):
    from journey_operations import _coord

    coords = []
    for entity in entities:
        lat, lon = entity.get("lat"), entity.get("lon")
        if lat is None and lon is None:
            catalog = entity.get("catalog") or {}
            lat, lon = catalog.get("lat"), catalog.get("lon")
        if lat is None and lon is None:
            lat, lon = _destination_point(entity) or (None, None)
        # Never assemble a pair from partial observations or route to an area centroid.
        if _coord(dict(entity, lat=lat, lon=lon)) is None:
            return None
        coords.append([lat, lon])
    return coords


# A whole distance value, optionally labelled. Never match a fragment of
# visibility, wind speed or a warning's geographic coverage.
_DISTANCE_ONLY = re.compile(
    r"(?:(?:khoảng cách|khoang cach|quãng đường|quang duong|cự ly|cu ly)"
    r"(?: (?:là|la|dài|dai))?(?: ?[:=] ?| ))?"
    r"(?:(?:khoảng|khoang|ước tính|uoc tinh) )?"
    r"\d+(?:[.,]\d+)? ?(?:km|ki[ -]?l[oô][ -]?m[eé]t|kilomet(?:er|re)s?) ?\.?"
)


def _compatible_observation(domain, row):
    """Exclude clear field and unit mismatches, including untyped observations.

    A matching field alone is never evidence of freshness or factual accuracy.
    The source reviewer must still inspect the underlying response.
    """
    field, fact = row.get("field"), row.get("fact")
    if not _text(field) or not _text(fact):
        return False
    if domain != "ROUTE":
        if field.casefold().strip() in {"distance", "duration", "arrival", "departure", "alternative"}:
            return False
        if _DISTANCE_ONLY.fullmatch(" ".join(unicodedata.normalize("NFC", fact).casefold().split())):
            return False
    return True


def _eligible(query, domain, entities, instant, *, coordinates=False):
    ids = [e["entity_id"] for e in entities]
    expected = _coordinates(entities)
    return {key: row for key, row in _provider_snapshot.get().items()
            if row.get("status") == "AUTHORIZED" and row.get("transport_status") == 200
            and _text(row.get("provider_revision")) and _compatible_observation(domain, row)
            and row.get("domain") == domain and row.get("subject_ids") == ids
            and row.get("request_sha256") == fingerprint(query)
            and ("coordinates" not in row or expected is not None and row["coordinates"] == expected)
            and (not coordinates or expected is not None and row.get("coordinates") == expected)
            and receipt_window(row, instant)}


def _field_selection(receipts, requested):
    fields = {}
    for row in receipts:
        field = row["field"]
        if requested and field not in requested:
            continue
        prior = fields.setdefault(field, row)
        comparable = ("fact", "unit", "measurement", "applicable_at")
        if any(prior.get(key) != row.get(key) for key in comparable):
            return None
    return fields


def _legacy_route_fields(fact, entities):
    """Parse a bounded whole-route statement, not substrings of arbitrary prose.

    The independent receipt already binds the ordered endpoints and request.
    A named route in its wording must name those same endpoints. Unknown
    clauses, duplicate quantities and unsupported wording require typed
    independent receipts rather than guessing which part of the route is meant.
    """
    if not _text(fact):
        return set()
    fact = unicodedata.normalize("NFC", fact).casefold()
    # Preserve decimal separators; split only complete measurement clauses.
    clauses = re.split(r"(?<!\d)[.,]|[.,](?!\d)|[;\n!]|\s+và\s+", fact)
    clauses = [" ".join(clause.split()) for clause in clauses if clause.strip()]
    if not clauses:
        return set()
    number = r"\d+(?:[.,]\d+)?"
    qualifier = r"(?:(?:là|khoảng|xấp xỉ|ước tính|gần|hơn|tầm|dự kiến)\s+)*"
    whole = r"(?:\s+(?:toàn tuyến|cả tuyến|tuyến))?"
    route = r"tuyến(?: mẫu| thử| đường| này)?"
    named_detour = ""
    if len(entities) == 2 and all(_text(entity.get("name")) for entity in entities):
        names = [re.escape(" ".join(unicodedata.normalize("NFC", e["name"]).casefold().split()))
                 for e in entities]
        route += rf"(?:\s+(?:từ\s+)?{names[0]}\s+đến\s+{names[1]})?"
        # A named detour must explicitly preserve both endpoints in request order.
        # Only its intermediate stop enters the existing via validation.
        named_detour = rf"tuyến thay thế từ {names[0]} đến {names[1]} qua |"
    distance = (rf"(?:(?:quãng đường|khoảng cách|cự ly|độ dài|chiều dài){whole}"
                rf"|{route}\s+dài)\s*(?::\s*)?{qualifier}{number}\s*km")
    elapsed = rf"(?:{number}\s*(?:giờ|h|tiếng)(?:\s*\d+\s*phút)?|{number}\s*phút)"
    duration = (rf"(?:(?:thời gian di chuyển|thời gian đi|thời gian hành trình"
                rf"|thời lượng di chuyển|thời lượng hành trình){whole}(?:\s+mất)?"
                rf"|(?:{route}\s+)?mất)\s*(?::\s*)?{qualifier}{elapsed}")
    clock = (r"(?:[01]?\d|2[0-3])(?::[0-5]\d|\s*(?:giờ|h)(?:\s*[0-5]?\d(?:\s*phút)?)?)"
             r"(?:\s+(?:sáng|chiều|tối|trưa|đêm))?")
    time_intro = r"(?:\s+(?:vào )?lúc\s+|\s*:\s*|\s+)"
    vehicle = r"(?:chuyến )?(?:xe|tàu|đoàn)"
    departure = (rf"(?:giờ )?(?:(?:{vehicle} )?(?:khởi hành|xuất phát|khởi chạy|lăn bánh|rời bến|"
                 rf"xuất bến|bắt đầu (?:đi|chạy))|{vehicle} chạy){time_intro}{clock}")
    arrival = rf"(?:giờ )?(?:{vehicle} )?(?:đến|tới)(?: nơi| bến| đích| trạm)?{time_intro}{clock}"
    alternative = (rf"(?:{named_detour}"
                   r"(?:có )?(?:tuyến(?: đường| thử)?|lộ trình|đường đi|đường) (?:thay thế|khác|dự phòng|tránh|vòng)"
                   r"(?:\s*:\s*|\s+(?:đi |chạy )?qua\s+|\s+(?:là|theo)\s+))"
                   r"(?!.*\b(?:chưa|không|chẳng|hoặc|hay|có thể|xác nhận lại|dự kiến|từ|đến|tới|"
                   r"cập nhật|chờ|xác minh|đang|tạm dừng|bị chặn|đóng|hết hiệu lực|km|phút|giờ|tiếng)\b)"
                   r"(?P<via>[^\W\d_][\w /–-]{1,110})")
    covered = set()
    for clause in clauses:
        if re.fullmatch(distance, clause):
            field = "distance"
        elif re.fullmatch(duration, clause):
            field = "duration"
        elif re.fullmatch(departure, clause):
            field = "departure"
        elif re.fullmatch(arrival, clause):
            field = "arrival"
        elif match := re.fullmatch(alternative, clause):
            # Restriction phrases describe an unavailable way, not its name.
            # Keep toponyms like "Núi Cấm" admissible.
            if re.search(r"\b(?:(?:tạm |bị |đã )?cấm (?:lưu thông|xe|đường|đi|qua|vào|rẽ|di chuyển)"
                         r"|(?:ngừng|ngưng|dừng) (?:khai thác|hoạt động|lưu thông|phục vụ|vận hành)"
                         r"|phong tỏa|phong toả|phân luồng|hạn chế (?:xe|lưu thông|đi lại)"
                         r"|đứt đường|sạt lở|ngập sâu)\b", match["via"]):
                return set()
            # Repeating either endpoint is not an intermediate route. This
            # also rejects a bare, reversed pair masquerading as a detour.
            if any(re.search(rf"\b{re.escape(normalize(e['name'], fold=True))}\b",
                             normalize(match['via'], fold=True)) for e in entities if e.get("name")):
                return set()
            field = "alternative"
        elif clause == "không thu phí":
            # An explicitly unrelated toll statement does not negate distance/time.
            continue
        else:
            return set()
        if field in covered:
            return set()
        covered.add(field)
    return covered


def _typed_route_contradiction(row, entities):
    """Reject visible contradictions even if an adapter labelled the split field."""
    field = row["field"]
    if field in {"departure", "arrival", "alternative"}:
        return _legacy_route_fields(row["fact"], entities) != {field}
    if field not in {"distance", "duration"}:
        return False
    fact = " ".join(unicodedata.normalize("NFC", row["fact"]).casefold().split())
    unit = str(row.get("unit") or "").strip().casefold()
    distance_units = {"km", "m", "mét", "kilometre", "kilometer", "meters", "metres"}
    duration_units = {"s", "giây", "seconds", "phút", "min", "minutes", "h", "giờ", "tiếng", "hours"}
    if unit and unit not in (distance_units if field == "distance" else duration_units):
        return True
    if _legacy_route_fields(fact, entities) == {field}:
        return False
    # A typed adapter may emit just a value and unit, without a label.
    # Do not accept free-form clocks, speeds, subsegments or reversed routes.
    bare = (r"\d+(?:[.,]\d+)?\s*(?:km|m|mét|kilômét)" if field == "distance" else
            r"\d+(?:[.,]\d+)?\s*(?:(?:giờ|h|tiếng)(?:\s*\d+\s*phút)?|phút|min|giây|s)")
    return not re.fullmatch(bare + r"\.?", fact)


def _route_scope_mismatch(query, required, rows, entities):
    """Never let an empty requirement set silently validate a different route fact.

    Keep operational questions about alternatives, restrictions and timetables
    eligible for non-measurement evidence. Unknown quantity requests need review.
    """
    text = normalize(query, fold=True)
    if re.search(r"\b(?:bao nhieu|may|bn) (?:dam|hai ly|miles?|m|giay|min|hours?|hrs?)\b", text):
        return True
    if required:
        return any(_typed_route_contradiction(row, entities) for row in rows)
    for row in rows:
        if row["field"] in {"distance", "duration", "departure", "arrival", "alternative"}:
            return True
        if row["field"] == "scope" and (
                _legacy_route_fields(row["fact"], entities)
                or re.search(r"\b(?:dài|quãng đường|khoảng cách|mất)\s+\d", row["fact"], re.I)):
            return True
    return False


def _covered_fields(fields, required, entities=()):
    covered = set(fields)
    if required and required <= {"distance", "duration", "departure", "arrival", "alternative"}:
        covered.update(_legacy_route_fields(fields.get("scope", {}).get("fact"), entities))
    return covered


def assess_operation(query, domain, result, instant):
    rows = result.get("operational_evidence")
    if not isinstance(rows, list) or not rows or len(rows) > 12:
        return "evidence_missing"
    if (result.get("data_status") != "LIVE" or result.get("conflicts") or result.get("conflict_count")
            or result.get("knowledge_evidence")):
        return "operational_unconfirmed"
    entities = _scope(query)
    if not entities:
        return "operational_subject_unresolved"
    observed = result.get("subjects") or result.get("places") or []
    if ([(entity["entity_id"], entity["name"]) for entity in entities]
            != [(row.get("entity_id"), row.get("name")) for row in observed if isinstance(row, dict)]):
        return "operational_subject_mismatch"
    if domain == "ROUTE" and len(entities) != 2:
        return "operational_route_mismatch"
    required = _required_fields(query, domain)
    candidates = _eligible(query, domain, entities, instant, coordinates=domain == "ROUTE")
    if _field_selection(candidates.values(), required) is None:
        return "operational_conflict"
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not _text(row.get("receipt_id")):
            return "operational_provider_evidence_invalid"
        key = row["receipt_id"]
        if candidates.get(key) != row or key in seen:
            return "operational_snapshot_mismatch"
        seen.add(key)
    if domain == "ROUTE" and _route_scope_mismatch(query, required, rows, entities):
        return "operational_coverage_incomplete"
    if domain == "ROUTE" and required and any(row["field"] == "scope" for row in rows):
        # Apply the same standalone, conflict-free scope admission as replay.
        if (len(rows) != 1 or any(row["field"] != "scope" for row in candidates.values())
                or _field_selection(candidates.values(), {"scope"}) is None):
            return "operational_conflict"
    delivered = _field_selection(rows, required)
    coverage_fields = {**(delivered or {}), **{r["field"]:r for r in rows if r["field"] == "scope"}}
    if not required <= _covered_fields(coverage_fields, required, entities):
        return "operational_coverage_incomplete"
    if len({r["field"] for r in rows}) != len(rows):
        return "operational_conflict"
    urls = {row["source_url"] for row in rows}
    if not isinstance(result.get("sources"), list) or sorted(urls) != sorted(result["sources"]):
        return "operational_source_mismatch"
    if not isinstance(result.get("answer"), str) or result["answer"].strip() != "\n".join(r["fact"].strip() for r in rows):
        return "answer_not_bound_to_evidence"
    return None


def scoped_provider_answer(query, intent):
    """Read a pre-admitted QA receipt through the normal answer entry point."""
    instant = _serving_at.get()
    if instant is None or not _isolated_serving_allowed():
        return None
    domains = {"CURRENT_STATUS": "CURRENT", "CURRENT_EVENTS": "EVENT", "RISK": "SAFETY"}
    domain = domains.get(intent, intent)
    if intent == "TOURISM_MANAGEMENT":
        # General licensing and tourism policy are not live visitor advisories.
        if not request_phrase(query, "hạn chế tham quan", "hạn chế đi lại", "thay đổi vận hành"):
            return None
        domain = "SAFETY"
    if domain not in _limits:
        return None
    entities = _scope(query)
    if not entities or domain == "ROUTE" and len(entities) != 2:
        return None
    required = _required_fields(query, domain)
    candidates = _eligible(query, domain, entities, instant, coordinates=domain in {"ROUTE", "WEATHER"})
    if intent == "CURRENT_EVENTS":
        # Require one unambiguous receipt domain. Never combine or relabel the two.
        festival = _eligible(query, "FESTIVAL", entities, instant)
        if festival:
            candidates = {} if candidates else festival
    fields = _field_selection(candidates.values(), required)
    # The existing assessor accepts a legacy combined route receipt when
    # its approved wording establishes every requested fact. Permit
    # that same standalone receipt in stopped QA replay, after the usual
    # exact coordinate checks. Never mix it with partial split fields or
    # select a winner from conflicting scope receipts.
    combined_complete = False
    if (domain == "ROUTE" and required and fields == {} and candidates
            and all(row["field"] == "scope" for row in candidates.values())):
        combined = _field_selection(candidates.values(), {"scope"})
        if combined and required <= _covered_fields(combined, required, entities):
            fields = combined
            combined_complete = True
    if (not fields or not (required <= fields.keys() or combined_complete) or len(fields) > 12
            or domain == "ROUTE" and _route_scope_mismatch(query, required, fields.values(), entities)):
        return {"ok": True, "data_status": "UNKNOWN", "intent": intent, "sources": [],
                "answer": "Chưa có đủ dữ kiện vận hành độc lập và còn hiệu lực cho yêu cầu này."}
    # A caller must never be able to mutate the independent receipt used for comparison.
    rows = deepcopy(list(fields.values()))
    return {"ok": True, "data_status": "LIVE", "intent": intent, "subjects": entities,
            "sources": sorted({row["source_url"] for row in rows}), "operational_evidence": rows,
            "answer": "\n".join(row["fact"].strip() for row in rows), "knowledge_evidence": []}
