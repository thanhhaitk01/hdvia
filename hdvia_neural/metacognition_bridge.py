"""Read-only connection to the existing HDVIA IAI typed-evidence review.

A human/independent reviewer must explicitly supply the permissions, source
families and outcome in review. Traceability alone never supplies approval.
This adapter does not fetch, retain raw questions, dispatch or modify answers.
"""
from cognitive_evidence_bridge import typed_review
from . import metacognition as m
from . import metacognition_cpu as cpu


def shadow(result, question, base, candidates, review, existing_evaluation):
    if not isinstance(result, dict) or not isinstance(review, dict):
        raise ValueError("Expected a structured QA receipt")
    # Bound inputs before calling the existing typed reviewer.
    evidence = result.get("knowledge_evidence") or []
    cognition = result.get("cognition") or {}
    coverage = cognition.get("coverage") or [] if isinstance(cognition, dict) else []
    if not isinstance(evidence, list) or not isinstance(coverage, list) or len(evidence) > 128 or len(coverage) > 128:
        raise ValueError("Oversized or malformed shadow receipt")
    typed = typed_review(result)
    matrix = typed.get("matrix", [])
    families = review.get("source_families", {})
    if not isinstance(families, dict):
        raise ValueError("Invalid reviewed source-family metadata")
    dynamic = review.get("dynamic") is not False  # Missing means freshness is required.
    fresh = review.get("fresh") is True
    passed = review.get("passed") is True
    claims = []
    for row in matrix:
        state = row.get("state")
        k = f"{row['entity_id']}|{row['topic_id']}"
        count = families.get(k, 0)
        if type(count) is not int or not 0 <= count <= 100:
            raise ValueError("Invalid reviewed family count")
        # Duplicate URLs, claims, and traceability cannot create independence.
        status = ("CONFLICT" if state == "CONFLICT" else "SUPPORTED"
                  if state == "TRACEABLE" and passed and count > 0 else "MISSING")
        claims.append(m.Claim(status, count, dynamic, fresh))
    if result.get("conflicts") or result.get("conflict_count"):
        if len(claims) >= 128:
            raise ValueError("Oversized conflict receipt")
        claims.append(m.Claim("CONFLICT", 0, dynamic, fresh))
    if not claims or typed["status"] != "TRACEABLE_SCOPE" or not passed:
        if len(claims) >= 128:
            raise ValueError("Oversized incomplete receipt")
        claims.append(m.Claim("MISSING", 0, dynamic, fresh))
    obs = m.Observation(question, tuple(claims),
                        scope_ok=review.get("scope_ok") is True
                        and not typed.get("identity_scope_unresolved")
                        and not typed.get("time_scope_unresolved"),
                        retrieval_ok=review.get("retrieval_ok") is True,
                        rights_ok=review.get("rights_ok") is True)
    decision = cpu.recommend(base, candidates, obs)
    return {
        "mode": "OFFLINE_SHADOW_ONLY", "typed_status": typed["status"],
        "existing_evaluation": existing_evaluation, "decision": decision,
        "publication_authorized": False, "dispatch_authorized": False,
        "acceptance_credit": False, "provider_calls": 0, "warehouse_writes": 0,
    }
