"""Decides whether a research task is complete or needs another bounded pass."""
from __future__ import annotations
from typing import Any, Dict
class ResearchResultEvaluator:
    VERSION="2.4.2.3"
    def evaluate(self, task: Dict[str,Any], evidence: Dict[str,Any], followups: list[dict]) -> Dict[str,Any]:
        status=str(evidence.get("status") or "UNVERIFIED").upper()
        if status=="VERIFIED": decision="DONE"
        elif status=="CANDIDATE_REVIEW": decision="DONE"
        elif status=="CONFLICT": decision="RESEARCH_AGAIN"
        elif followups: decision="RESEARCH_AGAIN"
        else: decision="ESCALATE"
        reason = "RESEARCH_COMPLETE_HELD_FOR_CURATOR" if status=="CANDIDATE_REVIEW" else status
        return {"decision":decision,"reason":reason,"next_questions":len(followups),
                "awaiting_curator_review":status=="CANDIDATE_REVIEW",
                "publication_authorized":False,"version":self.VERSION}
