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


    def evaluate_metacognition(self, result, *, question, base, candidates, review):
        """Explicit offline-only connection; never called by ordinary evaluate()."""
        from hdvia_neural.metacognition_bridge import shadow
        return shadow(result, question, base, candidates, review, self.evaluate(result))
