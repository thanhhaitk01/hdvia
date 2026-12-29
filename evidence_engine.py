"""HDVIA evidence fusion with source-family independence and comparable claims."""
from __future__ import annotations
from collections import defaultdict
import math
from typing import Any, Dict, Iterable
from knowledge_integrity import record_bytes
from source_independence_engine import SourceIndependenceEngine
from verification_policy_engine import VerificationPolicyEngine


class EvidenceEngine:
    VERSION = "2.4.2.5"

    def __init__(self):
        self.independence = SourceIndependenceEngine()
        self.policy = VerificationPolicyEngine()

    @staticmethod
    def _reference_only(row):
        value=row.get("value")
        return any(row.get(key) is flag for key,flag in (
            ("reference_only",True),("claim_verified",False),
            ("publication_authorized",False))) or (isinstance(value,dict)
            and value.get("reference_only") is True)

    @classmethod
    def held_for_review(cls, row):
        """Honor explicit source or curator holds before scoring agreement."""
        return (cls._reference_only(row) or row.get("review_only") is True
                or row.get("status") not in (None, "VERIFIED")
                or row.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION"))

    @staticmethod
    def observation_value(row):
        value = row.get("value")
        return row.get("answer") if value is None else value

    @classmethod
    def usable_observation(cls, row):
        if not isinstance(row, dict) or not isinstance(row.get("source"), str) or not row["source"].strip():
            return False
        value = cls.observation_value(row)
        return value is not None and bool(str(value).strip())

    @classmethod
    def _comparable_value(cls, row):
        raw = cls.observation_value(row)
        claim = row.get("claim_value") if row.get("claim_value") is not None else raw
        if (type(claim) not in (str, int, float, bool) or
                (type(claim) is float and not math.isfinite(claim))):
            return None
        normalized = cls._norm(claim)
        if not normalized:
            return None
        if isinstance(raw, (dict, list)):
            try:
                record_bytes({"value": raw})
            except (ValueError, TypeError, RecursionError):
                return None
        elif type(raw) not in (str, int, float, bool) or cls._norm(raw) != normalized:
            # Agreement on a normalized scalar cannot verify a different
            # underlying answer, including numeric and boolean answers.
            return None
        return normalized

    @staticmethod
    def _confidence(row):
        try:
            value=float(row.get("confidence",0) or 0)
            return max(0.0,min(1.0,value)) if math.isfinite(value) else 0.0
        except (TypeError,ValueError,OverflowError):
            return 0.0

    @classmethod
    def _claim_scope(cls, row: Dict[str, Any]):
        """Separate explicit identities, facets and periods; no name-only joins."""
        claim = cls._norm(row.get("claim_key") or row.get("question") or "")
        if not claim:
            return None
        # Access time is provenance, not claim time. Preserve explicit scope
        # fields without treating missing metadata as a wildcard.
        fields = ("entity_id", "candidate_id", "topic_id", "related_entity_id",
                  "valid_from", "valid_to", "as_of", "time_scope",
                  "event_year", "scope", "unit", "claim_slot")
        values = tuple(cls._norm(row.get(field) if row.get(field) is not None else "")
                       for field in fields)
        name = "" if row.get("entity_id") else cls._norm(row.get("entity") or "")
        return (claim, name, cls._norm(row.get("domain") or ""), *values)

    @classmethod
    def partition_task_observations(cls, task, observations, *, requires_live=False, now=None):
        """Keep an explicit mismatch outside the task's verification verdict."""
        from research_brain import requested_claim_scopes
        from source_freshness import temporal_status, live_access_status, evidence_instant
        from internet_acquisition_pipeline import freshness_policy

        ttl_minutes = freshness_policy(task.get("domain"))["ttl_minutes"] if requires_live else None

        topics = {scope["topic_id"] for scope in requested_claim_scopes(task)}
        scope_fields = ("domain", "topic_id", "related_entity_id", "question", "time_scope", "as_of",
                        "scope", "unit", "claim_slot", "event_year")
        now = evidence_instant(now)
        eligible, rejected = [], []
        for row in observations:
            if not isinstance(row, dict):
                continue
            reason = None
            if any(row.get(key) and task.get(key) and row[key] != task[key]
                   for key in ("entity_id", "candidate_id")):
                reason = "WRONG_SUBJECT"
            elif (topics and row.get("topic_id") not in topics) or any(
                    row.get(key) not in (None, "") and task.get(key) not in (None, "")
                    and cls._norm(row[key]) != cls._norm(task[key])
                    for key in scope_fields if not (topics and key == "topic_id")):
                reason = "WRONG_SCOPE"
            elif any(task.get(key) not in (None,"") and row.get(key) in (None,"")
                     for key in ("related_entity_id","time_scope","as_of","scope","unit","claim_slot","event_year","valid_from","valid_to")):
                # A missing measurement/period/relation is not a wildcard
                # for a specifically requested qualified fact.
                reason = "MISSING_QUALIFIED_SCOPE"
            elif any(task.get(key) not in (None,"") and cls._norm(task[key])!=cls._norm(row.get(key) or "")
                     for key in ("valid_from","valid_to")):
                reason = "WRONG_SCOPE"
            else:
                validity = temporal_status(row, now)
                # Future, malformed or expired assertions are retained for
                # review, not counted as currently verified knowledge.
                if validity != "CURRENT_OR_UNDATED":
                    reason = validity
                elif requires_live:
                    freshness = live_access_status(row, ttl_minutes=ttl_minutes, now=now)
                    if freshness != "RECENT_ACCESS":
                        reason = freshness
            if reason:
                rejected.append({"reason": reason, "observation": row})
            else:
                eligible.append(row)
        return eligible, rejected

    def assess(self, observations: Iterable[Dict[str, Any]], domain: str = "GENERAL", *, now=None) -> Dict[str, Any]:
        from source_freshness import temporal_status, evidence_instant
        instant = evidence_instant(now)
        rows = [r for r in observations if self.usable_observation(r)]
        if not rows:
            return {
                "status": "UNVERIFIED", "confidence": 0.0, "evidence_grade": "NONE",
                "independent_sources": 0, "source_families": 0, "conflicts": 0,
                "registered_source_family_count": 0, "correlated_family_count": 0,
                "temporal_rejected_observation_count": 0,
                "selected": None, "evidence": [], "comparable_observation_count": 0,
                "uncomparable_observation_count": 0, "ineligible_source_observation_count": 0,
                "excluded_evidence": [], "out_of_scope_evidence": [],
                "out_of_scope_observation_count": 0, "claim_scope_count": 0,
            }

        groups = defaultdict(list)
        for row in rows:
            scope = self._claim_scope(row)
            if scope is not None:
                groups[scope].append(row)

        scoped = [r for r in rows if self._claim_scope(r) is not None]
        validity = {id(r): temporal_status(r, instant) for r in rows}
        eligible = [r for r in scoped if self.independence.automatic_family(r.get("source"))
                    and not self.held_for_review(r)
                    and validity[id(r)] == "CURRENT_OR_UNDATED"]
        best_raw = max(eligible or scoped or rows, key=self._confidence)
        key = self._claim_scope(best_raw)
        peers = groups[key] if key is not None else []
        excluded_scope = [r for r in rows if key is None or self._claim_scope(r) != key]

        # Only normalized values that actually answer the same claim may
        # participate in conflict detection or source-independence scoring.
        # Provider payloads such as marine conditions and sunrise times are
        # retained as provenance, but cannot verify a daily weather forecast.
        comparable_rows = []
        normalized_values = []
        uncomparable = 0
        excluded = []
        for row in peers:
            if (not self.independence.automatic_family(row.get("source"))
                    or self.held_for_review(row)
                    or validity[id(row)] != "CURRENT_OR_UNDATED"):
                excluded.append(row)
                continue
            normalized = self._comparable_value(row)
            if normalized is None:
                uncomparable += 1
                continue
            comparable_rows.append(row)
            normalized_values.append(normalized)

        conflicts = int(len(set(normalized_values)) > 1)
        source_stats = self.independence.assess(comparable_rows)
        families = source_stats["independent_source_families"]
        best = max(comparable_rows, key=self._confidence) if comparable_rows else best_raw
        base = self._confidence(best) if comparable_rows else 0.0
        confidence = base
        if families >= 2 and not conflicts:
            confidence = min(1.0, base + 0.12)
        elif families == 1:
            confidence = min(base, 0.74)
        if conflicts:
            confidence *= 0.70

        decision = self.policy.decide(
            domain, confidence, families, conflicts, has_evidence=bool(comparable_rows)
        )
        if not comparable_rows:
            evidence_grade = ("MISSING_CLAIM_SCOPE" if key is None else
                              "UNREGISTERED_OR_REVIEW_REQUIRED" if len(excluded) == len(peers)
                              else "UNNORMALIZED_PROVIDER_PAYLOAD")
        elif conflicts:
            evidence_grade = "CONFLICTING"
        elif families >= 2:
            evidence_grade = "MULTI_FAMILY"
        else:
            evidence_grade = "SINGLE_FAMILY"

        return {
            "status": decision["decision"],
            "confidence": round(confidence, 3),
            "evidence_grade": evidence_grade,
            "independent_sources": source_stats["source_count"],
            "source_families": families,
            "source_family_names": source_stats["families"],
            "registered_source_family_count": source_stats["registered_source_family_count"],
            "correlated_family_count": source_stats["correlated_family_count"],
            "temporal_rejected_observation_count": sum(
                validity[id(row)] != "CURRENT_OR_UNDATED" for row in rows),
            "conflicts": conflicts,
            "selected": best,
            "observation_count": len(rows),
            "comparable_observation_count": len(comparable_rows),
            "uncomparable_observation_count": uncomparable,
            "ineligible_source_observation_count": len(excluded),
            # Ineligible evidence remains available for review but cannot
            # become publication provenance through a VERIFIED result.
            "evidence": comparable_rows if decision["decision"] == "VERIFIED" else peers,
            "excluded_evidence": excluded,
            "out_of_scope_evidence": excluded_scope,
            "out_of_scope_observation_count": len(excluded_scope),
            "claim_scope_count": len(groups),
            "policy": decision["policy"],
        }

    @staticmethod
    def _norm(value: Any) -> str:
        if isinstance(value, (dict, list)):
            import json
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        return " ".join(str(value).casefold().split())
