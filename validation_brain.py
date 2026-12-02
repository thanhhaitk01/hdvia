"""HDVIA BETA 2.1 Validation Brain."""
from __future__ import annotations
from typing import Any, Dict, Iterable, List
VERSION="2.4.2.3"
class ValidationBrain:
    VERSION=VERSION
    def validate_observations(self, observations: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows=list(observations); issues=[]
        if not rows: return {"status":"UNVERIFIED","confidence":0.0,"issues":["NO_OBSERVATIONS"],"selected":None}
        usable=[r for r in rows if str(r.get("value") or r.get("answer") or "").strip() and r.get("source")]
        if not usable: return {"status":"UNVERIFIED","confidence":0.0,"issues":["NO_SOURCE_BACKED_OBSERVATION"],"selected":None}
        groups={}
        for r in usable: groups.setdefault(str(r.get("claim_key") or r.get("question") or "").strip().lower(),[]).append(r)
        conflicts=sum(1 for vals in groups.values() if len({str(v.get("value") or v.get("answer")) for v in vals})>1)
        best=max(usable,key=lambda r: float(r.get("confidence",0) or 0))
        conf=float(best.get("confidence",0) or 0)
        if conflicts: conf*=.75; issues.append("CONFLICTING_OBSERVATIONS")
        if len(usable)==1: issues.append("SINGLE_SOURCE")
        status="VERIFIED" if conf>=.80 and "CONFLICTING_OBSERVATIONS" not in issues else "CANDIDATE"
        return {"status":status,"confidence":round(max(0,min(1,conf)),3),"issues":issues,"selected":best,"observation_count":len(usable),"conflict_groups":conflicts}
