"""Process 28 exact held-recovery preflight, called by independent QA.

A bounded advisory output, not an executor. No HTTP, DB writes, AI calls,
publication, permission changes or attempt reservation. The caller owns
the existing catalog lock and saves this result in its review checkpoint.
"""
from qa.evolution_safety import recovery_key, require, sha as valid_sha
from qa.unified_review_feedback import current_review, digest

ALTERNATES=("wikidata","wikivoyage")
FLAGS={"execution_authorized":False,"source_read_authorized":False,
       "publication_authorized":False,"quality_gap_closed":False,
       "production_write":False}

def prepare_held_recovery(holds, rows, completion, *, sha):
    require(valid_sha(sha),"Invalid recovery revision")
    require(isinstance(holds,dict) and len(holds)<=512 and isinstance(rows,list)
            and len(rows)<=6,"Invalid review window")
    # Only the existing rotating held slot, never the entire archive.
    selected=[r for r in rows if isinstance(r,dict) and r.get("task_id") in holds]
    require(len(selected)<=1,"Held review budget exceeded")
    output=[]
    for row in selected:
        held=holds[row["task_id"]]
        request=held.get("recovery_request")
        result={"task_id":row["task_id"],"state":"HOLD_NO_EXACT_RECOVERY_REQUEST",
                "source_candidates":[],"attempt_history_verified":False,**FLAGS}
        if request is not None:
            require(request.get("target_sha")==sha and
                    request.get("recovery_key")==recovery_key(request) and
                    all(request.get(k)==held.get(k) for k in
                        ("task_id","completion_id","record_id","receipt_sha256")),
                    "Invalid archived recovery scope")
            result["recovery_key"]=request["recovery_key"]
            fields=("task_id","completion_id","record_id","receipt_sha256")
            fresh=all(row.get(k)==request[k] for k in fields)
            if (not fresh or row.get("state")!="HOLD_RESEARCH_OR_EDITORIAL_REVIEW"
                    or row.get("next_action")!="REVIEW_MISSING_EVIDENCE"):
                result["state"]="HOLD_RECONCILE_CURRENT_REVIEW"
            else:
                # Re-read the exact completion even after independent review.
                exact=current_review(completion,held["identity"])
                if (exact is None or digest(exact)!=request["receipt_sha256"]
                        or exact.get("next_action")!="REVIEW_MISSING_EVIDENCE"):
                    result["state"]="HOLD_RECONCILE_CURRENT_COMPLETION"
                else:
                    from hdvia_evolution_control import preview_recovery_plan
                    current=preview_recovery_plan(sha,[row])["tasks"][0].get("recovery_request")
                    if current!=request:
                        result["state"]="HOLD_RECONCILE_RECOVERY_PLAN"
                    elif request["request_kind"]!="PLAN_ALTERNATE_SOURCE_DISCOVERY":
                        result["state"]="HOLD_SCOPED_EVIDENCE_REVIEW"
                    else:
                        from source_registry import free_reference_access,source_keys_for
                        domain=held["identity"].get("domain")
                        require(domain in {"GENERAL","HISTORY","CULTURE","TOURISM","FOOD"},
                                "Invalid reference domain")
                        allowed=source_keys_for("HISTORY" if domain=="GENERAL" else domain)
                        result["source_candidates"]=[s for s in ALTERNATES if s in allowed and
                            free_reference_access(s)=="FREE_REFERENCE_CANDIDATE"]
                        # Wikimedia alternatives are leads, not independent
                        # corroboration. No automatic source choice or retry.
                        result["state"]=("HOLD_TRUSTED_ATTEMPT_HISTORY_AND_LEASE_REQUIRED"
                            if result["source_candidates"] else "HOLD_NO_APPROVED_ALTERNATE")
                        result["independent_evidence_confirmed"]=False
        output.append(result)
    return {"target_sha":sha,"mode":"HELD_RECOVERY_PREFLIGHT_ONLY",
            "reviewed":len(output),"rows":output,"external_ai_calls":0,
            "executed_retries":0,"quality_gaps_closed":0,**FLAGS}
