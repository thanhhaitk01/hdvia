"""HDVIA 2.2 evidence fusion with source-family independence and provenance."""
from __future__ import annotations
from collections import defaultdict
from typing import Any, Dict, Iterable
from source_independence_engine import SourceIndependenceEngine
from verification_policy_engine import VerificationPolicyEngine


class EvidenceEngine:
    VERSION = "2.4.2.4"

    def __init__(self):
        self.independence = SourceIndependenceEngine()
        self.policy = VerificationPolicyEngine()

    def assess(self, observations: Iterable[Dict[str, Any]], domain: str = "GENERAL") -> Dict[str, Any]:
        rows = [
            r for r in observations
            if str(r.get("value") or r.get("answer") or "").strip() and r.get("source")
        ]
        if not rows:
            return {
                "status": "UNVERIFIED", "confidence": 0.0, "evidence_grade": "NONE",
                "independent_sources": 0, "source_families": 0, "conflicts": 0,
                "selected": None, "evidence": [], "comparable_observation_count": 0,
                "uncomparable_observation_count": 0,
            }

        groups = defaultdict(list)
        for row in rows:
            groups[str(row.get("claim_key") or row.get("question") or "").strip().lower()].append(row)

        best = max(rows, key=lambda r: float(r.get("confidence", 0) or 0))
        key = str(best.get("claim_key") or best.get("question") or "").strip().lower()
        peers = groups[key]

        # Provider search responses are often dictionaries/lists with different
        # schemas. They are provenance payloads, not normalized claims, and must
        # never be compared byte-for-byte as if they were competing answers.
        comparable = []
        uncomparable = 0
        for row in peers:
            claim = row.get("claim_value")
            if claim is None:
                claim = row.get("value", row.get("answer"))
            if isinstance(claim, (dict, list, tuple, set)) or claim is None:
                uncomparable += 1
                continue
            comparable.append(self._norm(claim))

        conflicts = int(len(set(comparable)) > 1)
        source_stats = self.independence.assess(peers)
        families = source_stats["independent_source_families"]
        base = max(0, min(1, float(best.get("confidence", 0) or 0)))
        confidence = base
        if families >= 2 and not conflicts and uncomparable == 0:
            confidence = min(1, base + 0.12)
        elif families == 1:
            confidence = min(base, 0.74)
        if conflicts:
            confidence *= 0.70

        decision = self.policy.decide(domain, confidence, families, conflicts, has_evidence=True)
        if uncomparable and not conflicts and decision["decision"] == "CANDIDATE":
            evidence_grade = "UNNORMALIZED_PROVIDER_PAYLOAD"
        else:
            evidence_grade = "MULTI_FAMILY" if families >= 2 else (
                "CONFLICTING" if conflicts else "SINGLE_FAMILY"
            )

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
            "comparable_observation_count": len(comparable),
            "uncomparable_observation_count": uncomparable,
            "evidence": peers,
            "policy": decision["policy"],
        }

    @staticmethod
    def _norm(value: Any) -> str:
        if isinstance(value, (dict, list)):
            import json
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        return " ".join(str(value).lower().split())
