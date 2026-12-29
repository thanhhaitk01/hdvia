"""Advisory evidence-bound learning progress and next review actions.

A replay is not proof of live use, publication, generalization or mastery.
No training, source call, credential, permission, or ledger write here.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json

POLICY = "HDVIA_ADAPTIVE_SELF_LEARNING_REVIEW_V1"
HOLD = {"review_only": True, "execution_authorized": False,
        "source_read_authorized": False, "publication_authorized": False,
        "quality_gap_closed": False}


def _transition(retest):
    if retest is None:
        return "NOT_RETESTED"
    if (not isinstance(retest,dict) or retest.get("scope")!="APPROVED_SANDBOX_ONLY"
            or retest.get("counts_toward_selfqa") is not False):
        raise ValueError("Unrecognized learning retest")
    before,after=retest.get("before"),retest.get("after")
    if any(not isinstance(x,dict) or type(x.get("ok")) is not bool
           or not isinstance(x.get("failures"),list)
           or any(not isinstance(f,str) for f in x["failures"]) for x in (before,after)):
        raise ValueError("Invalid learning comparison")
    if after["ok"]:
        return "REPLAY_STILL_PASS" if before["ok"] else "REPLAY_IMPROVED"
    if before["ok"]:
        return "REPLAY_REGRESSED"
    prior,current=set(before["failures"]),set(after["failures"])
    if current < prior:
        return "REPLAY_PARTIALLY_IMPROVED"
    if prior < current:
        return "REPLAY_WORSENED"
    return "REPLAY_UNCHANGED" if prior==current else "REPLAY_CHANGED_FAILURES"


def cycle_review(entries, eligible_ids):
    """Report the whole current cohort once, including unadmitted tasks.

    A previous completion or a better sandbox replay cannot close a gap.
    Source observations count unique task/source opportunities, not verified
    claims; duplicate responses do not inflate the signal.
    """
    from research_brain import requested_claim_scopes, claim_qualifiers
    if (not isinstance(entries,list) or not isinstance(eligible_ids,list)
            or len(eligible_ids)>5000 or any(not isinstance(k,str) or not k for k in eligible_ids)
            or len(set(eligible_ids))!=len(eligible_ids)):
        raise ValueError("Invalid learning cohort")
    eligibility=set(eligible_ids)
    lookup={}
    for entry in entries:
        task=entry.get("task") if isinstance(entry,dict) else None
        tid=task.get("task_id") if isinstance(task,dict) else None
        if not isinstance(tid,str) or tid not in eligibility or tid in lookup:
            raise ValueError("Ambiguous learning entry")
        lookup[tid]=entry
    rows=[]
    source_counts=defaultdict(Counter)
    for tid in eligible_ids:
        entry=lookup.get(tid)
        if not entry:
            rows.append({"task_id":tid,"state":"NOT_ADMITTED","next_review":"REVIEW_ADMISSION",**HOLD})
            continue
        task=entry["task"]
        state=_transition(entry.get("retest"))
        evidence=entry.get("evidence") or {}
        status=evidence.get("status")
        decision=entry.get("decision") or {}
        if state in {"REPLAY_REGRESSED","REPLAY_WORSENED","REPLAY_CHANGED_FAILURES"}:
            action="DIAGNOSE_REGRESSION"
        elif state in {"REPLAY_IMPROVED","REPLAY_STILL_PASS"}:
            action="INDEPENDENT_ACTUAL_ANSWER_RETEST_AND_REGRESSION_REPLAY"
        elif state in {"REPLAY_PARTIALLY_IMPROVED","REPLAY_UNCHANGED"}:
            action="REVIEW_REMAINING_SCOPE_AND_SOURCE"
        elif decision.get("quality_state")=="WAITING_CURATOR" or status=="CANDIDATE_REVIEW":
            action="REVIEW_EXACT_CANDIDATE"
        elif status=="LIVE_UNAVAILABLE":
            action="REVIEW_PROVIDER_AVAILABILITY"
        elif entry.get("completion"):
            action="REVIEW_EVIDENCE_OR_ANSWER_HANDOFF"
        else:
            action="REVIEW_PENDING_TASK"
        scope=[task.get("entity_id"),task.get("topic_id"),task.get("related_entity_id"),
               requested_claim_scopes(task),claim_qualifiers(task)]
        key=sha256(json.dumps(scope,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        rows.append({"task_id":tid,"scope_sha256":key,"state":state,
                     "next_review":action,**HOLD})
        per_source=defaultdict(set)
        for item in evidence.get("source_outcomes",[]):
            if (isinstance(item,dict) and isinstance(item.get("source"),str)
                    and item.get("status") in {"FETCHED","LIVE_UNAVAILABLE","DISABLED"}):
                per_source[item["source"]].add(item["status"])
        for source,states in per_source.items():
            label=next(iter(states)) if len(states)==1 else "CONFLICTING_OBSERVATIONS"
            source_counts[source][label]+=1
    return {"policy":POLICY,"eligible":len(eligible_ids),"admitted":len(lookup),
            "states":dict(sorted(Counter(r["state"] for r in rows).items())),
            "next_reviews":dict(sorted(Counter(r["next_review"] for r in rows).items())),
            "source_access_observations":{k:dict(sorted(v.items())) for k,v in sorted(source_counts.items())},
            "source_quality_inferred":False,"actual_answer_acceptance":False,
            "scores_changed":False,"rows":rows,**HOLD}


def quality_curriculum(reviews, *, limit=100):
    """Order existing exact ledger review receipts, not new execution tasks.

    Prioritize downstream retests and unresolved scope before new collection;
    within each lane spread across subjects. Receipts are already reconciled
    by the caller. Only stable IDs, actions, and stage metadata are emitted.
    """
    if type(limit) is not int or not 1<=limit<=5000 or not isinstance(reviews,list) or len(reviews)>5000:
        raise ValueError("Invalid quality curriculum")
    lanes = {"RETEST_EXACT_PUBLISHED_ANSWER": 0, "REVIEW_MISSING_SCOPE": 1,
             "REVIEW_PUBLICATION_AND_SYNC": 2, "REVIEW_PUBLICATION_HOLD": 3,
             "REVIEW_EXACT_CANDIDATE": 4, "REVIEW_MISSING_EVIDENCE": 5,
             "REVIEW_LEGACY_COMPLETION": 6}
    groups=defaultdict(list)
    seen=set()
    for r in reviews:
        if (not isinstance(r,dict) or any(r.get(k) is not v for k,v in HOLD.items())
                or not isinstance(r.get("completion_id"),str) or not r["completion_id"]
                or r["completion_id"] in seen or not isinstance(r.get("record_id"),str)
                or r.get("next_action") not in lanes):
            raise ValueError("Invalid retained quality review")
        seen.add(r["completion_id"])
        groups[lanes[r["next_action"]]].append(r)
    from collections import deque
    ordered=[]
    for lane in sorted(groups):
        subjects=defaultdict(deque)
        for r in sorted(groups[lane],key=lambda row:row["completion_id"]):
            subject=r.get("entity_id")
            subjects[subject if isinstance(subject,str) and subject else ""].append(r)
        while subjects and len(ordered)<limit:
            for subject in sorted(subjects):
                if len(ordered)>=limit: break
                r=subjects[subject].popleft()
                ordered.append({"completion_id":r["completion_id"],"record_id":r["record_id"],
                                "entity_id":r.get("entity_id"),"next_action":r["next_action"],**HOLD})
                if not subjects[subject]: del subjects[subject]
        if len(ordered)>=limit: break
    planned={r["completion_id"] for r in ordered}
    deferred=[r for rows in groups.values() for r in rows if r["completion_id"] not in planned]
    return {"policy":POLICY,"review_count":len(seen),"planned_count":len(ordered),
            "planned_by_action":dict(sorted(Counter(r["next_action"] for r in ordered).items())),
            "deferred_by_action":dict(sorted(Counter(r["next_action"] for r in deferred).items())),
            "deferred_subject_count":len({r.get("entity_id") for r in deferred if isinstance(r.get("entity_id"),str)}),
            "remaining":len(seen)-len(ordered),"review_tasks":ordered,**HOLD}
