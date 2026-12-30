"""HDVIA Learning Priority Engine.

Ranks knowledge research/update tasks using freshness, user demand, risk,
change rate, geographic relevance and source availability.
"""
from __future__ import annotations
from typing import Any, Dict, Iterable, List
import math
from collections import deque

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

    # Planning importance only: this typed domain does not authorize a
    # source read, publish a claim, or establish an actual journey hazard.
    OPERATIONAL_DOMAINS = frozenset({"SAFETY", "RISK", "WEATHER", "TRAFFIC",
                                     "ROUTE", "CURRENT", "CURRENT_STATUS", "OPENING_HOURS"})
    OPERATIONAL_QUOTA = 3
    BALANCED_POLICY = "OPERATIONAL_3_BACKGROUND_1_V1"

    @classmethod
    def balance_ranked(cls, ranked):
        """Interleave a bounded, already ranked batch; preserve lane order.

        Three operational candidates then one other candidate while both
        lanes have work. Unused slots are available to the remaining lane.
        This is planning, not a distributed quota or an execution approval.
        """
        operational, background = deque(), deque()
        for task in ranked:
            domain = str(task.get("domain") or "").strip().upper()
            (operational if domain in cls.OPERATIONAL_DOMAINS else background).append(task)
        result = []
        while operational and background:
            for _ in range(cls.OPERATIONAL_QUOTA):
                if operational:
                    result.append(operational.popleft())
            result.append(background.popleft())
        result.extend(operational)
        result.extend(background)
        return result

    def rank_balanced(self, tasks):
        return self.balance_ranked(self.rank(tasks))
