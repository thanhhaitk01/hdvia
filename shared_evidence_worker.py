"""Bounded review of the shared production reader's current claims.

Runs inside the authenticated self-update endpoint. The separate application
connection writes only held canonical public gap jobs and an aggregate audit
receipt, atomically. No external requests, raw prompts, or publication rights.
"""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
from itertools import zip_longest
import json
import os
import re

from guide_cycle import TOPICS, places, review_gaps
from knowledge_claims import has_public_evidence, claim_citations
from knowledge_layer import request_knowledge_diagnostic, is_review_input
from knowledge_lifecycle_policy import classify
from media_warehouse import verified_images_for_entity
from on_demand_guide_research import LOCK, MAX_PENDING, STATUS, _canonical
from release_identity import deployment_commit
from research_brain import ResearchBrain
from research_task_admission import research_stopped
from source_freshness import live_access_status, temporal_status
from source_reference_catalog import reference_candidates
from warehouse_review import METRICS as WAREHOUSE_METRICS, screen_warehouse

ACTION = "SHARED_EVIDENCE_REVIEW_V1"
PIDS = ("01", "02", "03", "04", "05", "06", "22")
MAX_PLACES = 3
CLAIMS_PER_PLACE = 4
# Match all six facets requested by the public destination overview. The
# five-topic legacy diagnostic in guide_cycle keeps its original denominator.
OVERVIEW_TOPICS = TOPICS + ("topic:36",)
METRICS = ("count", "gaps", "queued", "claims_checked", "source_leads",
           "duplicates", "images_matched", "stale", "development_checked") + WAREHOUSE_METRICS
RECORDED = "SHARED_REVIEW_RECORDED"
REPLAY = "SHARED_REVIEW_ALREADY_RECORDED"


def _result(status, sha, slot):
    return {"ok": status in (RECORDED, REPLAY), "status": status, "sha": sha,
            "slot": slot, "review_only": True, "publication_authorized": False,
            "external_calls": 0, "processes": dict.fromkeys(PIDS, 0), **dict.fromkeys(METRICS, 0)}


def _valid_sha(sha):
    return isinstance(sha, str) and re.fullmatch("[0-9a-f]{40}", sha)


def _read(conn, sha):
    row = conn.execute("SELECT detail FROM audit_logs WHERE action=? AND target_type=? "
                       "AND actor_id IS NULL ORDER BY id DESC LIMIT 1", (ACTION, sha)).fetchone()
    if not row:
        return None
    rec = json.loads(row["detail"])
    report = rec["report"]
    expected = _result(RECORDED, sha, report["slot"])
    if (set(report) != set(expected) or set(report["processes"]) != set(PIDS)
            or any(report[k] != v or type(report[k]) != type(v)
                   for k, v in expected.items() if k not in METRICS + ("processes",))
            or any(type(n) is not int or n < 0 for n in (
                *(report[k] for k in METRICS), *report["processes"].values(),
                report["slot"], rec["place_cursor"], rec["claim_cursor"]))
            or not 1 <= report["count"] <= MAX_PLACES
            or not re.fullmatch("[0-9a-f]{64}", rec["snapshot"])):
        raise ValueError("Invalid shared review checkpoint")
    return rec


def latest_shared_review(db, sha):
    """Admin diagnostics only. Return no receipt for another release or time slot in the future."""
    if not _valid_sha(sha):
        return None
    conn = None
    try:
        conn = db()
        if conn.backend != "postgres":
            return None
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '1500ms'")
        rec = _read(conn, sha)
        if rec and rec["report"]["slot"] <= int(datetime.now(timezone.utc).timestamp()) // 3600:
            return rec["report"]
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()


