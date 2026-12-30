"""Read-only answer quality signals; no model, network, persistence or fact promotion.

The seven rubric weights specify a future independent evaluation, not a score.
A structural review cannot determine truth, semantic relevance or naturalness.
"""
from __future__ import annotations
from collections import defaultdict
from knowledge_claims import public_source_url

VERSION = "deep-review-v1"
RUBRIC = (("accuracy",30),("intent",20),("depth",15),("evidence",15),
          ("practical_value",10),("expression",5),("freshness",5))
# Deliberately conservative mapping: a supported facet is not evidence for
# a neighbouring subject, and a single facet cannot cover an entire overview.
PARENT_DIMENSION = {
    "topic:01":"geography", "topic:09":"history", "topic:11":"history",
    "topic:12":"history", "topic:13":"history", "topic:14":"admin",
    "topic:15":"people", "topic:17":"people", "topic:18":"culture",
    "topic:19":"festival", "topic:20":"religion", "topic:25":"culture", "topic:26":"food",
    "topic:27":"architecture", "topic:28":"economy", "topic:31":"people",
}

def rows(value):
    return value if isinstance(value, list) else []

def mapped_typed_coverage(typed, result, requested, subjects, *, subject_scopes=()):
    """Return traceable requested dimensions only when every mapped row passes.

    Never use reference candidates, names alone, or generic sources. If the
    typed matrix lacks a requested subject, do not treat that dimension as covered.
    """
    actual = defaultdict(set)
    for entry in rows(result.get("subjects")) + rows(result.get("places")):
        if isinstance(entry, dict):
            eid, name = entry.get("entity_id"), entry.get("name")
            if isinstance(eid, str) and isinstance(name, str):
                actual[eid].add(name.strip())
    grouped = defaultdict(list)
    for row in typed.get("matrix", []):
        dim = PARENT_DIMENSION.get(row["topic_id"].split("/", 1)[0])
        if dim:
            grouped[dim].append(row)
    supported = []
    for dim in requested:
        group = grouped.get(dim, [])
        if not group or not all(x["state"] == "TRACEABLE" for x in group):
            continue
        names = set().union(*(actual.get(x["entity_id"], set()) for x in group))
        ids={x["entity_id"] for x in group}
        if (set(subjects).issubset(names)
                and all(eid is None or (eid in ids and name in actual.get(eid,set()))
                        for name,eid in subject_scopes)):
            supported.append(dim)
    return supported

def quality_review(audit, typed, result):
    """Describe structural signals and a bounded next step, not a truth score."""
    evidence = rows(result.get("knowledge_evidence"))
    traceable = [e for e in evidence if isinstance(e, dict)
                 and not e.get("background_only") and not e.get("regional_context_only")
                 and e.get("status") == "VERIFIED"
                 and isinstance(e.get("fact"), str) and e["fact"].strip()
                 and any(public_source_url(u) for u in rows(e.get("source_urls")))]
    conflicts = sum(row["state"] == "CONFLICT" for row in typed.get("matrix", []))
    data_status = str(result.get("data_status") or "").upper()
    incomplete = (audit["status"] != "COVERAGE_PRESENT"
                  or typed["status"] == "NEEDS_REVIEW"
                  or data_status in {"PARTIAL","REFERENCE","ESTIMATE","CONFLICT","STALE","ERROR","UNAVAILABLE"})
    delivery = audit.get("guide_delivery")
    # A structurally sound draft still requires independent editorial review.
    delivery_gap = (isinstance(delivery, dict) and delivery.get("state") == "DELIVERY_REVIEW_REQUIRED"
                    or "script" in audit.get("editorial_only_dimensions", []))
    scope_gap=bool(audit.get("identity_scope_unresolved") or typed.get("identity_scope_unresolved")
                   or audit["missing_subject_count"] or audit["unmapped_intent_count"]
                   or audit.get("focus_mismatch"))
    if conflicts or data_status == "CONFLICT":
        action = "RESOLVE_CONFLICT"
    elif scope_gap:
        action = "REVIEW_SCOPE"
    elif delivery_gap:
        action = "REVIEW_GUIDE_DELIVERY"
    elif incomplete:
        action = "RETRIEVE_MISSING_EVIDENCE"
    else:
        action = "INDEPENDENT_QUALITY_REVIEW"
    # Preserve independent review obligations even when one primary action
    # has priority. A delivery issue does not cancel missing source review.
    actions = [action]
    if scope_gap and "REVIEW_SCOPE" not in actions:
        actions.append("REVIEW_SCOPE")
    if delivery_gap and "REVIEW_GUIDE_DELIVERY" not in actions:
        actions.append("REVIEW_GUIDE_DELIVERY")
    # An independently missing typed scope is still a review obligation
    # when another scope conflicts. Do not convert a conflicting row into
    # a research task, or bypass the research brain's exact-identity gate.
    independent_missing=any(row["state"] in {"MISSING","PARTIAL_TRACEABLE","SOURCE_UNCONFIRMED"}
                            for row in typed.get("matrix", []))
    if (audit.get("evidence_review_required_before_delivery")
            and "RETRIEVE_MISSING_EVIDENCE" not in actions
            and (action not in {"RESOLVE_CONFLICT","REVIEW_SCOPE"}
                 or (independent_missing and not scope_gap))):
        actions.append("RETRIEVE_MISSING_EVIDENCE")
    signals = {
        "accuracy":"NOT_ASSESSED", "intent":"NEEDS_REVIEW" if scope_gap else "SCOPE_CHECK_ONLY",
        "depth":"NEEDS_REVIEW" if incomplete else "NOT_ASSESSED",
        "evidence":"SOURCE_LINKS_PRESENT" if traceable else "SOURCE_LINKS_UNCONFIRMED",
        "practical_value":"NOT_ASSESSED", "expression":"NEEDS_REVIEW" if delivery_gap else "NOT_ASSESSED",
        "freshness":"NOT_ASSESSED",
    }
    return {"version": VERSION, "criteria": [{"key":k,"weight":w,"signal":signals[k]} for k,w in RUBRIC],
            "score":None, "verified_truth":False,"independent_evaluation_required":True,
            "next_action":action,"review_actions":actions,
            "source_linked_fact_count":len(traceable),
            "publication_authorized":False}
