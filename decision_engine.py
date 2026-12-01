"""HDVIA 2.4 Decision Engine."""
from __future__ import annotations
from typing import Any, Dict


class DecisionEngine:
    VERSION = "2.4.2"

    def decide(self, *, confidence: float, conflicts: int = 0,
               critical_gaps: int = 0, risks: list[str] | None = None) -> Dict[str, Any]:
        """Safety-first decision: severe operational risk always wins."""
        risks = risks or []
        severe = any(str(r).upper().startswith("SEVERE") for r in risks)
        if severe:
            action = "SAFETY_FIRST"
        elif conflicts > 0:
            action = "VERIFY"
        elif critical_gaps > 0 or confidence < 0.5:
            action = "RESEARCH"
        elif risks:
            action = "ADJUST_PLAN"
        else:
            action = "ANSWER"
        return {
            "version": self.VERSION,
            "action": action,
            "confidence": round(max(0, min(1, confidence)), 3),
            "conflicts": conflicts,
            "critical_gaps": critical_gaps,
            "risk_count": len(risks),
            "safety_priority": severe,
        }
