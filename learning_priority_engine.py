"""HDVIA Learning Priority Engine.

Ranks knowledge research/update tasks using freshness, user demand, risk,
change rate, geographic relevance and source availability.
"""
from __future__ import annotations
from typing import Any, Dict, Iterable, List
import math

def _score_value(value):
    if isinstance(value, bool):
        return 0.0
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return result if math.isfinite(result) and 0 <= result <= 1 else 0.0


class LearningPriorityEngine:
    VERSION = "1.0"

    def score(self, task: Dict[str, Any]) -> Dict[str, Any]:
        freshness = _score_value(task.get("freshness_need", 0.0))
        demand = _score_value(task.get("user_demand", 0.0))
        risk = _score_value(task.get("risk", 0.0))
        change = _score_value(task.get("change_rate", 0.0))
        geo = _score_value(task.get("geo_relevance", 0.0))
        source = _score_value(task.get("source_availability", 0.0))
        gap = _score_value(task.get("gap_severity", 0.0))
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
