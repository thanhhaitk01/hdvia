"""Production guide-gap intake: exact public topics, bounded free reference read.

This is not the approved-claim pipeline. Existing held research grants remain
unchanged; the request lane queues canonical public tasks only and retains a
revision pointer for subsequent independent verification. No raw user query.
"""
from __future__ import annotations

import os
import re
from research_brain import TOPIC_DOMAIN, claim_qualifiers, now, task_identity
from research_task_admission import research_stopped
from provider_budget import provider_budget, can_wait
from scoped_article_research import FACET_TERMS, adapter_candidates, collect
from public_apis import PublicProvider

STATUS = "GAP_REVIEW_PENDING"
MAX_PENDING = 1000
LOCK = (1852001, 128)


def _active():
    return (os.environ.get("VERCEL_ENV") == "production"
            and os.environ.get("HDVIA_AUTO_KNOWLEDGE_ENRICH", "1") == "1"
            and not research_stopped())


def _canonical(questions):
    from knowledge_cognition import BY_ID
    from knowledge_recognition import recognize
    if not isinstance(questions, list) or not 1 <= len(questions) <= 16:
        return []
    out, identities, topics = [], set(), set()
    for q in questions:
        if not isinstance(q, dict):
            return []
        eid, name, topic = q.get("entity_id"), q.get("entity"), q.get("topic_id")
        if (not isinstance(eid, str) or not re.fullmatch(r"(?:dst|adm):[a-z0-9_-]+|rec:[0-9a-f]{20}", eid)
                or not isinstance(name, str) or not 0 < len(name) <= 120
                or not isinstance(topic, str) or topic not in BY_ID or topic in topics
                or q.get("review_only") is not True
                or any(q.get(key) is not False for key in ("execution_authorized",
                    "source_read_authorized", "publication_authorized", "curator_approved_for_publication"))
                or q.get("publication_policy") != "REVIEW_REQUIRED"
                or q.get("related_entity_id") or q.get("national_scope_id")
                or claim_qualifiers(q)):
            return []
        domain = "DESTINATION" if topic == "overview" else TOPIC_DOMAIN.get(topic.split("/", 1)[0])
        if domain not in {"DESTINATION","GEOGRAPHY","NATURE","HISTORY","CULTURE","PEOPLE",
                          "RELIGION","FOOD","ARCHITECTURE","ECONOMY","TOURISM"} or q.get("domain") != domain:
            return []
        scope = {"entity_id":eid,"topic_id":topic}
        question = f"Đối chiếu nguồn công khai về {BY_ID[topic][1]} của {name}."
        if q.get("required_claim_scopes") != [scope] or q.get("question") != question:
            return []
        identities.add((eid, name))
        topics.add(topic)
        out.append({"entity_id": eid, "entity": name, "topic_id": topic, "domain": domain,
                    "question": question, "required_claim_scopes": [scope],
                    "job_question": f"[HDVIA_GAP_V1|{eid}|{topic}] {question}"})
    if len(identities) != 1:
        return []
    eid, name = next(iter(identities))
    rec = recognize(name)
    entities = rec.get("entities") or []
    if (len(entities) != 1 or rec.get("ambiguities") or rec.get("unresolved_specific")
            or entities[0].get("entity_id") != eid or entities[0].get("name") != name
            or entities[0].get("is_geographic") is not True
            or entities[0].get("recognition_status") not in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}):
        return []
    return out


def _queue(rows, open_db):
    conn = None
    try:
        if not _active():
            return "HOLD_RESEARCH_STOP", [], 0
        conn = open_db()
        if conn.backend != "postgres":
            return "HOLD_GAP_INTAKE_UNAVAILABLE", [], 0
        conn.execute("SET LOCAL statement_timeout = '1s'")
        conn.execute("SET LOCAL lock_timeout = '500ms'")
        locked = conn.execute("SELECT pg_try_advisory_xact_lock(?,?) AS acquired", LOCK).fetchone()
        if not locked or locked["acquired"] is not True:
            return "HOLD_GAP_INTAKE_BUSY", [], 0
        # Read a capped index/queue window; never read user-created legacy jobs.
        pending = conn.execute("SELECT id FROM knowledge_update_jobs WHERE status=? LIMIT ?",
                               (STATUS, MAX_PENDING)).fetchall()
        capacity = MAX_PENDING - len(pending)
        existing, inserted = 0, []
        stamp = now()
        for row in rows:
            if not _active():
                return "HOLD_RESEARCH_STOP", [], 0
            duplicate = conn.execute(
                "SELECT id FROM knowledge_update_jobs WHERE question=? AND place=? AND domain=? LIMIT 1",
                (row["job_question"],row["entity"],row["domain"])).fetchone()
            if duplicate:
                existing += 1
                continue
            if len(inserted) >= capacity:
                continue
            result = conn.execute("INSERT INTO knowledge_update_jobs(question,place,domain,status,created_at,updated_at) "
                                  "VALUES(?,?,?,?,?,?)",
                                  (row["job_question"],row["entity"],row["domain"],STATUS,stamp,stamp))
            if not result.lastrowid:
                raise RuntimeError("Missing gap intake receipt")
            inserted.append({**row,"id":result.lastrowid})
        if not _active():
            return "HOLD_RESEARCH_STOP", [], 0
        conn.commit()
        state = ("GAP_REVIEW_QUEUED" if inserted else
                 "GAP_REVIEW_ALREADY_QUEUED" if existing == len(rows) else "HOLD_GAP_QUEUE_LIMIT")
        return state, inserted, existing
    except Exception:
        return "HOLD_GAP_INTAKE_UNAVAILABLE", [], 0
    finally:
        if conn is not None:
            try:
                conn.rollback()
            finally:
                conn.close()


