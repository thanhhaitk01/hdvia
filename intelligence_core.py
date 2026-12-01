"""HDVIA 1.90 Intelligence Core: the self-improvement loop orchestrator."""
from __future__ import annotations
from typing import Any, Dict
from reasoning_engine import ReasoningEngine
from memory_engine import MemoryEngine
from planning_engine import PlanningEngine
from decision_engine import DecisionEngine
from self_evaluation_engine import SelfEvaluationEngine
from knowledge_gap_engine import KnowledgeGapEngine
from knowledge_change_detector import KnowledgeChangeDetector
from learning_priority_engine import LearningPriorityEngine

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
        decision=self.decision.decide(confidence=float(result.get("evidence",{}).get("confidence",0) if isinstance(result.get("evidence",{}).get("confidence",0),(int,float)) else (0.8 if result.get("evidence",{}).get("confidence") in ("HIGH","VERIFIED") else .5)), conflicts=len(result.get("source_conflicts",{}).get("conflicts") or []), critical_gaps=len([g for g in result.get("knowledge_gaps",[]) if g.get("severity")=="HIGH"]), risks=risks)
        final_gate=self.evaluation.final_quality_gate(result=result, decision=decision, planning=plan)
        memory=self.memory.extract(query,result)
        gaps=self.gap.detect(query, answer=str(result.get("guide_brief") or ""), confidence=final_gate["quality_score"], place=place, sources=result.get("evidence",{}).get("sources") or [], stale=False).get("gaps",[])
        tasks=[]
        for g in gaps:
            tasks.append({"question":g["question"],"place":g.get("place",""),"domain":g.get("domain","GENERAL"),"gap_severity":g.get("severity",0),"freshness_need":1 if "TIME_SENSITIVE" in g.get("reason","") else .5,"user_demand":.5,"risk":.5 if decision["action"] in ("VERIFY","SAFETY_FIRST") else .2,"source_availability":.5})
        ranked=self.priority.rank(tasks)
        return {"version":self.VERSION,"reasoning":reasoning,"self_evaluation":{**self_eval, "pre_gate": True, "final_gate": final_gate},"planning":plan,"decision":decision,"adaptive_memory":memory,"knowledge_gap_queue":ranked,"self_improvement_loop":{"step":"OBSERVE→EVALUATE→GAP→PRIORITIZE→RESEARCH→VERIFY→UPDATE→RE-EVALUATE","next":"RESEARCH" if ranked else "MONITOR"}}
