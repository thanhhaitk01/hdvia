"""Source-to-research scheduling boundary for release 1.0.0.

Advice is not a grant, license review, verified claim or publication decision.
Registry, specialized collectors and downstream ledgers remain authoritative.
No network or storage here.
"""
from __future__ import annotations

SCHEMA = "HDVIA_SOURCE_INTAKE_V1"
RELEASE = "1.0.0"


def route_candidates(task, *, can_collect):
    """Shared ordinary-source routing; refresh policy and preserve allowlists."""
    from source_registry import SOURCES, allowed_for_auto, source_keys_for
    from source_independence_engine import SourceIndependenceEngine
    from adaptive_research_policy import order_sources

    domain = str(task.get("domain") or "GENERAL").upper()
    restricted = task.get("review_lane") is True or "review_source_allowlist" in task
    allowed = task.get("review_source_allowlist")
    allowlist = (set(allowed) if isinstance(allowed, list)
                 and all(isinstance(s, str) for s in allowed) else set()) if restricted else None
    eligible, skipped = [], []
    for source in dict.fromkeys(source_keys_for(domain, configured_only=False)):
        if allowlist is not None and source not in allowlist:
            continue
        if source not in SOURCES or not allowed_for_auto(source):
            skipped.append({"source": source, "reason": "SOURCE_POLICY_HOLD"})
        elif not can_collect(source):
            skipped.append({"source": source, "reason": "NO_CONNECTOR"})
        else:
            eligible.append(source)
    engine = SourceIndependenceEngine()
    ordered = order_sources(task, eligible, engine.automatic_family)
    if task.get("qa_diverse_reference_selection") is True and allowlist is not None:
        ordered = [s for s in dict.fromkeys(allowed or []) if s in eligible]
    return ordered, skipped


def intake_advice(task):
    """Describe demand and candidates, without promising execution.

    Specialized lanes retain their own contracts; reference pointers are
    not executable connectors. Do not persist caller-supplied authority.
    """
    from universal_connector_manager import UniversalConnectorManager
    from source_independence_engine import SourceIndependenceEngine
    from knowledge_lifecycle_policy import classify

    specialized = any(task.get(k) is not None for k in (
        "required_claim_scopes", "integrated_review_case",
        "research_alternate_source", "research_reference_review"))
    held = (task.get("review_only") is True or task.get("execution_authorized") is False
            or task.get("source_read_authorized") is False)
    plan = task.get("alternative_reference_plan") or {}
    if specialized:
        ordered, skipped = [], []
    else:
        ordered, skipped = route_candidates(task, can_collect=UniversalConnectorManager.CONNECTED.__contains__)
    engine = SourceIndependenceEngine()
    families = list(dict.fromkeys(f for s in ordered if (f := engine.automatic_family(s))))
    lifecycle = classify(task.get("domain"), task.get("question"))
    return {
        "schema": SCHEMA, "release": RELEASE,
        "scope": {k: task[k] for k in ("entity_id", "domain", "topic_id", "related_entity_id",
                                       "required_claim_scopes") if task.get(k) is not None},
        "lifecycle": lifecycle["kind"],
        "lane": "SPECIALIZED_EXISTING_CONTRACT" if specialized else "ORDINARY",
        "state": "HELD" if held else "PLAN_ONLY",
        "ordinary_connector_candidates": ordered,
        "registered_candidate_families": families,
        "unconnected_or_policy_held_count": len(skipped),
        "reference_candidate_total": plan.get("reference_candidate_total", 0),
        "scoped_reference_candidate_total": plan.get("scoped_candidate_total", 0),
        "reference_priority": "AUTHORITY_AND_SCOPE_REVIEW_BEFORE_ACCESS",
        "discovery_required": len(families) < 2 and not specialized,
        "execution_authorized": False, "publication_authorized": False,
        "claim_verified": False, "external_calls": 0,
    }
