"""HDVIA Knowledge Gap Engine.

Detects unanswered, low-confidence, stale, or uncovered knowledge areas and
turns them into bounded research tasks. It does not publish facts.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
import hashlib
import math


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def _ratio(value):
    """Accept numeric legacy scores without treating booleans or NaN as scores."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and 0 <= number <= 1 else None


def _has_source_lead(sources):
    """Check presence only; a lead is not verified claim evidence."""
    if isinstance(sources, str):
        return bool(sources.strip())
    if isinstance(sources, dict):
        return False
    try:
        rows = iter(sources or ())
    except TypeError:
        return False
    return any((isinstance(row, str) and bool(row.strip())) or
               (isinstance(row, dict) and any(isinstance(row.get(k), str) and row[k].strip()
                                              for k in ("url", "source_url", "source")))
               for row in rows)


@dataclass
class KnowledgeGap:
    id: str
    question: str
    place: str = ""
    domain: str = "GENERAL"
    reason: str = ""
    severity: float = 0.5
    required_freshness_hours: float = 168.0
    detected_at: str = ""


class KnowledgeGapEngine:
    VERSION = "1.0"

    def detect(self, question: str, *, answer: str = "", confidence: float | None = None,
               place: str = "", domain: str = "GENERAL", sources: Iterable[str] = (),
               stale: bool = False, coverage: float | None = None,
               data_status: str | None = None, scope_incomplete: bool = False) -> Dict[str, Any]:
        reasons: List[str] = []
        q = str(question or "").strip()
        a = str(answer or "").strip()
        if not q:
            return {"ok": False, "gaps": []}
        if not a or len(a) < 12:
            reasons.append("UNANSWERED_OR_THIN")
        confidence_label = str(confidence or "").strip().upper()
        confidence_ratio = _ratio(confidence)
        if confidence_label == "LOW" or (confidence_ratio is not None and confidence_ratio < 0.65):
            reasons.append("LOW_CONFIDENCE")
        elif confidence is not None and confidence_ratio is None and confidence_label not in {"MEDIUM", "HIGH"}:
            reasons.append("UNRECOGNIZED_CONFIDENCE")
        if stale:
            reasons.append("STALE")
        coverage_ratio = _ratio(coverage)
        if coverage_ratio is not None and coverage_ratio < 0.70:
            reasons.append("LOW_COVERAGE")
        if str(data_status or "").strip().upper() in {"UNKNOWN", "PARTIAL", "REFERENCE", "CANDIDATE", "UNVERIFIED", "CONFLICT", "ERROR", "UNAVAILABLE", "ESTIMATE", "STALE", "REVOKED", "EXPIRED"}:
            reasons.append("INCOMPLETE_OR_UNVERIFIED_ANSWER")
        if scope_incomplete:
            reasons.append("MISSING_REQUESTED_SCOPE")
        if not _has_source_lead(sources):
            reasons.append("NO_SOURCE")
        # Time-sensitive travel signals deserve a tighter refresh window.
        from reasoning_engine import has_temporal_signal
        temporal = has_temporal_signal(q)
        if temporal and not reasons:
            reasons.append("TIME_SENSITIVE_RESEARCH")
        if not reasons:
            return {"ok": True, "gaps": []}
        severity = min(1.0, 0.35 + 0.12 * len(reasons) + (0.15 if temporal else 0.0))
        gap = KnowledgeGap(
            id=_id("|".join([q, place, domain])), question=q, place=place, domain=domain,
            reason=";".join(reasons), severity=round(severity, 3),
            required_freshness_hours=24.0 if temporal else 168.0, detected_at=now())
        return {"ok": True, "gaps": [asdict(gap)], "count": 1}

    def from_record(self, record: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not isinstance(record, dict):
            return []
        cognition = record.get("cognition")
        incomplete = record.get("scope_incomplete") is True or bool(record.get("answer_scope_gaps")) or (
            isinstance(cognition, dict) and cognition.get("complete") is False)
        # A typed answer may claim completeness while its evidence is missing,
        # rejected or scoped to the wrong entity. Recompute the local audit
        # rather than trusting a caller-supplied quality score or advisory.
        if isinstance(cognition, dict) and cognition.get("coverage"):
            from cognitive_evidence_bridge import typed_review
            incomplete = incomplete or typed_review(record)["status"] == "NEEDS_REVIEW"
        # Only recompute operational scope for records already supplied to this
        # worker. No chat-history collection, external calls or publication.
        # Do not trust stored audit flags as proof of coverage or a gap.
        question = record.get("question") or record.get("query")
        intent = record.get("intent") or record.get("domain")
        contract = record.get("query_contract")
        dimensions = contract.get("requested_dimensions") if isinstance(contract, dict) else []
        operational = {"weather", "route", "distance", "itinerary", "risk", "plan_b"}
        requested = [intent] + (dimensions if isinstance(dimensions, list) else [])
        if isinstance(question, str) and any(isinstance(x, str) and x.strip().lower() in operational for x in requested):
            from cognitive_control import plan, review
            baseline = plan(question, intent, dimensions, record.get("places"))
            # Recompute scenario coverage from the already supplied record.
            # Never accept stored diagnostic flags as evidence; no additional
            # history collection, external calls or publication occurs here.
            scenario = set(baseline.get("scenario_requirements", []))
            day_scoped = bool(baseline["day_refs"] and operational.intersection(baseline["requested"]))
            if day_scoped or scenario:
                audit = review(baseline, record)
                missing = set(audit["coverage_unknown"])
                incomplete = incomplete or bool(scenario.intersection(missing))
                if day_scoped:
                    incomplete = incomplete or bool(operational.intersection(missing))
        coverage = record.get("coverage")
        # Conversation responses carry a metadata dictionary rather than a
        # numeric coverage score. Do not coerce that dictionary to a float.
        if isinstance(coverage, dict):
            coverage = None
        return self.detect(
            str(record.get("question") or record.get("query") or ""),
            answer=str(record.get("answer") or ""),
            confidence=record.get("confidence"), place=str(record.get("place") or record.get("entity") or ""),
            domain=str(record.get("domain") or record.get("intent") or "GENERAL"), sources=record.get("sources") or (),
            stale=bool(record.get("stale")), coverage=coverage,
            data_status=record.get("data_status"), scope_incomplete=incomplete,
        ).get("gaps", [])
