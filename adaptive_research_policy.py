"""Bounded, advisory strategy selection; never grants source or publication rights."""


def source_families(*groups):
    result = []
    for group in groups:
        if not isinstance(group, (list, tuple)):
            continue
        for item in group[:32]:
            if isinstance(item, str) and 0 < len(item) <= 96:
                key = item.strip().lower()
                if key and key not in result:
                    result.append(key)
                if len(result) >= 16:
                    return result
    return result


def failed_source_families(sources):
    """Derive advisory history only from attempted, registered sources."""
    from source_independence_engine import SourceIndependenceEngine

    family_for = SourceIndependenceEngine().automatic_family
    failed = [family_for(row.get("source")) for row in sources
              if row.get("status") in {"LIVE_UNAVAILABLE", "DISABLED"}]
    return source_families(failed)


def order_sources(task, sources, family_for):
    """Reorder only existing registry candidates; supervised lanes stay unchanged."""
    candidates = list(sources)
    seen = set(source_families(task.get("adaptive_failed_families"), task.get("adaptive_seen_families")))
    if not seen or task.get("review_lane") or task.get("catalog_reference_review"):
        return candidates
    def priority(source):
        family = family_for(source)
        return 0 if family and family not in seen else 1
    return sorted(candidates, key=priority)


def next_action(status, followups):
    if status == "VERIFIED":
        return "CHECK_PUBLICATION_AND_CONSUMPTION"
    if status == "CANDIDATE_REVIEW":
        return "CURATOR_REVIEW"
    if followups:
        return "TRY_DIFFERENT_METHOD"
    if status == "LIVE_UNAVAILABLE":
        return "DEFER_SOURCE_UNAVAILABLE"
    return "ESCALATE_UNRESOLVED"
