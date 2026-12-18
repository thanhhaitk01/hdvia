"""HDVIA 1.90 Intelligence Core: the self-improvement loop orchestrator."""
from __future__ import annotations
from typing import Any, Dict
import math
from reasoning_engine import ReasoningEngine
from memory_engine import MemoryEngine
from planning_engine import PlanningEngine
from decision_engine import DecisionEngine
from self_evaluation_engine import SelfEvaluationEngine
from knowledge_gap_engine import KnowledgeGapEngine
from knowledge_change_detector import KnowledgeChangeDetector
from learning_priority_engine import LearningPriorityEngine

def _evidence_confidence(evidence):
    """Normalize evidence confidence for routing, not as a factual truth score."""
    value = evidence.get("confidence")
    if isinstance(value, str):
        value = {"HIGH": .8, "VERIFIED": .8, "MEDIUM": .6, "LOW": .25}.get(value.strip().upper(), 0.0)
    if (not isinstance(value, (int, float)) or isinstance(value, bool)
            or not 0 <= value <= 1 or not math.isfinite(value)):
        return 0.0
    sources = evidence.get("sources")
    # Source presence is necessary for this routing confidence, not proof of truth.
    if not isinstance(sources, (list, tuple)) or not any(
            isinstance(source, str) and source.strip() or
            isinstance(source, dict) and any(isinstance(source.get(k), str) and source[k].strip()
                                               for k in ("source", "url", "source_url"))
            for source in sources):
        return 0.0
    return float(value)


_UNCONFIRMED = {"UNKNOWN", "UNVERIFIED", "CANDIDATE", "CANDIDATE_REVIEW", "DISCOVERY", "REFERENCE", "PARTIAL", "ESTIMATE", "STALE", "ERROR", "UNAVAILABLE", "NOT_CONFIGURED", "REVOKED"}


def _evidence_boundaries(result, evidence, temporal):
    """Use the existing evidence validity contract, not the structural score.

    An expired historical source is not automatically wrong for a history query.
    Current/operational questions require a separate validity check.
    """
    statuses = {str(result.get("data_status") or "").strip().upper(),
                str(evidence.get("status") or "").strip().upper()}
    boundaries = []
    if statuses & _UNCONFIRMED:
        boundaries.append("UNCONFIRMED_STATUS")
    if "CONFLICT" in statuses:
        boundaries.append("DECLARED_CONFLICT")
    freshness = result.get("source_freshness")
    freshness = freshness if isinstance(freshness, dict) else {}
    items = freshness.get("items")
    items = items if isinstance(items, list) else []
    validity = {str(row.get("temporal_status") or "") for row in items if isinstance(row, dict)}
    if freshness.get("has_invalid_validity") is True or "INVALID_VALIDITY" in validity:
        boundaries.append("INVALID_VALIDITY")
    if result.get("stale") is True or "STALE" in statuses:
        boundaries.append("STALE_DATA")
    if temporal and (freshness.get("has_expired_or_historical") is True or validity & {"EXPIRED_OR_HISTORICAL", "PLANNED"}):
        boundaries.append("TEMPORAL_VALIDITY_REVIEW")
    return boundaries


class IntelligenceCore:
    VERSION="1.90"
    def __init__(self, state_path=None):
        self.reasoning=ReasoningEngine(); self.memory=MemoryEngine(); self.planning=PlanningEngine(); self.decision=DecisionEngine(); self.evaluation=SelfEvaluationEngine()
        self.gap=KnowledgeGapEngine(); self.change=KnowledgeChangeDetector(state_path); self.priority=LearningPriorityEngine()
    def run(self, query: str, result: Dict[str,Any], *, place: str="") -> Dict[str,Any]:
        reasoning=self.reasoning.analyze(query, result.get("guide_context") or {})
        self_eval=self.evaluation.evaluate(result)
        risks=[]
        plan=self.planning.plan(query, weather=result.get("weather_signals") or {}, route=result.get("route_time_decision") or {}, constraints=result.get("guide_context") or {})
        risks=plan.get("risks",[])
        evidence = result.get("evidence") or {}
        evidence = evidence if isinstance(evidence, dict) else {}
        confidence = _evidence_confidence(evidence)
        conflicts = len(result.get("source_conflicts", {}).get("conflicts") or [])
        critical_gaps = len([g for g in result.get("knowledge_gaps", []) if g.get("severity") == "HIGH"])
        boundaries = _evidence_boundaries(result, evidence, "TEMPORAL" in reasoning["intents"])
        decision=self.decision.decide(confidence=0.0 if boundaries else confidence, conflicts=conflicts,
                                      critical_gaps=critical_gaps, risks=risks,
                                      requires_verification="DECLARED_CONFLICT" in boundaries)
        decision["evidence_boundaries"] = boundaries
        # The old structural score cannot authorize factual assertions.
        self_eval["safe_to_answer"] = bool(self_eval["safe_to_answer"] and
            decision["action"] in {"ANSWER", "ADJUST_PLAN"} and not boundaries)
        self_eval["verified_truth"] = False
        memory=self.memory.extract(query,result)
        # Structural self-evaluation is not evidence confidence. Missing evidence,
        # conflicting sources and incomplete operational coverage must reach research.
        gaps=self.gap.detect(query, answer=str(result.get("guide_brief") or ""),
                             confidence=confidence, place=place,
                             sources=evidence.get("sources") or [],
                             scope_incomplete=bool(critical_gaps or boundaries or "WEATHER_UNCONFIRMED" in risks),
                             data_status="CONFLICT" if conflicts or "DECLARED_CONFLICT" in boundaries else result.get("data_status"),
                             stale=bool(result.get("stale") or "STALE_DATA" in boundaries or "TEMPORAL_VALIDITY_REVIEW" in boundaries)).get("gaps",[])
        tasks=[]
        for g in gaps:
            tasks.append({"question":g["question"],"place":g.get("place",""),"domain":g.get("domain","GENERAL"),"gap_severity":g.get("severity",0),"freshness_need":1 if g.get("required_freshness_hours", 168) <= 24 else .5,"user_demand":.5,"risk":.5 if decision["action"] in ("VERIFY","SAFETY_FIRST") else .2,"source_availability":.5})
        ranked=self.priority.rank(tasks)
        return {"version":self.VERSION,"reasoning":reasoning,"self_evaluation":self_eval,"planning":plan,"decision":decision,"adaptive_memory":memory,"knowledge_gap_queue":ranked,"self_improvement_loop":{"step":"OBSERVE→EVALUATE→GAP→PRIORITIZE→RESEARCH→VERIFY→UPDATE→RE-EVALUATE","next":"RESEARCH" if ranked else "MONITOR"}}
