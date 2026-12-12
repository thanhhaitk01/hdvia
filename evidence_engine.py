"""HDVIA evidence fusion with source-family independence and comparable claims."""
from __future__ import annotations
from collections import defaultdict
from typing import Any, Dict, Iterable
from source_independence_engine import SourceIndependenceEngine
from verification_policy_engine import VerificationPolicyEngine


class EvidenceEngine:
    VERSION = "2.4.2.5"

    def __init__(self):
        self.independence = SourceIndependenceEngine()
        self.policy = VerificationPolicyEngine()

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

    def assess(self, observations: Iterable[Dict[str, Any]], domain: str = "GENERAL") -> Dict[str, Any]:
        rows = [
            r for r in observations
            if isinstance(r, dict) and str(r.get("value") or r.get("answer") or "").strip() and r.get("source")
        ]
        if not rows:
            return {
                "status": "UNVERIFIED", "confidence": 0.0, "evidence_grade": "NONE",
                "independent_sources": 0, "source_families": 0, "conflicts": 0,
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
        eligible = [r for r in scoped if self.independence.automatic_family(r.get("source"))]
        best_raw = max(eligible or scoped or rows, key=lambda r: float(r.get("confidence", 0) or 0))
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
            if not self.independence.automatic_family(row.get("source")):
                excluded.append(row)
                continue
            claim = row.get("claim_value")
            if claim is None:
                claim = row.get("value", row.get("answer"))
            if claim is None or isinstance(claim, (dict, list, tuple, set)):
                uncomparable += 1
                continue
            comparable_rows.append(row)
            normalized_values.append(self._norm(claim))

        conflicts = int(len(set(normalized_values)) > 1)
        source_stats = self.independence.assess(comparable_rows)
        families = source_stats["independent_source_families"]
        best = max(comparable_rows, key=lambda r: float(r.get("confidence", 0) or 0)) if comparable_rows else best_raw
        base = max(0.0, min(1.0, float(best.get("confidence", 0) or 0))) if comparable_rows else 0.0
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
