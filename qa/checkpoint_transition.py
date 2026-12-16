"""Read-only carryover rehearsal for the existing isolated QA catalog.

This exports an unprivileged review packet, not an import/migration or worker
authorization. Old review evidence is never relabeled as a fresh review.
Only a bounded catalog with no archived holds is supported by this rehearsal.
"""
from qa.unified_learning_handoff import (
    SCOPE, _digest, _validate_scope, MAX_REVIEW, reconcile_catalog_children)
from qa.unified_review_feedback import current_review, HANDOFF_KEY, REVIEW_KEY
from qa.evolution_safety import require, sha as valid_sha

FLAGS={"execution_authorized":False,"source_read_authorized":False,
       "publication_authorized":False,"production_write":False,
       "quality_gap_closed":False,"migration_authorized":False}

def rehearse_carryover(store, completion, *, old_sha, candidate_sha):
    """Call with a read-only store and independently selected revisions."""
    require(valid_sha(old_sha) and valid_sha(candidate_sha) and old_sha!=candidate_sha,
            "Invalid transition revisions")
    before=store.current(HANDOFF_KEY)
    reviewed=store.current(REVIEW_KEY)
    for cp,key in ((before,HANDOFF_KEY),(reviewed,REVIEW_KEY)):
        require(isinstance(cp,dict) and cp.get("task_key")==key
                and type(cp.get("revision")) is int and cp["revision"]>0
                and isinstance(cp.get("payload"),dict)
                and cp["payload"].get("target_sha")==old_sha,
                "Missing exact historical checkpoint")
    catalog=before["payload"]
    review=reviewed["payload"]
    require(catalog.get("state")=="CYCLE_REVIEW_REQUIRED" and
            review.get("state")=="INDEPENDENT_REVIEW_REQUIRED" and
            catalog.get("handoff_revision")==before["revision"] and
            review.get("handoff_revision")==before["revision"],
            "Unpaired historical checkpoints")
    require(all(x.get("publication_authorized") is False and
                type(x.get("quality_gaps_closed")) is int and x["quality_gaps_closed"]==0
                for x in (catalog,review)) and
            all(type(catalog.get(k)) is int and catalog[k]==0
                for k in ("published","production_writes","external_ai_calls")) and
            review.get("all_processes_running") is False,
            "Unsafe historical checkpoint")
    handoff=catalog.get("learning_handoff")
    require(isinstance(handoff,dict) and handoff.get("target_sha")==old_sha and
            handoff.get("publication_authorized") is False and
            handoff.get("editorial_hold_ids")==[],
            "Archived holds require separate reviewed migration")
    cursor=catalog.get("cursor")
    require(isinstance(cursor,str) and len(cursor)<=200,"Invalid historical cursor")
    parents=handoff.get("review_identities")
    require(isinstance(parents,list) and 0<len(parents)<=MAX_REVIEW,"Invalid active inventory")
    for parent in parents:
        _validate_scope(parent)
    ids=[p["task_id"] for p in parents]
    require(len(set(ids))==len(ids),"Duplicate historical parent")
    rows=review.get("rows")
    require(isinstance(rows,list) and len(rows)<=6 and all(isinstance(r,dict) for r in rows),
            "Invalid historical review")
    indexed={r.get("task_id"):r for r in rows}
    require(len(indexed)==len(rows) and set(indexed)==set(ids),
            "Complete independent review required")
    prior_children=handoff.get("retained_child_receipts")
    require(isinstance(prior_children,list),"Missing child inventory")
    children=reconcile_catalog_children(store,parents,prior_receipts=prior_children)
    require(children==sorted(prior_children,key=lambda r:r["task_id"]),
            "Child inventory changed during rehearsal")
    receipts=[]
    attempt_checkpoints={}
    for identity in parents:
        row=indexed[identity["task_id"]]
        exact=current_review(completion,identity)
        require(exact is not None and all(exact.get(k)==row.get(k)
                    for k in ("task_id","completion_id","record_id","next_action"))
                and _digest(exact)==row.get("receipt_sha256")
                and row.get("state")=="HOLD_RESEARCH_OR_EDITORIAL_REVIEW"
                and exact.get("next_action")=="REVIEW_MISSING_EVIDENCE"
                and all(row.get(k) is False for k in
                    ("execution_authorized","source_read_authorized",
                     "publication_authorized","quality_gap_closed","actual_answer_retested")),
                "Current completion differs from historical review")
        key="research-attempt:"+exact["completion_id"]
        attempt=store.current(key)
        require(isinstance(attempt,dict) and attempt.get("task_key")==key
                and type(attempt.get("revision")) is int and attempt["revision"]>0
                and isinstance(attempt.get("payload"),dict)
                and attempt["payload"].get("attempt_key")==key
                and attempt["payload"].get("status")=="STARTED_NOT_COMPLETED"
                and type(attempt["payload"].get("attempt_number")) is int
                and attempt["payload"]["attempt_number"]==attempt["revision"],
                "Attempt history requires reconciliation")
        attempt_checkpoints[key]=attempt
        receipts.append({"task_id":identity["task_id"],
            "scope_sha256":_digest({k:identity.get(k) for k in SCOPE}),
            "completion_id":exact["completion_id"],"record_id":exact["record_id"],
            "historical_review_sha256":_digest(exact),
            "attempt_markers":attempt["revision"],
            "attempt_checkpoint_sha256":_digest(attempt),
            "completed_retry_outcomes_verified":False,
            "state":"FRESH_INDEPENDENT_REVIEW_REQUIRED"})
    # Re-read before returning; this is a rehearsal, not a locked snapshot or
    # an exactly-once guarantee. A real transition must use a protected guard.
    require(store.current(HANDOFF_KEY)==before and store.current(REVIEW_KEY)==reviewed,
            "Historical checkpoint advanced")
    require(all(store.current(k)==v for k,v in attempt_checkpoints.items()),
            "Attempt history advanced")
    require(reconcile_catalog_children(store,parents,prior_receipts=children)==children,
            "Child inventory advanced")
    for identity,receipt in zip(parents,receipts):
        exact=current_review(completion,identity)
        require(exact is not None and _digest(exact)==receipt["historical_review_sha256"],
                "Completion advanced")
    packet={"mode":"READ_ONLY_CARRYOVER_REHEARSAL","state":"FRESH_REVIEW_REQUIRED",
            "old_sha":old_sha,"candidate_sha":candidate_sha,
            "catalog_revision":before["revision"],"review_revision":reviewed["revision"],
            "catalog_checkpoint_sha256":_digest(before),
            "review_checkpoint_sha256":_digest(reviewed),
            "cursor":cursor,"retained_parent_count":len(parents),
            "retained_child_count":len(children),"parent_receipts":receipts,
            "child_receipts":children,"fresh_review_count":0,
            "executed_retries":0,"quality_gaps_closed":0,**FLAGS}
    return {**packet,"packet_sha256":_digest(packet)}
