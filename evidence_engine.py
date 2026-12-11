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
                "excluded_evidence": [],
            }

        groups = defaultdict(list)
        for row in rows:
            groups[str(row.get("claim_key") or row.get("question") or "").strip().casefold()].append(row)

        eligible = [r for r in rows if self.independence.automatic_family(r.get("source"))]
        best_raw = max(eligible or rows, key=lambda r: float(r.get("confidence", 0) or 0))
        key = str(best_raw.get("claim_key") or best_raw.get("question") or "").strip().casefold()
        peers = groups[key]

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
            evidence_grade = "UNREGISTERED_OR_REVIEW_REQUIRED" if len(excluded) == len(peers) else "UNNORMALIZED_PROVIDER_PAYLOAD"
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
            "policy": decision["policy"],
        }

    @staticmethod
    def _norm(value: Any) -> str:
        if isinstance(value, (dict, list)):
            import json
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        return " ".join(str(value).casefold().split())
