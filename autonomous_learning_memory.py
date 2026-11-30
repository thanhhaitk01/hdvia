"""HDVIA 2.2 research-memory: what was tried, what worked, and why."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import json, hashlib
class AutonomousLearningMemory:
    VERSION="2.4.0"
    def __init__(self,root): self.path=Path(root)/"data"/"warehouse"/"research_memory.jsonl"; self.path.parent.mkdir(parents=True,exist_ok=True)
    def remember(self,task,evaluation,source_stats):
        key=hashlib.sha256(str(task.get("question","")).encode()).hexdigest()[:24]
        rec={"memory_id":"rm:"+key,"question":task.get("question"),"domain":task.get("domain"),"decision":evaluation.get("decision"),"source_stats":source_stats,"observed_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),"version":self.VERSION}
        with self.path.open("a",encoding="utf-8") as f:f.write(json.dumps(rec,ensure_ascii=False)+"\n")
        return rec
