"""HDVIA BETA 2.1 Validation Brain."""
from __future__ import annotations
from typing import Any, Dict, Iterable, List

VERSION="2.4.2.4"

class ValidationBrain:
    VERSION=VERSION

    @staticmethod
    def _claim_value(row: Dict[str,Any]) -> Any:
        # Raw provider payloads are discovery evidence, not atomic claims.
        # Compare only explicit answer/claim fields or scalar values.
        for key in ("claim_value", "answer"):
            if key in row and row.get(key) not in (None, ""):
                return row.get(key)
        value=row.get("value")
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return None

    def validate_observations(self, observations: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows=list(observations); issues=[]
        if not rows:
            return {"status":"UNVERIFIED","confidence":0.0,"issues":["NO_OBSERVATIONS"],"selected":None}
        usable=[r for r in rows if r.get("source") and (
            str(r.get("value") or r.get("answer") or "").strip()
        )]
        if not usable:
            return {"status":"UNVERIFIED","confidence":0.0,"issues":["NO_SOURCE_BACKED_OBSERVATION"],"selected":None}
        claim_rows=[r for r in usable if self._claim_value(r) is not None]
        conflicts=0
        if claim_rows:
            groups={}
            for r in claim_rows:
                key=str(r.get("claim_key") or r.get("question") or "").strip().lower()
                groups.setdefault(key,[]).append(r)
            conflicts=sum(
                1 for vals in groups.values()
                if len({str(self._claim_value(v)).strip().lower() for v in vals})>1
            )
        best=max(usable,key=lambda r: float(r.get("confidence",0) or 0))
        conf=float(best.get("confidence",0) or 0)
        if conflicts:
            conf*=.75; issues.append("CONFLICTING_ATOMIC_CLAIMS")
        if len(usable)==1: issues.append("SINGLE_SOURCE")
        status="VERIFIED" if conf>=.80 and not conflicts else "CANDIDATE"
        return {
            "status":status,"confidence":round(max(0,min(1,conf)),3),
            "issues":issues,"selected":best,"observation_count":len(usable),
            "conflict_groups":conflicts,
        }
