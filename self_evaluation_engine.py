"""HDVIA 1.90 Self Evaluation Engine."""
from __future__ import annotations
from typing import Any, Dict
class SelfEvaluationEngine:
    VERSION="1.90"
    def evaluate(self, result: Dict[str,Any]) -> Dict[str,Any]:
        gaps=len(result.get("knowledge_gaps") or []); conflicts=len(result.get("source_conflicts",{}).get("conflicts") or [])
        evidence=result.get("evidence",{}); sources=len(evidence.get("sources") or [])
        score=1.0 - min(.45,gaps*.08) - min(.35,conflicts*.12) - (.12 if sources==0 else 0)
        if result.get("reasoning",{}).get("status") == "KNOWLEDGE_BOUNDARY": score-=.1
        score=max(0,round(score,3)); band="HIGH" if score>=.8 else "MEDIUM" if score>=.6 else "LOW"
        return {"version":self.VERSION,"quality_score":score,"quality_band":band,"gaps":gaps,"conflicts":conflicts,"source_count":sources,"safe_to_answer":score>=.55 and conflicts==0}

    def final_quality_gate(self, *, result: Dict[str,Any], decision: Dict[str,Any] | None = None,
                           planning: Dict[str,Any] | None = None) -> Dict[str,Any]:
        """Single final gate for answer safety, evidence, conflicts and plan consistency."""
        base = self.evaluate(result)
        decision = decision or {}
        planning = planning or {}
        safety = decision.get("action") == "SAFETY_FIRST"
        severe_risk = any(str(x).upper() in ("SEVERE", "CRITICAL", "SEVERE_STORM")
                          for x in (planning.get("risks") or []))
        if severe_risk and not safety:
            return {**base, "passed": False, "safe_to_answer": False,
                    "gate": "SAFETY_PRIORITY_FAILURE", "final_action": "SAFETY_FIRST"}
        if decision.get("action") == "VERIFY" and base["conflicts"] == 0:
            return {**base, "passed": False, "safe_to_answer": False,
                    "gate": "DECISION_EVIDENCE_MISMATCH", "final_action": "VERIFY"}
        passed = bool(base["safe_to_answer"]) and base["quality_score"] >= .55
        return {**base, "passed": passed, "safe_to_answer": passed,
                "gate": "PASS" if passed else "QUALITY_REVIEW",
                "final_action": decision.get("action", "RESEARCH" if not passed else "ANSWER")}
