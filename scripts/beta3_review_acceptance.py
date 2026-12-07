"""Phase 1 acceptance policy. A review queue is not an accuracy benchmark."""
import json
from pathlib import Path
from collections import Counter

def acceptance_report(queue, approved_reviews, outcomes):
    """Count only traceable, independently approved, frozen cases.

    Review artifacts must be independently checked before invoking this
    function. Structural checks cannot establish actual reviewer independence.
    Outcomes are separate from the immutable expected answers.
    """
    cases={r["case_id"]:r for r in queue}
    if len(cases)!=len(queue):
        raise ValueError("duplicate case IDs")
    reviews={}
    for r in approved_reviews:
        cid=r["case_id"]
        if cid not in cases or cid in reviews:
            raise ValueError("unknown or duplicate review case")
        if r.get("status")!="APPROVED" or not str(r.get("reviewer") or "").strip() or not r.get("reviewed_at"):
            raise ValueError("review not approved")
        if r.get("expected") is None or not r.get("evidence"):
            raise ValueError("missing expected answer or evidence")
        if r.get("origin")!="INDEPENDENT_REVIEW":
            raise ValueError("not an independently reviewed reference")
        reviews[cid]=r
    scored={}
    for result in outcomes:
        cid=result["case_id"]
        if cid not in reviews or cid in scored:
            raise ValueError("unknown, unreviewed or duplicate result")
        if result.get("review_revision")!=reviews[cid].get("revision") or not reviews[cid].get("revision"):
            raise ValueError("review revision mismatch")
        if result.get("outcome") not in {"PASS","FAIL","ABSTAIN","ERROR"}:
            raise ValueError("invalid outcome")
        scored[cid]=result["outcome"]
    groups={}
    for group in sorted({r["group"] for r in queue}):
        ids={cid for cid,row in cases.items() if row["group"]==group}
        approved=ids & reviews.keys()
        counts=Counter(scored[cid] for cid in approved if cid in scored)
        tested=sum(counts.values())
        groups[group]={"total":len(ids),"approved":len(approved),"tested":tested,
                       "passed":counts["PASS"],"failed":counts["FAIL"],"abstained":counts["ABSTAIN"],"errors":counts["ERROR"],
                       "not_tested":len(approved)-tested,"accuracy":round(counts["PASS"]/tested,6) if tested else None}
    return {"groups":groups,"total":len(queue),"approved":len(reviews),"tested":len(scored),
            "accuracy":round(sum(v=="PASS" for v in scored.values())/len(scored),6) if scored else None,
            "full_corpus_reviewed_and_tested":len(queue)>0 and len(scored)==len(reviews)==len(queue),
            "caution":"Approval metadata is not proof of reviewer independence. Partial sample scores must not be generalized."}
