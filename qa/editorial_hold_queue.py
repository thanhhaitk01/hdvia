"""Separate diagnosed editorial holds from the active QA work window.

Immutable per-task records preserve exact scope and child receipts. A hold is
not resolved, approved, or authorized to execute. Only a matching independent
review of the current completion can move it out of the active window.
"""
import re
from qa.unified_learning_handoff import _validate_scope, _digest, SCOPE
from qa.unified_review_feedback import current_review, digest, REVIEW_KEY

MAX_HOLDS=512
REVIEWABLE_STATES={"EXACT_EVIDENCE_REQUIRED","IDENTITY_AND_FULL_EVIDENCE_REVIEW",
    "EDITORIAL_PUBLICATION_DECISION_REQUIRED","PUBLICATION_AND_CONSUMER_SYNC_REQUIRED",
    "REMAINING_CLAIM_SCOPE_REQUIRED","CURRENT_EVIDENCE_RECONCILIATION_REQUIRED"}

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def hold_key(sha,tid):
    require(isinstance(sha,str) and re.fullmatch("[0-9a-f]{40}",sha),"Invalid hold revision")
    require(isinstance(tid,str) and 0<len(tid)<=200,"Invalid hold identity")
    return "unified-preview:editorial-hold:"+sha+":"+_digest(tid)

def read_holds(store, ids, sha):
    require(isinstance(ids,list) and len(ids)<=MAX_HOLDS and all(
        isinstance(tid,str) and 0<len(tid)<=200 for tid in ids) and len(set(ids))==len(ids),
        "Invalid editorial hold index")
    if not ids:
        return {}
    keys=[hold_key(sha,tid) for tid in ids]
    records=store.current_many(keys)
    require(set(records)==set(keys),"Missing editorial hold")
    out={}
    for tid,key in zip(ids,keys):
        cp=records[key]
        row=cp.get("payload")
        require(cp.get("task_key")==key and cp.get("revision")==1 and isinstance(row,dict)
            and row.get("target_sha")==sha and row.get("state")=="EDITORIAL_HOLD_UNRESOLVED"
            and row.get("task_id")==tid and row.get("publication_authorized") is False
            and row.get("execution_authorized") is False and row.get("quality_gap_closed") is False,
            "Invalid editorial hold record")
        identity=row.get("identity")
        _validate_scope(identity)
        require(identity["task_id"]==tid and row.get("identity_sha256")==_digest(identity),
            "Editorial hold scope mismatch")
        require(isinstance(row.get("child_receipts"),list),"Missing held child receipts")
        if "recovery_request" in row:
            from qa.evolution_safety import recovery_key
            request=row["recovery_request"]
            require(isinstance(request,dict) and request.get("recovery_key")==recovery_key(request)
                and request.get("target_sha")==sha
                and all(request.get(k)==row.get(k) for k in
                    ("task_id","completion_id","record_id","receipt_sha256"))
                and request.get("required_processes")==["02","03","04","10","28"]
                and request.get("source_policy")=="RECHECK_IDENTITY_AND_APPROVED_SOURCE_REGISTRY",
                "Invalid held recovery request")
        out[tid]=row
    return out

