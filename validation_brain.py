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
        usable=[r for r in rows if isinstance(r,dict)
                and str(r.get("value") or r.get("answer") or "").strip() and r.get("source")]
        if not usable:
            return {"status":"UNVERIFIED","confidence":0.0,"issues":["NO_SOURCE_BACKED_OBSERVATION"],
                    "selected":None,"verification_stage":"PRELIMINARY_ONLY"}
        issues=[]
        eligible=[r for r in usable if not EvidenceEngine._reference_only(r)]
        if len(eligible)!=len(usable):
            issues.append("REFERENCE_ONLY_OBSERVATIONS")
        groups={}
        for row in eligible:
            scope=EvidenceEngine._claim_scope(row)
            if scope is None:
                continue
            groups.setdefault(scope,[]).append(row)
        conflicts=sum(1 for values in groups.values()
                      if len({EvidenceEngine._norm(r.get("claim_value",r.get("value",r.get("answer"))))
                              for r in values})>1)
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
