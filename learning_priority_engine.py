"""HDVIA Learning Priority Engine.

Ranks knowledge research/update tasks using freshness, user demand, risk,
change rate, geographic relevance and source availability.
"""
from __future__ import annotations
from typing import Any, Dict, Iterable, List


class LearningPriorityEngine:
    VERSION = "1.0"

    def score(self, task: Dict[str, Any]) -> Dict[str, Any]:
        freshness = float(task.get("freshness_need", 0.0))
        demand = float(task.get("user_demand", 0.0))
        risk = float(task.get("risk", 0.0))
        change = float(task.get("change_rate", 0.0))
        geo = float(task.get("geo_relevance", 0.0))
        source = float(task.get("source_availability", 0.0))
        gap = float(task.get("gap_severity", 0.0))
        # Weights intentionally keep time-sensitive operational data ahead of stable facts.
        score = (freshness*.24 + demand*.18 + risk*.18 + change*.14 + geo*.10 + source*.08 + gap*.08)
        temporal = str(task.get("domain", "")).upper() in {"WEATHER", "TRAFFIC", "EVENT", "OPENING_HOURS"}
        if temporal: score += 0.06
        score = min(1.0, round(score, 4))
        band = "URGENT" if score >= .80 else "HIGH" if score >= .65 else "NORMAL" if score >= .45 else "LOW"
        return {"score": score, "priority": band, "version": self.VERSION}

    def rank(self, tasks: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for task in tasks:
            item = dict(task); item.update(self.score(item)); out.append(item)
        return sorted(out, key=lambda x: float(x["score"]), reverse=True)
