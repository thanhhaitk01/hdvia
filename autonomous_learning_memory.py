"""HDVIA 2.2 research-memory: what was tried, what worked, and why."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import json, hashlib


class AutonomousLearningMemory:
    VERSION="2.4.1"

    def __init__(self,root):
        self.path=Path(root)/"data"/"warehouse"/"research_memory.jsonl"
        self.path.parent.mkdir(parents=True,exist_ok=True)

    def _memory_id(self, task, evaluation):
        identity = "|".join([
            str(task.get("entity_id") or task.get("entity") or ""),
            str(task.get("question") or ""),
            str(task.get("domain") or "GENERAL"),
            str(evaluation.get("decision") or ""),
        ])
        return "rm:"+hashlib.sha256(identity.encode()).hexdigest()[:24]

    def _existing(self, memory_id):
        if not self.path.exists():
            return None
        try:
            for line in self.path.read_text(encoding="utf8").splitlines():
                if not line.strip():
                    continue
                try:
                    row=json.loads(line)
                except Exception:
                    continue
                if row.get("memory_id")==memory_id:
                    return row
        except OSError:
            return None
        return None

    def remember(self,task,evaluation,source_stats):
        memory_id=self._memory_id(task,evaluation)
        existing=self._existing(memory_id)
        if existing:
            return {**existing, "idempotent": True}
        rec={"memory_id":memory_id,"question":task.get("question"),
             "entity":task.get("entity_id") or task.get("entity"),
             "domain":task.get("domain"),
             "decision":evaluation.get("decision"),
             "source_stats":source_stats,
             "observed_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),
             "version":self.VERSION}
        with self.path.open("a",encoding="utf8") as f:
            f.write(json.dumps(rec,ensure_ascii=False)+"\n")
        return rec
