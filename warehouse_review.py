"""Review detached public candidates and replay approved claims, never promote.

The caller owns the intake lock, the production snapshot and the transaction.
A review job is only an opaque pointer. It cannot be picked up by a provider
worker, supply an answer, authorize a read, or change a candidate's status.
"""
from collections import Counter
from datetime import date
import hashlib
import json
import re
import unicodedata

from knowledge_claims import claim_source_urls, explicit_topic_id, public_source_url
from learning_recheck import traceable
from online_adaptive_review import eligible_rows
from qa.adaptive_training import Manifest


PENDING = "WAREHOUSE_REVIEW_PENDING"
PREFIX = "[HDVIA_WAREHOUSE_V1|"
LINK = "WAREHOUSE_CANDIDATE_V1|"
# Keep the full review cursor independent of the rapidly changing release SHA.
PAGE = 1024
MAX_PENDING = 256
MAX_BATCH = 32
# Holdings from the 2026-12-27 import. This technical sample does not own
# the curator's geo_seq, fetch sources, or consume any approval slots.
GEO_BASE = 35294
GEO_SIZE = 340000
METRICS = ("warehouse_scanned", "warehouse_held", "warehouse_duplicates",
           "warehouse_ready_for_review", "warehouse_queued", "warehouse_rechecked",
           "warehouse_traceable", "warehouse_unlinked", "warehouse_geo_held")

# Restrict egress to small, detached catalogue records. No job-linked prompts,
# private questions or unsupported origins enter the intake loop. The nested
# CASE prevents conversion of oversized, duplicate-key and malformed JSON.
PUBLIC = """CASE WHEN length(payload_json) <= 8192
    AND payload_json IS JSON OBJECT WITH UNIQUE KEYS AND pg_input_is_valid(payload_json, 'jsonb')
    THEN payload_json::jsonb->>'origin' END IN ('national_practice','van_manual_review')"""


