"""Read-only operational evidence for the administration pages."""

import json
import os
import re
from datetime import datetime, timezone

from release_identity import deployment_commit
from vercel_automation_tick import PERIOD_SECONDS
from vercel_process_routing import read_receipts, routing_report, shared_receipt


JOB_STATES = {"PENDING", "RUNNING", "CANDIDATE", "FAILED", "HOLD"}
CANDIDATE_STATES = {"APPROVED", "CANDIDATE", "ACCEPTED", "REJECTED", "REVIEWED", "PUBLISHED", "HOLD"}


def utc_timestamp(value):
    if isinstance(value, str) and len(value) <= 40:
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        return None
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _format_record_dates(record):
    for field in ("created_at", "updated_at"):
        record[field] = utc_timestamp(record[field])


def storage_backend(connection):
    return "postgres" if getattr(connection, "backend", "sqlite") == "postgres" else "sqlite"


def automation_status(db, env):
    receipt = read_receipts(db, include_history=True)
    last_success_slot = receipt.pop("last_success_slot", None)
    last_success_window = (utc_timestamp(datetime.fromtimestamp(last_success_slot * PERIOD_SECONDS, timezone.utc))
                           if last_success_slot is not None else None)
    report = routing_report(env, receipt, shared=shared_receipt(db, env))
    review = report["shared_review"]
    return {
        "shared_review": review,
        "shared_review_fresh": report["shared_review_fresh"],
        "review_window": utc_timestamp(datetime.fromtimestamp(review["slot"] * 3600, timezone.utc))
                         if review else None,
        "gate_open": env.get("HDVIA_AUTOMATION_STOP") == "0",
        "native_owner": report["native_owner"],
        "native_enabled": report["native_enabled"],
        "native_preflight": report["native_preflight"],
        "weather_work": report["weather_work"],
        "receipt_state": report["tick_receipt"]["state"],
        "last_success_window": last_success_window,
        "processes": {row["id"]: row["runtime_state"] for row in report["processes"]},
    }


def _status_counts(rows, allowed):
    counts = {}
    for row in rows:
        status = row["status"] if row["status"] in allowed else "UNKNOWN"
        counts[status] = counts.get(status, 0) + row["n"]
    return counts


