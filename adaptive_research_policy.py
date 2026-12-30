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
    """Try each eligible, non-failed publisher before reusing any of them.

    Apply diversity on the first ordinary attempt as well as recovery. Keep
    within-family ranking; unknown lineages never count as new publishers.
    Supervised source contracts are unchanged. This is scheduling, not access
    permission or evidence of independence of an individual document.
    """
    candidates = list(sources)
    if task.get("review_lane") or task.get("catalog_reference_review"):
        return candidates
    seen = set(source_families(task.get("adaptive_failed_families"), task.get("adaptive_seen_families")))
    failed = set(source_families(task.get("adaptive_failed_families")))
    groups={}
    unknown=[]
    for source in candidates:
        family=family_for(source)
        if family:
            groups.setdefault(family,[]).append(source)
        else:
            unknown.append(source)
    # Unseen publishers lead each round. A previous successful attempt
    # must not put a publisher behind every sibling of a new provider.
    healthy = [k for k in groups if k not in seen]
    healthy.extend(k for k in groups if k in seen and k not in failed)
    ordered=[]
    for bucket in (healthy, [k for k in groups if k in failed]):
        for index in range(max((len(groups[k]) for k in bucket),default=0)):
            ordered.extend(groups[k][index] for k in bucket if index<len(groups[k]))
    return ordered+unknown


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