def _claims_review(claims, now, review):
    """Detect exact repeats within this window, never infer identity across places."""
    seen = set()
    stale = duplicates = 0
    for row in claims:
        if not has_public_evidence(row, now=now):
            raise ValueError("Snapshot no longer eligible")
        value = row.get("value")
        duplicate = False
        if value:
            identity = (row["entity_id"], row["topic_id"], row.get("related_entity_id"),
                        json.dumps(value, sort_keys=True, allow_nan=False))
            duplicate = identity in seen
            duplicates += int(duplicate)
            seen.add(identity)
        hours = classify(row.get("domain"))["review_interval_hours"]
        sources = claim_citations(row, now=now)
        age_due = hours and not any(live_access_status(
            item, ttl_minutes=max(1, int(hours * 60)), now=now) == "RECENT_ACCESS" for item in sources)
        invalid = any(temporal_status(item, now=now) != "CURRENT_OR_UNDATED" or item.get("valid_to")
                      for item in row["provenance"])
        due = bool(age_due or invalid)
        stale += int(due)
        if due or duplicate:
            # A reviewer with access to the same snapshot can resolve the revision.
            # Keep source bodies, actual identifiers and URLs out of admin logs.
            key = json.dumps([row["knowledge_id"], row["revision"]], separators=(",", ":"))
            review["checks"].append({"revision_hash": hashlib.sha256(key.encode()).hexdigest(),
                                     "review_due": due, "possible_duplicate": duplicate})
    return duplicates, stale


def _assess(rows, targets, claims, now, report):
    gaps = list(review_gaps(rows, targets, topics=OVERVIEW_TOPICS))
    per_place, leads = [], {}
    review = {"checks": [], "missing_images": [], "references": leads,
              "gaps": [[g["entity_id"], g["topic_id"], g["reason"]] for g in gaps]}
    for name, eid in targets:
        # Exact approved inventory lookup, not fresh photography or a pixel check.
        inventory = verified_images_for_entity(eid, name, limit=1)
        if inventory is None:
            raise ValueError("Media inventory unavailable")
        if not inventory["images"]:
            review["missing_images"].append(eid)
        report["images_matched"] += len(inventory["images"])
        matrix = [dict(g, state="MISSING" if g["reason"] == "MISSING" else "SOURCE_UNCONFIRMED")
                  for g in gaps if g["entity_id"] == eid]
        questions = ResearchBrain().answer_gap_questions(
            {"action": "GUIDE_SCRIPT", "matrix": matrix}, {}, [{"entity_id": eid, "name": name}],
            guide_full_scope=True)
        eligible = _canonical(questions)
        for item in eligible:
            domain = item["domain"]
            if domain not in leads:
                # Save pointers to public reference metadata, never source content.
                candidates = reference_candidates(domains=[domain])
                leads[domain] = [c["reference_id"] for c in candidates
                                 if c["publication_authorized"] is False and c["read_authorized"] is False][:3]
        per_place.append(eligible)
    # Give each province a turn before assigning a second job for one place.
    jobs = [item for group in zip_longest(*per_place) for item in group if item is not None]
    report["duplicates"], report["stale"] = _claims_review(claims, now, review)
    scopes = len(targets) * len(OVERVIEW_TOPICS)
    report.update(count=len(targets), gaps=len(gaps), claims_checked=len(claims),
                  source_leads=len({ref for group in leads.values() for ref in group}),
                  processes={"01": scopes, "02": len(leads), "03": len(claims),
                             "04": len(claims), "05": len(targets), "06": len(claims),
                             "22": scopes})
    return jobs, review


def _queue(conn, jobs, stamp, limit):
    """Caller holds the same transactional lock as web intake. No generic jobs."""
    if not jobs or os.environ.get("HDVIA_AUTO_KNOWLEDGE_ENRICH", "1") != "1":
        return 0
    count = len(conn.execute("SELECT id FROM knowledge_update_jobs WHERE status=? LIMIT ?",
                             (STATUS, MAX_PENDING)).fetchall())
    capacity = min(limit, MAX_PENDING - count)
    if capacity <= 0:
        return 0
    marks = ",".join("?" for _ in jobs)
    known = {row["question"] for row in conn.execute(
        f"SELECT question FROM knowledge_update_jobs WHERE question IN ({marks}) GROUP BY question",
        tuple(item["job_question"] for item in jobs)).fetchall()}
    queued = 0
    for item in jobs:
        if item["job_question"] in known:
            continue
        inserted = conn.execute("INSERT INTO knowledge_update_jobs(question,place,domain,status,created_at,updated_at) "
                                "VALUES(?,?,?,?,?,?)", (item["job_question"], item["entity"], item["domain"],
                                                       STATUS, stamp, stamp))
        if not inserted.lastrowid:
            raise ValueError("Missing gap job receipt")
        queued += 1
        if queued >= capacity:
            break
    return queued