def _practice_summary(connection, backend, evidence=None, records=None):
    """One consistent read. Public IDs only, no answers or source payloads in admin output."""
    def field(*keys, text_only=False):
        if backend == "postgres":
            document = "CASE WHEN pg_input_is_valid(payload_json::text, 'jsonb') THEN payload_json::jsonb END"
            path = ", ".join(repr(key) for key in keys)
            value = f"jsonb_extract_path_text({document}, {path})"
            if text_only:
                return f"CASE WHEN jsonb_typeof(jsonb_extract_path({document}, {path})) = 'string' THEN {value} END"
        else:
            document = "CASE WHEN json_valid(payload_json) THEN payload_json END"
            path = "'$." + ".".join(keys) + "'"
            value = f"json_extract({document}, {path})"
            if text_only:
                return f"CASE WHEN json_type({document}, {path}) = 'text' THEN {value} END"
        return value

    rows = connection.execute(f"""
        SELECT c.id, c.job_id, c.status, c.created_at, c.updated_at, c.question AS original,
               j.question AS job_question, j.last_error AS job_error, {field('retest','state')} AS result,
               {field('retest','sha')} AS tested_sha,
               {field('retest','revision')} AS rev,
               {field('retest','source_urls')} AS urls,
               {field('entity_id', text_only=True)} AS candidate_entity,
               {field('topic_id', text_only=True)} AS candidate_topic,
               {field('claim_id')} AS claim
          FROM knowledge_candidates AS c
          LEFT JOIN knowledge_update_jobs AS j ON j.id = c.job_id
         WHERE {field('origin')}='national_practice'
         ORDER BY c.id DESC
    """).fetchall()
    def sha(value):
        return value.lower() if isinstance(value, str) and re.fullmatch("[0-9a-fA-F]{40}", value) else None

    current = deployment_commit() or None
    counts = dict.fromkeys(("ONLINE_VERIFIED", "ONLINE_ANSWER_ONLY", "TRACE_OK",
                            "PENDING", "RECHECK_FAILED", "UNKNOWN"), 0)
    waiting = unlinked = same_version = published = 0
    questions = {}
    jobs = dict.fromkeys(("NO_JOB", "CHECK_JOB", "LINKED"), 0)
    from selfqa_catalog import fingerprint
    details = []
    for row in rows:
        unlinked += row["job_id"] is None
        waiting += row["status"] == "CANDIDATE"
        original = row["original"]
        key = fingerprint(original) if isinstance(original, str) and original.strip() else None
        if key is not None:
            questions[key] = questions.get(key, 0) + 1
        published += row["status"] == "PUBLISHED"
        job_trace = "NO_JOB" if row["job_id"] is None else "CHECK_JOB"
        if row["job_id"] is not None and key is not None and row["job_question"] == original:
            job_trace = "LINKED"
        jobs[job_trace] += 1
        status = row["status"] if row["status"] in CANDIDATE_STATES else "UNKNOWN"
        error = row["job_error"]
        reason = error if isinstance(error, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{2,60}", error) else None
        record = dict(id=row["id"], job_id=row["job_id"], job_trace=job_trace, status=status,
                      created_at=row["created_at"], updated_at=row["updated_at"],
                      job_reason=reason)
        if records is not None:
            records.append((key, record))
        if row["status"] != "APPROVED":
            continue
        state = row["result"] if row["result"] in counts else "UNKNOWN"
        counts[state] += 1
        tested = sha(row["tested_sha"])
        revision = str(row["rev"])
        revision = int(revision) if re.fullmatch("[1-9][0-9]{0,9}", revision) else None
        claim = row["claim"]
        if not isinstance(claim, str) or not re.fullmatch("[a-z0-9][a-z0-9:._-]{0,119}", claim):
            claim = None
        if current and current == tested and claim and revision and state == "ONLINE_VERIFIED":
            same_version += 1
        record.update(trace_id=f"national_practice:{row['id']}", claim_id=claim, revision=revision,
                      sha=tested, state=state)
        item = record
        if evidence is not None:
            try:
                urls = json.loads(row["urls"] or "[]")
            except (ValueError, TypeError, RecursionError):
                urls = []
            scope = (row["candidate_entity"], row["candidate_topic"])
            evidence.append((item, urls if isinstance(urls, list) else [], key, scope))
        if len(details) < 30:
            _format_record_dates(item)
            details.append(item)
    approved = sum(counts.values())
    return dict(total=len(rows), unlinked=unlinked, candidates=waiting, approved=approved,
                published=published, duplicate_questions=sum(n > 1 for n in questions.values()),
                other=len(rows)-waiting-approved, retests=counts, details=details, job_trace=jobs,
                current_sha=current, verified_on_version=same_version if current else None)


def learning_status(db, *, review=None):
    records = [] if review is not None else None
    report = {"ok": False, "backend": "unavailable", "state": "HOLD_QUEUE_UNAVAILABLE",
              "jobs": {}, "candidates": {}, "last_success_at": None,
              "adaptive_memory": {"state": "NOT_OBSERVED"},
              "publication_policy": "REFERENCE_ONLY until validation/review"}
    connection = None
    evidence = []
    try:
        connection = db()
        backend = storage_backend(connection)
        if backend == "postgres":
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            connection.execute("SET LOCAL statement_timeout = '2s'")
        else:
            connection.execute("BEGIN")
        jobs = connection.execute("SELECT status, COUNT(*) AS n FROM knowledge_update_jobs GROUP BY status").fetchall()
        candidates = connection.execute("SELECT status, COUNT(*) AS n FROM knowledge_candidates GROUP BY status").fetchall()
        last = connection.execute("""SELECT MAX(created_at) AS created_at FROM knowledge_candidates""").fetchone()
        report.update(ok=True, backend=backend, state="QUEUE_OBSERVED",
                      jobs=_status_counts(jobs, JOB_STATES), candidates=_status_counts(candidates, CANDIDATE_STATES),
                      last_success_at=utc_timestamp(last["created_at"] if last else None))
        try:
            report["national"] = _practice_summary(connection, backend, evidence, records)
        except Exception:
            report["national"] = None
    except Exception:
        return report
    finally:
        if connection is not None:
            connection.close()
    if os.getenv("VERCEL_ENV") == "production" and os.getenv("HDVIA_AUTOMATION_STOP") == "0":
        try:
            from guide_cycle import admin_report
            from practice_verification import reconcile
            national = report.get("national")
            def compare(rows):
                if national is not None and rows:
                    national["audit"] = reconcile(evidence, rows, national["current_sha"])
            report["practice"] = admin_report(compare)
        except Exception:
            report["practice"] = {"state": "UNAVAILABLE"}
            if records is not None:
                for _, item in records:
                    item.pop("audit_state", None)
    if records is not None and report.get("national") is not None:
        try:
            from selfqa_catalog import review_page
            page = review_page(records, review)
            for row in page["rows"]:
                if row["record"] is not None:
                    _format_record_dates(row["record"])
            report["review"] = page
        except Exception:
            report["review"] = None
    return report
