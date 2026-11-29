"""HDVIA 1.90 Adaptive Memory Engine.

Stores reusable interaction patterns and guide experience as structured memory.
It intentionally keeps observed experience separate from verified facts.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict
import hashlib

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
class MemoryEngine:
    VERSION="1.90"
    def extract(self, query: str, result: Dict[str, Any] | None=None) -> Dict[str, Any]:
        q=str(query or "").strip(); r=result or {}
        return {"id":hashlib.sha256(q.lower().encode()).hexdigest()[:20],"query_pattern":q.lower(),"intent_patterns":r.get("reasoning",{}).get("requested_objectives",[]),"observed_at":now(),"experience_only":False}
    def merge(self, old: Dict[str, Any] | None, new: Dict[str, Any]) -> Dict[str, Any]:
        old=dict(old or {}); old["query_pattern_count"]=int(old.get("query_pattern_count",0))+1
        old["last_observed_at"]=new.get("observed_at",now()); old["intent_patterns"]=list(dict.fromkeys(list(old.get("intent_patterns",[]))+list(new.get("intent_patterns",[]))))
        return old