class _StoppedProvider:
    """Recheck the stop gate before every HTTP attempt, including page fetch."""
    def __init__(self, *args):
        self.provider = PublicProvider(*args)

    def get(self, *args, **kwargs):
        if not _active():
            return {"ok":False,"failure_class":"STOP","attempts":0}
        return self.provider.get(*args, **kwargs)


def _read_reference(inserted, collector):
    # Only newly admitted gaps may spend network budget. One exact geographic
    # article, one family, <=2 HTTP requests, supported section selection only.
    usable = [r for r in inserted if r["topic_id"] in FACET_TERMS]
    if not usable or not _active() or not can_wait(1.5):
        return None
    scopes = [r["required_claim_scopes"][0] for r in usable[:4]]
    first = usable[0]
    task = {k:first[k] for k in ("entity_id","entity","topic_id","question","domain")}
    task.update(required_claim_scopes=scopes, review_lane=True, review_source_allowlist=["wikipedia"],
                execution_authorized=True, source_read_authorized=True, publication_authorized=False,
                publication_policy="REVIEW_REQUIRED", curator_approved_for_publication=False)
    task["task_id"] = task_identity(task)
    # Only the ephemeral, read-only task has a source-read grant. The original
    # held work and every publication grant remain false.
    if not adapter_candidates(task, task["domain"]):
        return None
    with provider_budget(4):
        return collector(task, limit=2, provider_factory=_StoppedProvider)


def _record_revision(inserted, receipt, open_db):
    """Persist only exact revision pointers, never article text or fact claims."""
    if not isinstance(receipt, dict) or not _active():
        return 0
    observations = receipt.get("observations") or []
    revisions = {}
    for obs in observations[:4]:
        if not isinstance(obs, dict):
            continue
        rev, url = obs.get("revision_id"), obs.get("source_url")
        if (obs.get("source") == "wikipedia" and obs.get("confidence") == 0.0
                and type(rev) is int and 0 < rev < 10**16
                and url == "https://vi.wikipedia.org/w/index.php?oldid="+str(rev)):
            revisions[(obs.get("entity_id"),obs.get("topic_id"))] = url
    if not revisions:
        return 0
    conn = None
    try:
        conn = open_db()
        if conn.backend != "postgres" or not _active():
            return 0
        conn.execute("SET LOCAL statement_timeout = '1s'")
        conn.execute("SET LOCAL lock_timeout = '500ms'")
        count = 0
        for row in inserted:
            url = revisions.get((row["entity_id"],row["topic_id"]))
            if url:
                if not _active():
                    return 0
                count += conn.execute("UPDATE knowledge_update_jobs SET last_error=?, updated_at=? "
                                      "WHERE id=? AND question=? AND status=?",
                                      ("REFERENCE_REVIEW_REQUIRED|"+url, now(),row["id"],
                                       row["job_question"],STATUS)).rowcount
        if not _active():
            return 0
        conn.commit()
        return count
    except Exception:
        return 0
    finally:
        if conn is not None:
            try:
                conn.rollback()
            finally:
                conn.close()


def run(questions, *, open_db, collector=collect):
    report = {"state":"NO_EXACT_RESEARCH_SCOPE","retained_count":0,"existing_count":0,
              "busy_count":0,"external_calls":0,"reference_receipt_count":0,
              "article_read":False,"execution_authorized":False,"publication_authorized":False}
    if not _active():
        return {**report,"state":"HOLD_RESEARCH_STOP"}
    rows = _canonical(questions)
    if not rows:
        return report
    state, inserted, existing = _queue(rows, open_db)
    report.update(state=state, retained_count=len(inserted), existing_count=existing,
                  busy_count=int(state=="HOLD_GAP_INTAKE_BUSY"))
    if not inserted:
        return report
    try:
        receipt = _read_reference(inserted, collector)
        if isinstance(receipt, dict):
            reference = receipt.get("reference_review") or {}
            attempt_counts = [(s.get("result") or {}).get("attempts",0)
                              for s in (receipt.get("sources") or []) if isinstance(s,dict)]
            report.update(external_calls=min(2,sum(a for a in attempt_counts if type(a) is int and 0<=a<=2)),
                          article_read=reference.get("article_read") is True,
                          reference_receipt_count=_record_revision(inserted, receipt, open_db))
    except Exception:
        # The committed public review tasks remain available on provider failure.
        pass
    return report