def _norm(value):
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _hash(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _scope(row, payload):
    return [payload.get("entity_id"), payload.get("topic_id"), payload.get("related_entity_id"),
            _norm(row["place"]), row["domain"], _norm(row["question"])]


def fingerprint(row, payload):
    """Match the original question and proposition without erasing accents or numbers."""
    return _hash([_scope(row, payload), _norm(payload.get("content"))])


def _reason(row, p, now):
    # Source packet screening does not imply the document supports the claim.
    if (p.get("intake_batch") in ("van-20261227-l05", "van-20261227-l06")
            or str(p.get("candidate_id", "")).startswith(("candidate:van:20261227:l05-", "candidate:van:20261227:l06-"))
            or p.get("origin") not in ("national_practice", "van_manual_review")
            or p.get("status") != "CANDIDATE" or p.get("verified") is not False
            or any(p.get(k, False) is not False for k in ("execution_authorized", "import_authorized",
                "publication_authorized", "curator_approved_for_publication", "source_read_authorized"))
            or p.get("synthetic") or p.get("manual_hold") or p.get("fixture_only")
            or p.get("valid_to") or p.get("conflicts") or p.get("claim_id")):
        return "policy"
    if p.get("origin") == "van_manual_review" and (
            p.get("review_only") is not True or p.get("manual_review_required") is not True
            or p.get("publication_status") != "REVIEW_REQUIRED"):
        return "policy"
    if (not isinstance(p.get("entity_id"), str)
            or not re.fullmatch(r"(?:dst|adm|poi|rec):[a-z0-9_-]{1,100}", p["entity_id"])
            or not explicit_topic_id(p.get("topic_id")) or p.get("related_entity_id")
            or not _norm(row["place"]) or row["place"] != p.get("destination")
            or not isinstance(row["domain"], str) or not re.fullmatch("[A-Z_]{2,32}", row["domain"])
            or row["domain"] != p.get("domain")):
        return "identity"
    if (not _norm(row["question"]) or not _norm(p.get("content"))
            or not public_source_url(p.get("source_url")) or not _norm(p.get("locator"))):
        return "source"
    try:
        day = date.fromisoformat(p["accessed_on"])
        if day.isoformat() != p["accessed_on"] or day > now.date():
            return "source"
    except (KeyError, TypeError, ValueError):
        return "source"
    return None


def _screen(rows, approved, now):
    existing = set()
    known_scopes = set()
    for claim in approved:
        if not claim.get("question") or not claim.get("value"):
            continue
        source = dict(question=claim["question"], place=claim.get("entity"), domain=claim.get("domain"))
        scope = _hash(_scope(source, claim))
        known_scopes.add(scope)
        existing.add(fingerprint(source, {**claim, "content": claim["value"]}))
    reasons, seen, pending, conflicts = Counter(), set(), {}, set()
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
            reason = _reason(row, payload, now)
        except (TypeError, ValueError, RecursionError, AttributeError):
            reason = "format"
        if reason:
            reasons[reason] += 1
            continue
        key = fingerprint(row, payload)
        scope = _hash(_scope(row, payload))
        if key in existing or key in seen:
            reasons["duplicate"] += 1
            continue
        seen.add(key)
        if scope in known_scopes or scope in conflicts:
            reasons["conflict"] += 1
        elif scope in pending:
            del pending[scope]
            conflicts.add(scope)
            reasons["conflict"] += 2
        else:
            pending[scope] = (row["id"], PREFIX + key + "]", row["domain"])
    return reasons, list(pending.values())


def _stage(conn, items, stamp, maximum):
    if not items:
        return 0
    waiting = conn.execute("SELECT id FROM knowledge_update_jobs WHERE status=? LIMIT ?",
                           (PENDING, MAX_PENDING)).fetchall()
    capacity = min(maximum, MAX_PENDING - len(waiting))
    if capacity <= 0:
        return 0
    # A completed or rejected pointer also suppresses blind resubmission.
    marks = ",".join("?" for _ in items)
    known = {r["question"] for r in conn.execute(
        f"SELECT DISTINCT question FROM knowledge_update_jobs WHERE question IN ({marks})",
        tuple(x[1] for x in items)).fetchall()}
    queued = 0
    for ident, key, domain in items:
        if key in known:
            continue
        saved = conn.execute("INSERT INTO knowledge_update_jobs(question,place,domain,status,last_error,created_at,updated_at) "
                             "VALUES(?,?,?,?,?,?,?)", (key, "", domain, PENDING, LINK + str(ident), stamp, stamp))
        if not saved.lastrowid:
            raise ValueError("Missing candidate review pointer")
        queued += 1
        if queued == capacity:
            break
    return queued


def _recheck(conn, approved, start, limit, answer, now, review, counts):
    # Only approved, stable development questions can reach the conversation
    # engine. Require a detached approved origin, current scope and real evidence.
    pool = [(row, ids[0]) for row in eligible_rows(approved)
            if Manifest.split(row["entity_id"]) == "development"
            and isinstance((ids := row.get("origin_candidate_ids")), (tuple, list))
            and len(ids) == 1 and type(ids[0]) is int and 0 < ids[0] < 2**63]
    if not pool or answer is None:
        return 0
    # Lead with newly curated complete answers when starting a rotation.
    # Continue the cursor on subsequent slots so older claims still get tested.
    pool.sort(key=lambda pair: -pair[1] if pair[0].get("answer_review") else 0)
    start %= len(pool)
    batch = [pool[(start + i) % len(pool)] for i in range(min(len(pool), limit))]
    marks = ",".join("?" for _ in batch)
    origins = {r["id"]: json.loads(r["payload_json"]) for r in conn.execute(
        f"SELECT id,payload_json FROM knowledge_candidates WHERE id IN ({marks}) AND job_id IS NULL "
        f"AND status='APPROVED' AND {PUBLIC}", tuple(x[1] for x in batch)).fetchall()}
    for row, ident in batch:
        p = origins.get(ident, {})
        if (p.get("claim_id") != row["knowledge_id"] or p.get("verified") is not True
                or p.get("publication_authorized") is not True
                or p.get("entity_id") != row["entity_id"] or p.get("topic_id") != row["topic_id"]
                or p.get("content") != row.get("value")
                or p.get("source_url") not in claim_source_urls(row, now=now)):
            counts["warehouse_unlinked"] += 1
            continue
        try:
            matched = traceable(answer(row["question"]), row)
        except Exception:
            # A failed answer is neither a completed replay nor permission
            # to discard other held candidates. Never log exception data.
            review.append({"id": ident, "revision": row["revision"], "error": "ANSWER_UNAVAILABLE"})
            continue
        counts["warehouse_rechecked"] += 1
        counts["warehouse_traceable"] += int(matched)
        review.append({"id": ident, "revision": row["revision"], "traceable": matched})
    return (start + len(batch)) % len(pool)


def _geo_hold_sample(conn, previous, end, limit):
    """Metadata-only sanity check. No coordinates, labels or source text leave SQL."""
    offset = previous.get("geo_offset", 0)
    if type(offset) is not int or not 0 <= offset <= GEO_SIZE:
        raise ValueError("Invalid geographic sample")
    if end < GEO_BASE + 2 * GEO_SIZE or offset == GEO_SIZE:
        return offset, {}
    stop = min(GEO_SIZE, offset + (8 if limit == 3 else 2))
    sampled = {}
    for lane, base in (("l05", GEO_BASE), ("l06", GEO_BASE + GEO_SIZE)):
        # Mismatches are held too and cannot be routed into normal review.
        matched = conn.execute("""
            WITH held AS MATERIALIZED (
                SELECT CASE WHEN length(payload_json)<=8192 AND payload_json IS JSON OBJECT WITH UNIQUE KEYS
                    AND pg_input_is_valid(payload_json, 'jsonb') THEN payload_json::jsonb END AS p
                FROM knowledge_candidates WHERE id>? AND id<=? AND status='CANDIDATE' AND job_id IS NULL
            ) SELECT count(*) AS n FROM held WHERE p->>'intake_batch'=?
                AND starts_with(p->>'candidate_id',?) AND p @> '{"origin":"van_manual_review",
                "status":"CANDIDATE","review_only":true,"manual_review_required":true,"verified":false,
                "execution_authorized":false,"publication_authorized":false,"import_authorized":false,
                "rights_status":"PENDING_REVIEW","publication_status":"REVIEW_REQUIRED"}'::jsonb
            """, (base + offset, base + stop, "van-20261227-" + lane,
                   "candidate:van:20261227:" + lane + "-")).fetchone()["n"]
        sampled[lane] = {"start": base + offset + 1, "end": base + stop, "held": matched}
    return stop, sampled


def screen_warehouse(conn, *, action, approved, now, stamp, limit, answer, report):
    prev = conn.execute("SELECT detail FROM audit_logs WHERE actor_id IS NULL AND action=? "
                        "ORDER BY id DESC LIMIT 1", (action,)).fetchone()
    state = json.loads(prev["detail"]).get("warehouse", {}) if prev else {}
    cursor, end, replay = (state.get(k, 0) for k in ("cursor", "end", "replay"))
    if any(type(n) is not int or not 0 <= n < 2**63 for n in (cursor, end, replay)) or cursor > end:
        raise ValueError("Invalid warehouse cursor")
    if cursor == end:
        cursor = 0
        end = conn.execute("SELECT COALESCE(MAX(id),0) AS last FROM knowledge_candidates").fetchone()["last"]
    # Frozen high-water mark. Saturated feeds cannot starve the former tail.
    geo_offset, geo = _geo_hold_sample(conn, state, end, limit)
    report["warehouse_geo_held"] = sum(group["held"] for group in geo.values())
    size = (PAGE if limit == 3 else 128) - sum(group["end"]-group["start"]+1 for group in geo.values())
    if end >= GEO_BASE + 2 * GEO_SIZE and GEO_BASE <= cursor < GEO_BASE + 2 * GEO_SIZE:
        cursor = GEO_BASE + 2 * GEO_SIZE
    stop = min(end, cursor + size)
    if end >= GEO_BASE + 2 * GEO_SIZE and cursor < GEO_BASE:
        stop = min(stop, GEO_BASE)
    rows = conn.execute(
        "SELECT id,question,place,domain,payload_json FROM knowledge_candidates "
        "WHERE id>? AND id<=? AND job_id IS NULL AND status='CANDIDATE' "
        f"AND length(question)<=1024 AND length(place)<=256 AND length(domain)<=32 AND {PUBLIC} ORDER BY id",
        (cursor, stop)).fetchall()
    reasons, items = _screen(rows, approved, now)
    report.update(warehouse_scanned=len(rows), warehouse_held=sum(reasons.values())-reasons["duplicate"],
                  warehouse_duplicates=reasons["duplicate"], warehouse_ready_for_review=len(items),
                  warehouse_queued=_stage(conn, items, stamp, MAX_BATCH if limit == 3 else 4))
    review = []
    replay = _recheck(conn, approved, replay, limit, answer, now, review, report)
    return {"cursor": stop, "end": end, "replay": replay, "start": cursor, "rechecked": review,
            "geo_offset": geo_offset, "geo_sample": geo,
            "reasons": dict(reasons)}
