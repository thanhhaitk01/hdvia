"""HDVIA 2.2 verification policy by domain/risk/freshness."""
from __future__ import annotations
from typing import Any, Dict
class VerificationPolicyEngine:
    VERSION="2.4.2.3"
    POLICIES={
      "WEATHER": {"min_families":1,"min_confidence":.72,"freshness":"LIVE"},
      "GEOGRAPHY": {"min_families":2,"min_confidence":.78,"freshness":"NORMAL"},
      "ROUTE": {"min_families":1,"min_confidence":.72,"freshness":"LIVE"},
      "HISTORY": {"min_families":2,"min_confidence":.80,"freshness":"NORMAL"},
      "CULTURE": {"min_families":2,"min_confidence":.80,"freshness":"NORMAL"},
      "RELIGION_BELIEF": {"min_families":2,"min_confidence":.84,"freshness":"NORMAL"},
      "FOOD": {"min_families":2,"min_confidence":.78,"freshness":"NORMAL"},
      "FESTIVAL": {"min_families":2,"min_confidence":.82,"freshness":"CURRENT"},
      "CURRENT": {"min_families":2,"min_confidence":.82,"freshness":"CURRENT"},
      "SAFETY": {"min_families":2,"min_confidence":.84,"freshness":"LIVE"},
      "MEDIA": {"min_families":1,"min_confidence":.70,"freshness":"NORMAL"},
      "GENERAL": {"min_families":2,"min_confidence":.80,"freshness":"NORMAL"},
    }
    def policy(self, domain: str)->Dict[str,Any]: return dict(self.POLICIES.get(str(domain or "GENERAL").upper(),self.POLICIES["GENERAL"]))
    def decide(self, domain: str, confidence: float, families: int, conflicts: int, *, has_evidence=True)->Dict[str,Any]:
        p=self.policy(domain); c=float(confidence or 0)
        if not has_evidence: return {"decision":"UNVERIFIED","reason":"NO_EVIDENCE","policy":p}
        if conflicts: return {"decision":"CONFLICT","reason":"CONFLICTING_EVIDENCE","policy":p}
        if families>=p["min_families"] and c>=p["min_confidence"]: return {"decision":"VERIFIED","reason":"POLICY_SATISFIED","policy":p}
        return {"decision":"CANDIDATE","reason":"POLICY_NOT_SATISFIED","policy":p}
