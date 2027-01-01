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


def _reference_rows(inserted):
    return [r for r in inserted if r["topic_id"] in FACET_TERMS][:4]


def _read_reference(inserted, collector):
    # Only newly admitted gaps may spend network budget. One exact geographic
    # article, one family, <=2 HTTP requests, supported section selection only.
    usable = _reference_rows(inserted)
    if not usable or not _active() or not can_wait(1.5):
        return None
    scopes = [r["required_claim_scopes"][0] for r in usable]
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
    rows = _reference_rows(inserted)
    allowed = {(row["entity_id"], row["topic_id"]): row["entity"] for row in rows}
    observations = receipt.get("observations")
    if not isinstance(observations, list) or not 1 <= len(observations) <= 4:
        return 0
    # Older callers supply bare pointers. Reject contradictions in any
    # additional article metadata before opening a write transaction.
    review = receipt.get("reference_review", {})
    if (not isinstance(review, dict) or review.get("article_read", True) is not True
            or review.get("reference_only", True) is not True
            or review.get("claim_verified", False) is not False
            or review.get("publication_authorized", False) is not False):
        return 0
    count = review.get("reference_count", len(observations))
    if type(count) is not int or count != len(observations):
        return 0
    revisions = {}
    for obs in observations:
        if not isinstance(obs, dict):
            return 0
        rev, url = obs.get("revision_id"), obs.get("source_url")
        key = obs.get("entity_id"), obs.get("topic_id")
        if (not all(isinstance(k, str) for k in key) or key not in allowed or key in revisions
                or obs.get("entity", allowed[key]) != allowed[key]
                or obs.get("source") != "wikipedia" or type(obs.get("confidence")) not in (int, float)
                or obs["confidence"] != 0 or type(rev) is not int or not 0 < rev < 10**16
                or url != "https://vi.wikipedia.org/w/index.php?oldid=" + str(rev)):
            return 0
        value = obs.get("value", {})
        if (not isinstance(value, dict) or value.get("reference_only", True) is not True
                or type(value.get("revision", rev)) is not int or value.get("revision", rev) != rev):
            return 0
        revisions[key] = url
    # This lane issued one article read. Mixed versions cannot be its receipt.
    if len(set(revisions.values())) != 1:
        return 0
    conn = None
    try:
        conn = open_db()
        if conn.backend != "postgres" or not _active():
            return 0
        conn.execute("SET LOCAL statement_timeout = '1s'")
        conn.execute("SET LOCAL lock_timeout = '500ms'")
        count = 0
        for row in rows:
            url = revisions.get((row["entity_id"],row["topic_id"]))
            if url:
                if not _active():
                    return 0
                count += conn.execute("UPDATE knowledge_update_jobs SET last_error=?, updated_at=? "
                                      "WHERE id=? AND question=? AND status=? AND place=? AND domain=? "
                                      "AND last_error IS NULL",
                                      ("REFERENCE_REVIEW_REQUIRED|"+url, now(),row["id"],
                                       row["job_question"],STATUS,row["entity"],row["domain"])).rowcount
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


# Only the existing scheduled coordinators may change these lifecycle states.
# A live guide request reads the exact scoped jobs and produces observations;
# it never approves a candidate, changes a claim or writes a completion flag.
LIFECYCLE_STATES = (STATUS, "GAP_CANDIDATE_STAGED", "GAP_RETEST_PENDING",
                    "GAP_RECHECK_FAILED", "GAP_REVIEW_HOLD", "GAP_ONLINE_VERIFIED")
CANDIDATE_LINK = re.compile(r"GAP_CANDIDATE_V1\|([1-9][0-9]{0,17})")
MAX_CLAIM_CHECKS = 3


def _guide_scopes(result):
    """Recover only canonical, unambiguous public scope from actual coverage."""
    from cognitive_evidence_bridge import typed_review
    from knowledge_recognition import recognize
    from research_brain import ResearchBrain
    cog = result.get("cognition") or {}
    typed = typed_review(result)
    if (cog.get("action") != "GUIDE_SCRIPT" or result.get("data_status") not in {"PARTIAL", "VERIFIED"}
            or cog.get("requested_year") is not None or cog.get("causal_scope_unresolved")
            or cog.get("time_scope_unresolved") or typed.get("identity_scope_unresolved")
            or result.get("pending_clarification") or result.get("error") or result.get("days")):
        return [], {}
    matrix = typed.get("matrix") or []
    coverage = cog.get("coverage") or []
    names = {r.get("subject") for r in coverage if isinstance(r, dict) and isinstance(r.get("subject"), str)}
    if (not matrix or len(matrix) != len(coverage) or len(matrix) > 16 or len(names) != 1
            or len({r["entity_id"] for r in matrix}) != 1
            or any(r["state"] == "DUPLICATE_SCOPE" for r in matrix)):
        return [], {}
    rec = recognize(next(iter(names)))
    if rec.get("ambiguities") or rec.get("unresolved_specific"):
        return [], {}
    # Planning-only projection of every facet, including now-covered facets.
    # Retain the genuine matrix separately; never alter result/evidence.
    query_matrix = [{**r, "state":"MISSING"} for r in matrix]
    questions = ResearchBrain().answer_gap_questions(
        {**typed,"matrix":query_matrix}, {}, rec.get("entities"), guide_full_scope=True)
    return _canonical(questions), {(r["entity_id"],r["topic_id"]):r["state"] for r in matrix}