def run_shared_review(db, *, sha, expected_sha, approved_rows, enabled, limit=3,
                      answer=None, development_targets=None):
    """Rotate both fixed province targets and approved claim windows. No automatic promotion."""
    now = datetime.now(timezone.utc)
    slot = int(now.timestamp()) // 3600
    def hold(reason):
        return _result(reason, sha if _valid_sha(sha) else "", slot)

    def active():
        return (enabled() and not research_stopped() and os.getenv("HDVIA_AUTOMATION_STOP") == "0"
                and os.getenv("VERCEL_ENV") == "production" and deployment_commit() == sha)

    if not _valid_sha(sha) or sha != expected_sha or not active():
        return hold("HOLD_VERSION_OR_DISABLED")
    if type(limit) is not int or not 1 <= limit <= MAX_PLACES:
        return hold("HOLD_INVALID_LIMIT")
    conn = None
    try:
        diag = request_knowledge_diagnostic()
        if (diag.get("authority") != "PRODUCTION_READER" or diag.get("state") != "LEDGER_VIEW_AVAILABLE"
                or not is_review_input(approved_rows)):
            return hold("HOLD_LEDGER_UNAVAILABLE")
        # Shared reader guarantees deterministic ordering and positive revision IDs.
        snapshot = hashlib.sha256(json.dumps([(r["knowledge_id"], r["revision"]) for r in approved_rows],
                                             separators=(",", ":")).encode()).hexdigest()
        conn = db()
        if conn.backend != "postgres":
            return hold("HOLD_PERSISTENT_POSTGRES")
        conn.execute("SET LOCAL statement_timeout = '1500ms'")
        conn.execute("SET LOCAL lock_timeout = '500ms'")
        lock = conn.execute("SELECT pg_try_advisory_xact_lock(?,?) AS acquired", LOCK).fetchone()
        if not lock or lock["acquired"] is not True:
            return hold("HOLD_TICK_BUSY")
        prev = _read(conn, sha)
        if prev and prev["report"]["slot"] > slot:
            return hold("HOLD_RECONCILE")
        if prev and prev["report"]["slot"] == slot and prev["snapshot"] == snapshot:
            return _result(REPLAY, sha, slot)
        names = list(places())
        if len(names) != 34 or len({eid for _, eid in names}) != len(names):
            return hold("HOLD_GEOGRAPHIC_SCOPE")
        start = prev["place_cursor"] % len(names) if prev else 0
        offset = prev["claim_cursor"] % len(approved_rows) if prev else 0
        targets = [names[(start + i) % len(names)] for i in range(limit)]
        claims = approved_rows[offset:offset + limit * CLAIMS_PER_PLACE]
        report = _result(RECORDED, sha, slot)
        if answer is not None:
            # This cache exists only while this exact production view is pinned.
            answer = lru_cache(maxsize=6)(answer)
        development = None
        if development_targets is not None:
            from development_priorities import prioritize_claims
            claims, development = prioritize_claims(approved_rows, claims, development_targets, sha,
                                                     answer=answer, enabled=active)
            report["development_checked"] = development["checked"]
        jobs, review = _assess(approved_rows, targets, claims, now, report)
        advance = len(claims)
        if development is not None:
            review["development"] = development
            advance -= development["inserted"]
        if not active():
            return hold("HOLD_DISABLED")
        stamp = now.isoformat(timespec="seconds").replace("+00:00", "Z")
        report["queued"] = _queue(conn, jobs, stamp, limit)
        rec = {"report": report, "snapshot": snapshot, "review": review,
               "place_cursor": (start + limit) % len(names),
               "claim_cursor": (offset + advance) % len(approved_rows)}
        if os.environ.get("HDVIA_AUTO_KNOWLEDGE_ENRICH", "1") == "1":
            rec["warehouse"] = screen_warehouse(conn, action=ACTION, approved=approved_rows,
                                                 now=now, stamp=stamp, limit=limit, answer=answer,
                                                 report=report)
        saved = conn.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) "
                             "VALUES(NULL,?,?,?,?,NULL,?)",
                             (ACTION, sha, slot, json.dumps(rec, separators=(",", ":")), stamp))
        if not saved.lastrowid or not active():
            return hold("HOLD_RECONCILE")
        conn.commit()
        return report
    except Exception:
        return hold("HOLD_RECONCILE")
    finally:
        if conn is not None:
            conn.close()  # psycopg discards an uncommitted transaction
