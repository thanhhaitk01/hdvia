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
    from research_brain import claim_qualifiers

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
    # Report exact adapter capability separately from independent publisher
    # references. No source listed here has been granted read permission.
    article_adapters=[]
    if task.get("required_claim_scopes") and not claim_qualifiers(task):
        from scoped_article_research import adapter_candidates
        from research_brain import requested_claim_scopes
        domain=task.get("domain")
        if domain=="ECONOMY" and all(s["topic_id"]=="topic:25" for s in requested_claim_scopes(task)):
            domain="CULTURE"
        article_adapters=adapter_candidates(task,domain)
    from official_document_adapter import capabilities
    return {
        "schema": SCHEMA, "release": RELEASE,
        "official_fixture_adapter_candidates":capabilities(task),
        "scoped_article_adapter_candidates":article_adapters,
        "independent_scoped_document_adapters":0,
        "independent_scoped_document_state":"HOLD_EXACT_PUBLISHER_ACCESS_AND_ADAPTER_REVIEW",
        "scope": {k: task[k] for k in ("entity_id", "domain", "topic_id", "related_entity_id",
                                       "required_claim_scopes") if task.get(k) is not None},
        "claim_qualifiers":claim_qualifiers(task),
        "lifecycle": lifecycle["kind"],
        "lane": "SPECIALIZED_EXISTING_CONTRACT" if specialized else "ORDINARY",
        "state": "HELD" if held else "PLAN_ONLY",
        "ordinary_connector_candidates": ordered,
        "registered_candidate_families": families,
        "unconnected_or_policy_held_count": len(skipped),
        "reference_candidate_total": plan.get("reference_candidate_total", 0),
        "scoped_reference_candidate_total": plan.get("scoped_candidate_total", 0),
        "reference_priority": "AUTHORITY_AND_SCOPE_REVIEW_BEFORE_ACCESS",
        "discovery_required": specialized or len(families) < 2,
        "execution_authorized": False, "publication_authorized": False,
        "claim_verified": False, "external_calls": 0,
    }


def _historical_document_leads(entity_id, domain):
    """Scope only the nested documents, never a library or directory URL.

    A successor province may need an older source reviewed. The document
    remains about the named historical territory, not its modern successor.
    """
    from historical_province_references import reference_leads

    for area in reference_leads(entity_id, domain):
        name = area.get("historical_name")
        if (not isinstance(name, str) or not name
                or entity_id not in (area.get("historical_scope_id"), area.get("successor_entity_id"))
                or area.get("discovery_preapproved") is not True
                or area.get("automatic_collection") is not False
                or area.get("publication_authorized") is not False):
            continue
        for doc in area.get("document_leads", []):
            if (isinstance(doc, dict) and doc.get("status") == "DOCUMENT_REFERENCE_ONLY"
                    and doc.get("publication_authorized") is False
                    and isinstance(doc.get("scope_names"), list) and name in doc["scope_names"]):
                yield doc


def scoped_review_candidates(task):
    """Rebuild exact-scope reference leads from repository catalogues.

    Never take URLs, family labels or permissions from the caller's advisory
    payload. A query-bearing locator reduced to a directory is NOT an exact
    document. Discovery metadata remains held; nothing is fetched.
    """
    from source_registry import (normalize_domain, local_heritage_reference_leads,
                                 national_provincial_reference_leads,
                                 service_reference_leads)
    from official_source_discovery import reference_leads as discovered
    from source_reference_catalog import reference_locator, _add

    domain = normalize_domain(task.get("domain"))
    entity_id = task.get("entity_id")
    if not isinstance(entity_id, str) or not entity_id:
        return []
    rows = {}
    for leads in (local_heritage_reference_leads(entity_id, domain),
                  national_provincial_reference_leads(entity_id, domain),
                  service_reference_leads(entity_id, domain),
                  discovered(entity_id, domain), _historical_document_leads(entity_id, domain)):
        for lead in leads:
            raw = lead.get("url") or lead.get("locator")
            parsed = reference_locator(raw)
            if parsed is None or parsed[2] or not parsed[0].startswith("https://"):
                continue
            _add(rows, parsed[0], "SCOPED_CATALOGUE_LEAD", "")
    return sorted(rows.values(), key=lambda row: row["reference_id"])


def order_reference_reviews(rows, eligible, *, wanted=(), scoped=(), reviews=None):
    """Fair bounded review ordering; NOT source credibility or access rights.

    Prioritize exact catalogue scope, then domain-relevant institutional
    references, then other relevant references and finally background work.
    Within each tier take one lead per publisher family before a second.
    Unknown publishers group by host only for scheduling, not verification.
    """
    from source_registry import SOURCES
    from source_independence_engine import SourceIndependenceEngine
    from adaptive_research_policy import order_sources

    wanted, scoped = set(wanted), set(scoped)
    reviews = reviews or {}
    engine = SourceIndependenceEngine()

    def registered(row):
        hints = row.get("registry_hints")
        if not isinstance(hints, list):
            return []
        return sorted(key for key in hints if isinstance(key, str) and key in SOURCES)

    def family(rid):
        row = rows[rid]
        keys = registered(row)
        families = {engine.family(k) for k in keys}
        if len(families) == 1:
            return next(iter(families))
        # Policy family hints are for scheduling only, never claim independence.
        hint = reviews.get(rid, {}).get("source_family_hint")
        return str(hint or row.get("host") or rid).lower()

    def tier(rid):
        if rid in scoped:
            return 0
        if rid in wanted and any(SOURCES[k].get("kind") == "OFFICIAL_PUBLIC_REFERENCE"
                                 for k in registered(rows[rid])):
            return 1
        return 2 if rid in wanted else 3

    result = []
    for priority in range(4):
        group = [rid for rid in eligible if tier(rid) == priority]
        group.sort(key=lambda rid: (
            reviews.get(rid, {}).get("classification") != "OPEN_DATA_IMPORT_CANDIDATE", rid))
        result.extend(order_sources({}, group, family))
    return result