def _read_scoped_jobs(rows, open_db):
    """Read one bounded set of owned public jobs, then linked public candidates."""
    import json
    conn = None
    try:
        if not _active():
            return [], {}
        conn = open_db()
        if conn.backend != "postgres":
            return [], {}
        conn.execute("SET LOCAL transaction_read_only = on")
        conn.execute("SET LOCAL statement_timeout = '1s'")
        conn.execute("SET LOCAL lock_timeout = '500ms'")
        keys = {r["job_question"]:r for r in rows}
        jobs = conn.execute(
            "SELECT id,question,place,domain,status,last_error FROM knowledge_update_jobs "
            "WHERE question IN ("+",".join("?" for _ in keys)+") AND status IN ("
            +",".join("?" for _ in LIFECYCLE_STATES)+") ORDER BY id LIMIT 17",
            (*keys,*LIFECYCLE_STATES)).fetchall()
        if len(jobs)>16:
            return [], {}
        seen, checked, candidate_ids = set(), [], set()
        for job in jobs:
            row = keys[job["question"]]
            if (job["question"] in seen or job["place"] != row["entity"] or job["domain"] != row["domain"]
                    or type(job["id"]) is not int or job["id"] <= 0):
                return [], {}
            seen.add(job["question"])
            marker = CANDIDATE_LINK.fullmatch(job["last_error"]) if isinstance(job["last_error"],str) else None
            linked = int(marker[1]) if marker and job["status"] != STATUS else None
            if linked:
                candidate_ids.add(linked)
            checked.append(({**row, "job_id":job["id"], "status":job["status"]},linked))
        candidates = {}
        if candidate_ids and _active():
            records = conn.execute(
                "SELECT id,job_id,status,payload_json FROM knowledge_candidates WHERE id IN ("
                +",".join("?" for _ in candidate_ids)+") AND job_id IS NULL AND "
                "CASE WHEN payload_json IS JSON OBJECT THEN payload_json::jsonb->>'origin' "
                "IN ('national_practice','van_manual_review') ELSE false END",
                tuple(sorted(candidate_ids))).fetchall()
            for row in records:
                try:
                    payload = json.loads(row["payload_json"])
                except (ValueError, TypeError):
                    continue
                if isinstance(payload,dict):
                    candidates[row["id"]] = {"id":row["id"],"job_id":row["job_id"],
                                              "status":row["status"],"payload":payload}
        return checked,candidates
    finally:
        if conn is not None:
            try:
                conn.rollback()
            finally:
                conn.close()


def _candidate_matches(scope, linked, candidate):
    payload = candidate.get("payload") or {}
    return (type(linked) is int and candidate.get("id")==linked and candidate.get("job_id") is None
            and payload.get("origin") in {"national_practice","van_manual_review"}
            and all(payload.get(k)==scope[k] for k in ("entity_id","topic_id","domain")))


def _retest_valid(retest, claim, commit, instant):
    from datetime import datetime
    from knowledge_claims import claim_source_urls
    if (not isinstance(retest,dict) or not re.fullmatch(r"[0-9a-f]{40}",str(commit))
            or retest.get("mode")!="ONLINE" or retest.get("state")!="ONLINE_VERIFIED"
            or retest.get("sha")!=commit or type(retest.get("revision")) is not int
            or retest["revision"]!=claim["revision"]
            or retest.get("claim_id",claim["knowledge_id"])!=claim["knowledge_id"]):
        return False
    try:
        stamp=datetime.fromisoformat(retest["tested_at"].replace("Z","+00:00"))
        valid_time=stamp.tzinfo is not None and stamp<=instant
    except (KeyError,TypeError,ValueError,AttributeError):
        return False
    urls = retest.get("source_urls")
    allowed = set(claim_source_urls(claim,now=instant))
    return (valid_time and isinstance(urls,list) and bool(urls)
            and all(isinstance(url,str) and url in allowed for url in urls))


