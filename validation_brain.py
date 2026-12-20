"""HDVIA preliminary observation quality checks.

Structural screening never establishes factual verification. The existing
EvidenceEngine owns the final, domain-specific claim verification decision.
"""
from __future__ import annotations
from typing import Any, Dict, Iterable
from evidence_engine import EvidenceEngine

VERSION="2.4.2.4"

class ValidationBrain:
    VERSION=VERSION

    def validate_observations(self, observations: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows=list(observations)
        if not rows:
            return {"status":"UNVERIFIED","confidence":0.0,"issues":["NO_OBSERVATIONS"],
                    "selected":None,"verification_stage":"PRELIMINARY_ONLY"}
        usable=[r for r in rows if EvidenceEngine.usable_observation(r)]
        if not usable:
            return {"status":"UNVERIFIED","confidence":0.0,"issues":["NO_SOURCE_BACKED_OBSERVATION"],
                    "selected":None,"verification_stage":"PRELIMINARY_ONLY"}
        issues=[]
        eligible=[r for r in usable if not EvidenceEngine.held_for_review(r)]
        if any(EvidenceEngine._reference_only(r) for r in usable):
            issues.append("REFERENCE_ONLY_OBSERVATIONS")
        if any(EvidenceEngine.held_for_review(r) and not EvidenceEngine._reference_only(r) for r in usable):
            issues.append("HELD_OBSERVATIONS")
        groups={}
        for row in eligible:
            scope=EvidenceEngine._claim_scope(row)
            if scope is None:
                continue
            normalized=EvidenceEngine._comparable_value(row)
            if normalized is not None:
                groups.setdefault(scope,set()).add(normalized)
        conflicts=sum(1 for values in groups.values()
                      if len(values)>1)
        if conflicts:
            issues.append("CONFLICTING_OBSERVATIONS")
        if len({r["source"] for r in eligible})==1:
            issues.append("SINGLE_SOURCE")
        best=max(eligible,key=EvidenceEngine._confidence) if eligible else None
        confidence=EvidenceEngine._confidence(best) if best is not None else 0.0
        if conflicts:
            confidence*=.75
        return {"status":"CANDIDATE" if best is not None else "UNVERIFIED",
                "confidence":round(confidence,3),"issues":issues,"selected":best,
                "observation_count":len(usable),"conflict_groups":conflicts,
                "verification_stage":"PRELIMINARY_ONLY"}
