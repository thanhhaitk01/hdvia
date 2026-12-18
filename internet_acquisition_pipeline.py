"""HDVIA 2.4.1 Internet Acquisition & Propagation contract.

This module makes the external-data lifecycle explicit:
FETCH -> NORMALIZE -> LINEAGE -> EVIDENCE -> VERIFY -> PROMOTE -> EVENT -> SYNC.
It never publishes unverified external data and records live-unavailable states.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict

VERSION = "2.4.1"

LIVE_DOMAINS = {"WEATHER", "CURRENT", "ROUTE", "SAFETY", "AIR_QUALITY", "MARINE"}
DEFAULT_TTL_MINUTES = {
    "WEATHER": 15, "CURRENT": 15, "ROUTE": 60, "SAFETY": 30,
    "AIR_QUALITY": 60, "MARINE": 60, "MEDIA": 1440, "GENERAL": 10080,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def freshness_policy(domain: str) -> Dict[str, Any]:
    d = str(domain or "GENERAL").upper()
    return {"domain": d, "ttl_minutes": DEFAULT_TTL_MINUTES.get(d, DEFAULT_TTL_MINUTES["GENERAL"]),
            "requires_live": d in LIVE_DOMAINS}


def normalize_source_result(source: str, result: Dict[str, Any], *, task: Dict[str, Any]) -> Dict[str, Any]:
    ok = bool(result.get("ok"))
    policy = freshness_policy(task.get("domain"))
    fetched_at = result.get("fetched_at")
    # The normalization instant is not evidence of when the provider data was retrieved.
    normalized_at = _now()
    return {
        "source": source,
        "status": "FETCHED" if ok else ("LIVE_UNAVAILABLE" if not result.get("disabled") else "DISABLED"),
        "ok": ok,
        "provider": result.get("provider", source),
        "status_code": result.get("status_code"),
        "latency_ms": result.get("latency_ms"),
        "fetched_at": fetched_at,
        "normalized_at": normalized_at,
        "attribution": result.get("attribution", ""),
        "error": result.get("error"),
        "error_type": result.get("error_type"),
        "data": result.get("data") if ok else None,
        "freshness_policy": policy,
        "lineage": {"source": source, "provider": result.get("provider", source), "fetched_at": fetched_at},
    }


def run(task: Dict[str, Any], collector, validation, evidence_engine, promoter, event_bus=None, sync_engine=None, *, source_limit: int = 5) -> Dict[str, Any]:
    from research_task_admission import research_stopped
    if research_stopped():
        raise RuntimeError("Research stopped before source collection")
    collected = collector.collect(task, limit=source_limit)
    normalized = [normalize_source_result(x.get("source", "UNKNOWN"), x.get("result") or {}, task=task)
                  for x in (collected.get("sources") or [])]
    live_unavailable = [x for x in normalized if x["status"] == "LIVE_UNAVAILABLE"]
    # Reference-only metadata stays outside observations and verification.
    from source_reference_catalog import discovered_publisher_references
    source_references = discovered_publisher_references(normalized)
    from source_registry import alternative_reference_plan
    from source_independence_engine import SourceIndependenceEngine
    family=SourceIndependenceEngine().family
    blocked=set(collected.get("blocked_source_families") or ())
    blocked.update(family(row["source"]) for row in normalized if row.get("status_code") in {403,429,503})
    alternative_plan=alternative_reference_plan(task,blocked_families=blocked)
    from official_authority_review import review_task
    authority_review=review_task(task)
    observations = collected.get("observations") or []
    from evidence_engine import EvidenceEngine
    policy = freshness_policy(task.get("domain"))
    eligible, rejected = EvidenceEngine.partition_task_observations(
        task, observations, requires_live=policy["requires_live"])
    validation_result = validation.validate_observations(eligible)
    evidence = evidence_engine.assess(eligible, task.get("domain", "GENERAL"))
    if rejected:
        from collections import Counter
        evidence["task_scope_rejections"] = dict(Counter(row["reason"] for row in rejected))
        if not eligible:
            evidence["evidence_grade"] = "TASK_EVIDENCE_REJECTED"
    reference_review=collected.get("reference_review") or {}
    if not observations and reference_review.get("network_reachable") is True:
        evidence = {**evidence, "status": "UNVERIFIED", "selected": None,
                    "reason": "Live reference found or searched; exact claim evidence still required."}
    elif not observations and live_unavailable and not any(row["ok"] for row in normalized):
        evidence = {**evidence, "status": "LIVE_UNAVAILABLE", "selected": None,
                    "reason": "No external source was reachable for this task."}
    # Report a single final verification verdict to downstream consumers.
    # Preserve the structural precheck for diagnostics, not as an alternate
    # authority for approving a claim.
    validation_result = {**validation_result,
                         "preliminary_status": validation_result.get("status"),
                         "status": evidence.get("status", "UNVERIFIED"),
                         "confidence": evidence.get("confidence", 0.0),
                         "selected": evidence.get("selected"),
                         "verification_stage": "EVIDENCE_ENGINE"}
    from knowledge_claims import requires_curator_review
    candidate_hold = requires_curator_review(task)
    if research_stopped():
        # Preserve observations and lineage for review, but do not begin a
        # new publication after a stop. Already committed events are separate.
        promotion = {"promoted": False, "reason": "AUTOMATION_STOPPED"}
    elif not evidence.get("selected"):
        promotion = {"promoted": False, "reason": "NO_EVIDENCE"}
    elif evidence.get("status") != "VERIFIED":
        promotion = {"promoted": False, "reason": "NOT_VERIFIED"}
    elif candidate_hold:
        promotion = {"promoted": False, "reason": "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"}
    else:
        promotion = promoter.promote(task, evidence)
    event_ids = []
    # A committed claim can survive a crash before its event is written.
    # Re-emit the exact retained revision in both storage modes. Both
    # event stores deduplicate by event identity and the sync checkpoint
    # prevents repeated downstream writes. A local retry must not silently
    # abandon a claim committed before its first (or second) event.
    retained_replay = (promotion.get("reason") == "ALREADY_CURRENT"
                       and event_bus is not None
                       and isinstance(promotion.get("record"), dict))
    emit_events = bool(promotion.get("promoted") or retained_replay)
    if emit_events and event_bus:
        e1 = event_bus.publish("KNOWLEDGE_VERIFIED", promotion["record"]); event_ids.append(e1["event_id"])
        e2 = event_bus.publish("KNOWLEDGE_UPDATED", {"knowledge_id": promotion["record"]["knowledge_id"],
                                                       "entity": promotion["record"].get("entity"), "domain": promotion["record"].get("domain"),
                                                       **{key:promotion["record"].get(key) for key in
                                                          ("entity_id","topic_id","related_entity_id","revision","publication_status")},
                                                       "propagation": ["KNOWLEDGE_GRAPH", "RAG", "JOURNEY", "MEDIA", "CONVERSATION"]})
        event_ids.append(e2["event_id"])
    sync = sync_engine.sync() if (emit_events and sync_engine) else {"ok": True, "processed": 0}
    return {
        "version": VERSION, "task": {"task_id": task.get("task_id"), "entity": task.get("entity"), "domain": task.get("domain"), "question": task.get("question")},
        "fetch": {"sources": normalized, "observations": observations, "rejected_observations": rejected, "live_unavailable": live_unavailable, "connected_source_count": sum(x["ok"] for x in normalized),
                  "source_selection":collected.get("source_selection"),
                  "skipped_sources":collected.get("skipped_sources") or []},
        "validation": validation_result, "evidence": evidence, "promotion": promotion,
        "reference_review": collected.get("reference_review"),
        "official_authority_review": authority_review,
        "source_discovery": {"references": source_references, "count": len(source_references),
                             "alternative_reference_plan":alternative_plan,
                             "additional_external_calls": 0, "publication_authorized": False},
        "events": event_ids, "sync": sync, "state": ("CANDIDATE_REVIEW" if promotion.get("reason") == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW" else evidence.get("status", "CANDIDATE")),
        "policy": policy,
    }