def transfer_reviewed_holds(store, completion, prior, *, sha, handoff_revision):
    """Reconcile previous independent review with current evidence before fetch.

    Only diagnosed research/editorial holds with unchanged completion move.
    Missing/changed/technical failures and actual-answer retests stay active.
    The previous report remains intact if any immutable write fails.
    """
    import copy
    current=copy.deepcopy(prior)
    handoff=current.get("learning_handoff")
    if not handoff:
        return current,0
    require(current.get("target_sha")==sha and handoff.get("target_sha")==sha,
        "Stale editorial hold scope")
    ids=handoff.get("editorial_hold_ids",[])
    archived=read_holds(store,ids,sha)
    active=handoff.get("review_identities",[])
    require(isinstance(active,list) and not set(archived)&{t["task_id"] for t in active},
        "Overlapping active and held tasks")
    checkpoint=store.current(REVIEW_KEY)
    if checkpoint is None:
        return current,0
    review=checkpoint.get("payload")
    require(checkpoint.get("task_key")==REVIEW_KEY and isinstance(review,dict),
        "Invalid independent review checkpoint")
    if review.get("target_sha")!=sha or review.get("handoff_revision")!=handoff_revision:
        return current,0
    require(review.get("state")=="INDEPENDENT_REVIEW_REQUIRED"
        and review.get("publication_authorized") is False
        and type(review.get("quality_gaps_closed")) is int and review["quality_gaps_closed"]==0,
        "Unsafe independent review")
    rows=review.get("rows")
    require(isinstance(rows,list) and len(rows)<=6,"Invalid independent review window")
    by_id={}
    for row in rows:
        require(isinstance(row,dict) and isinstance(row.get("task_id"),str)
            and row["task_id"] not in by_id,"Invalid independent review row")
        by_id[row["task_id"]]=row
    children=handoff.get("retained_child_receipts",[])
    moved=set()
    for identity in active:
        if len(archived)+len(moved)>=MAX_HOLDS:
            break
        tid=identity["task_id"]
        row=by_id.get(tid,{})
        editorial=row.get("editorial") or {}
        if (row.get("state")!="HOLD_RESEARCH_OR_EDITORIAL_REVIEW"
            or not isinstance(editorial,dict) or editorial.get("editorial_action") not in REVIEWABLE_STATES
            or editorial.get("reference_state") in {"HOLD_MISSING_DURABLE_REFERENCE","EXACT_REFERENCE_LOOKUP_REQUIRED"}):
            continue
        require(row.get("review_only") is True and all(row.get(k) is False for k in
            ("actual_answer_retested","quality_gap_closed","publication_authorized","execution_authorized","source_read_authorized")),
            "Unsafe editorial diagnosis")
        exact=current_review(completion,identity)
        if (exact is None or exact.get("record_id")!=row.get("record_id")
            or exact.get("completion_id")!=row.get("completion_id")
            or exact.get("next_action")!=row.get("next_action")
            or digest(exact)!=row.get("receipt_sha256")):
            continue
        scoped={k:identity.get(k) for k in SCOPE}
        payload={"target_sha":sha,"task_id":tid,"state":"EDITORIAL_HOLD_UNRESOLVED",
            "identity":scoped,"identity_sha256":_digest(scoped),
            "completion_id":exact["completion_id"],"record_id":exact["record_id"],
            "receipt_sha256":digest(exact),"diagnosis":editorial["editorial_action"],
            "child_receipts":[r for r in children if r.get("parent_task_id")==tid],
            "execution_authorized":False,"publication_authorized":False,"quality_gap_closed":False}
        # Recompute from the independently reviewed row, never trust a stored
        # plan as a grant. Preserve the exact recovery identity when archiving
        # the task, so movement out of the active window does not lose it.
        if editorial["editorial_action"]=="EXACT_EVIDENCE_REQUIRED":
            from hdvia_evolution_control import preview_recovery_plan
            planned=preview_recovery_plan(sha,[row])["tasks"][0].get("recovery_request")
            if planned is not None:
                payload["recovery_request"]=planned
        key=hold_key(sha,tid)
        outcome=store.append(key,payload,expected_revision=0)
        if outcome!="COMMITTED":
            observed=store.current(key)
            require(observed is not None and observed.get("revision")==1
                and observed.get("payload")==payload,"Editorial hold write not confirmed")
        moved.add(tid)
    if moved:
        handoff["editorial_hold_ids"]=sorted(set(ids)|moved)
        handoff["review_identities"]=[r for r in active if r["task_id"] not in moved]
        handoff["pending_reviews"]=[r for r in handoff.get("pending_reviews",[]) if r["task_id"] not in moved]
        handoff["retained_child_receipts"]=[r for r in children if r.get("parent_task_id") not in moved]
        handoff["unresolved_reviews"]=len(handoff["review_identities"])
    return current,len(moved)
