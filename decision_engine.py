"""HDVIA 1.90 Decision Engine."""
from __future__ import annotations
from typing import Any, Dict
import math

class DecisionEngine:
    VERSION="1.90"
    def decide(self, *, confidence: float, conflicts: int=0, critical_gaps: int=0, risks: list[str] | None=None, requires_verification: bool=False) -> Dict[str,Any]:
        risks=risks or []
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            confidence = 0.0
        # Safety advice must not be postponed behind verification/research.
        # Keep both gap/conflict counts for subsequent follow-up.
        if any(isinstance(r, str) and r.startswith("SEVERE") for r in risks): action="SAFETY_FIRST"
        elif conflicts>0 or requires_verification is True: action="VERIFY"
        elif critical_gaps>0 or confidence<.5 or "WEATHER_UNCONFIRMED" in risks: action="RESEARCH"
        elif risks: action="ADJUST_PLAN"
        else: action="ANSWER"
        return {"version":self.VERSION,"action":action,"confidence":round(max(0,min(1,confidence)),3),"conflicts":conflicts,"critical_gaps":critical_gaps,"risk_count":len(risks)}
