"""HDVIA AI Agent foundation with explicit tool permissions and audit-friendly traces."""
from __future__ import annotations
from typing import Any, Callable, Dict

class AgentPermissionError(Exception): pass

class ToolRegistry:
    def __init__(self): self._tools: Dict[str, Callable[..., Any]] = {}
    def register(self, name: str, fn: Callable[..., Any]): self._tools[name] = fn
    def names(self): return sorted(self._tools)
    def execute(self, name: str, *, allowed: set[str], **kwargs):
        if name not in allowed: raise AgentPermissionError(f"Tool not permitted: {name}")
        if name not in self._tools: raise ValueError(f"Unknown tool: {name}")
        return self._tools[name](**kwargs)

class HDVIAAgent:
    VERSION = "1.0.0-foundation"
    def __init__(self, registry: ToolRegistry): self.registry = registry
    def inspect_tour(self, *, user: Dict[str, Any], journey: Dict[str, Any] | None, data_context: Dict[str, Any] | None = None):
        allowed = {"journey.summary", "weather.summary", "risk.summary", "route.plan_b", "knowledge.summary"}
        data_context = data_context or (journey or {}).get("data_context") or {}
        trace=[]
        summary=self.registry.execute("journey.summary", allowed=allowed, journey=journey); trace.append("journey.summary")
        weather=self.registry.execute("weather.summary", allowed=allowed, journey=journey); trace.append("weather.summary")
        risk=self.registry.execute("risk.summary", allowed=allowed, journey=journey); trace.append("risk.summary")
        route=self.registry.execute("route.plan_b", allowed=allowed, journey=journey); trace.append("route.plan_b")
        knowledge=self.registry.execute("knowledge.summary", allowed=allowed, journey=journey); trace.append("knowledge.summary")
        actions=[]
        severe = bool(risk.get("severe")) or any(str(x).upper().startswith(("SEVERE","CRITICAL")) for x in (risk.get("levels") or risk.get("risk_levels") or []))
        if severe: actions.append("safety_first")
        elif route.get("plan_b"): actions.append("prepare_plan_b")
        elif knowledge.get("count",0)==0: actions.append("research_knowledge")
        return {"ok":True,"agent":"HDVIA Tour Agent","version":self.VERSION,"summary":summary,"weather":weather,"risk":risk,"route":route,"knowledge":knowledge,"trace":trace,"actions":actions,"decision":("SAFETY_FIRST" if severe else "ADJUST_PLAN" if route.get("plan_b") else "RESEARCH" if knowledge.get("count",0)==0 else "ANSWER"),"data_core":{"linked":bool(data_context),"counts":{k:len(v) for k,v in data_context.items() if isinstance(v,list)}}}