def _guide_consumes(result, claim, matrix_state, instant):
    from knowledge_claims import claim_source_urls
    if (matrix_state!="TRACEABLE" or not isinstance(claim.get("value"),str) or not claim["value"].strip()
            or not isinstance(result.get("answer"),str) or claim["value"] not in result["answer"]):
        return False
    cid = claim["knowledge_id"]
    allowed = set(claim_source_urls(claim,now=instant))
    for row in result.get("knowledge_evidence") or []:
        if (not isinstance(row,dict) or row.get("source")!="HDVIA Verified Knowledge Warehouse"
                or row.get("status")!="VERIFIED" or row.get("background_only") or row.get("regional_context_only")
                or row.get("entity_id")!=claim["entity_id"] or row.get("claim_key")!=claim["topic_id"]):
            continue
        urls, ids, revisions = row.get("source_urls"), row.get("claim_ids"), row.get("claim_revisions")
        if (not isinstance(urls,list) or not urls or not all(isinstance(u,str) and u in allowed for u in urls)
                or not isinstance(ids,list) or cid not in ids or not isinstance(revisions,list)):
            continue
        refs=[ref for ref in revisions if isinstance(ref,dict) and ref.get("knowledge_id")==cid]
        if len(refs)==1 and type(refs[0].get("revision")) is int and refs[0]=={"knowledge_id":cid,"revision":claim["revision"]}:
            return True
    return False


def observe_learning(result, *, open_db, current_claim, commit, instant=None):
    """Bounded live receipt from the rendered draft + independent online retest.

    No writes here, including for already closed states. Revalidate against
    current ledger every time examined. An individual receipt never means the
    entire guide or nationwide dataset is complete.
    """
    from collections import Counter
    from datetime import datetime, timezone
    from knowledge_claims import claim_source_urls, has_public_evidence
    report={"counts":{},"receipts":[]}
    if not _active():
        return report
    try:
        rows,matrix=_guide_scopes(result)
        if not rows:
            return report
        linked,candidates=_read_scoped_jobs(rows,open_db)
        if not linked or not _active():
            return report
        instant=instant or datetime.now(timezone.utc)
        counts=Counter()
        # Try new staged work before rechecking previously closed observations.
        def priority(item):
            scope,cid=item
            retest=(candidates.get(cid,{}).get("payload") or {}).get("retest")
            current=(isinstance(retest,dict) and retest.get("state")=="ONLINE_VERIFIED"
                     and retest.get("mode")=="ONLINE" and retest.get("sha")==commit)
            return (not current,scope["status"]=="GAP_ONLINE_VERIFIED",scope["job_id"])
        linked.sort(key=priority)
        checks=0
        for scope,cid in linked:
            if not _active():
                return {"counts":{},"receipts":[]}
            state="GAP_REVIEW_HOLD"
            candidate=candidates.get(cid,{})
            payload=candidate.get("payload") or {}
            if scope["status"]==STATUS:
                state=STATUS
            elif _candidate_matches(scope,cid,candidate):
                if candidate["status"]=="CANDIDATE":
                    state="GAP_CANDIDATE_STAGED"
                elif candidate["status"]=="APPROVED":
                    state="GAP_RETEST_PENDING"
                    if checks<MAX_CLAIM_CHECKS and isinstance(payload.get("claim_id"),str) and re.fullmatch(r"[A-Za-z0-9_:./-]{1,160}",payload["claim_id"]):
                        checks+=1
                        claim=current_claim(payload["claim_id"])
                        if not isinstance(claim,dict) or not _active():
                            state="GAP_REVIEW_HOLD"
                        else:
                            origins=claim.get("origin_candidate_ids")
                            urls=claim_source_urls(claim,now=instant)
                            if (claim.get("knowledge_id")!=payload["claim_id"] or type(claim.get("revision")) is not int
                                    or claim["revision"]<1 or not isinstance(origins,list)
                                    or not all(type(x) is int and x>0 for x in origins)
                                    or cid not in origins or len(origins)!=len(set(origins))
                                    or any(claim.get(k)!=scope[k] for k in ("entity_id","topic_id","domain"))
                                    or claim.get("related_entity_id") or claim.get("publication_authorized") is not True
                                    or claim.get("publication_status")!="APPROVED_FOR_PUBLICATION"
                                    or claim.get("rights_status")!="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
                                    or not has_public_evidence(claim,now=instant) or payload.get("source_url") not in urls):
                                state="GAP_REVIEW_HOLD"
                            elif _retest_valid(payload.get("retest"),claim,commit,instant):
                                state="GAP_RECHECK_FAILED"
                                if _guide_consumes(result,claim,matrix.get((scope["entity_id"],scope["topic_id"])),instant):
                                    state="GAP_ONLINE_VERIFIED"
                                    report["receipts"].append({"job_id":scope["job_id"],"candidate_id":cid,
                                        "claim_id":claim["knowledge_id"],"revision":claim["revision"],"sha":commit,
                                        "entity_id":scope["entity_id"],"topic_id":scope["topic_id"]})
            counts[state]+=1
        if not _active():
            return {"counts":{},"receipts":[]}
        report["counts"]=dict(counts)
        return report
    except Exception:
        # An observation failure is never a verified receipt or a reply failure.
        return {"counts":{},"receipts":[]}
