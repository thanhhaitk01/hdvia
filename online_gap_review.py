"""Review fixed-catalog gaps in memory. Only bounded counters leave the request."""

from learning_priority_engine import LearningPriorityEngine
from selfqa_research_queue import STABLE_DOMAINS, retained_review

CAP = 3  # per 20-case page; no second answer, provider call, or ledger write
OUTCOMES = ("identity_hold", "no_pointer", "scope_pointer", "domain_lead")
FIELDS = ("other_stable", "eligible", "merged", "deferred", "reviewed") + OUTCOMES


def empty():
    return dict.fromkeys(FIELDS, 0)


def valid(counts, details, pages=1):
    if (type(counts) is not dict or set(counts) != set(FIELDS)
            or any(type(v) is not int or v < 0 for v in counts.values())):
        return False
    return (counts["other_stable"] + counts["eligible"] ==
            details["stable_total"] - details["stable_passed"]
            and counts["eligible"] == counts["merged"] + counts["deferred"] + counts["reviewed"]
            and counts["reviewed"] == sum(counts[k] for k in OUTCOMES)
            and counts["reviewed"] <= pages * CAP
            and (pages != 1 or counts["reviewed"] == min(CAP, counts["eligible"] - counts["merged"])))


def _candidate(subject, question, domain, decision):
    from research_brain import requested_claim_scopes

    feedback = decision.get("quality_feedback") or {}
    routes = feedback.get("repair_routes") or []
    if ("EVIDENCE_AND_SCOPE_REVIEW" not in routes
            or set(routes).intersection({"RETRIEVAL_RUNTIME_REPAIR", "ANSWER_EXECUTION_REPAIR",
                                         "INTENT_OR_IDENTITY_REVIEW"})):
        return None
    task = dict(entity=subject, question=question, domain=domain, review_only=True,
                execution_authorized=False, source_read_authorized=False, publication_authorized=False)
    missing = feedback.get("missing_scopes", [])
    if not isinstance(missing, list) or len(missing) > 16:
        return None
    if missing:
        # Never broaden malformed or mixed-identity scopes to a domain lookup.
        if not all(isinstance(r, dict) for r in missing):
            return None
        task["entity_id"] = missing[0].get("entity_id")
        task["required_claim_scopes"] = [
            {"entity_id": r.get("entity_id"), "topic_id": r.get("topic_id")} for r in missing]
        try:
            task["required_claim_scopes"] = requested_claim_scopes(task)
        except ValueError:
            return None
    elif domain not in STABLE_DOMAINS:
        return None
    return task


def _matches_pointer(task, lead, claims):
    from knowledge_claims import claim_source_urls

    row = claims.get(lead.get("claim_id"))
    if not row or not lead.get("topic_id") or lead["topic_id"] != row.get("topic_id"):
        return False
    if "required_claim_scopes" in task and {
            "entity_id": row.get("entity_id"), "topic_id": row["topic_id"]
    } not in task["required_claim_scopes"]:
        return False
    return bool(lead.get("source_urls")) and lead["source_urls"] == claim_source_urls(row)


def review_priorities(failures, claims, *, admitted):
    """Rank recurring exact scopes before domain leads, without promoting a pointer."""
    groups, counts = {}, empty()
    for subject, question, domain, decision in failures:
        if decision["ok"] is not False or decision["evidence_layer"] != "STABLE_KNOWLEDGE":
            continue
        task = _candidate(subject, question, domain, decision)
        if not task:
            counts["other_stable"] += 1
            continue
        counts["eligible"] += 1
        topics = tuple(s["topic_id"] for s in task.get("required_claim_scopes", []))
        key = subject, domain, task.get("entity_id"), topics
        if key in groups:
            counts["merged"] += 1
        entry = groups.setdefault(key, dict(task=task, repeats=0))
        entry["repeats"] += 1
    # Only diagnostic recurrence is scored. This is not user demand or confidence.
    for entry in groups.values():
        entry["gap_severity"] = (int("required_claim_scopes" in entry["task"])
                                 + entry["repeats"] / len(failures)) / 2
    ranked = LearningPriorityEngine().rank(groups.values())
    counts["deferred"] = max(0, len(ranked) - CAP)
    for entry in ranked[:CAP]:
        if not admitted():
            return None
        task = entry["task"]
        state, leads = retained_review(task)
        counts["reviewed"] += 1
        if state == "HOLD_IDENTITY_REVIEW":
            counts["identity_hold"] += 1
            continue
        # Do not credit packaged or legacy references outside the frozen reader.
        if state != "REVIEW_RETAINED_SCOPE" or not any(
                _matches_pointer(task, p, claims) for p in leads):
            counts["no_pointer"] += 1
        elif "required_claim_scopes" in task:
            counts["scope_pointer"] += 1  # at least one facet; never a complete answer
        else:
            counts["domain_lead"] += 1
    return counts
