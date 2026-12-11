"""HDVIA 2.2 research-memory: what was tried, what worked, and why."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import json, hashlib, fcntl


class AutonomousLearningMemory:
    VERSION="2.4.2"

    def __init__(self,root):
        self.path=Path(root)/"data"/"warehouse"/"research_memory.jsonl"
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self._seen = set()
        self._file_size = -1
        self._load_index()

    def _load_index(self):
        seen = set()
        try:
            raw = self.path.read_text(encoding="utf8") if self.path.exists() else ""
            for line in raw.splitlines():
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict) and row.get("memory_id"):
                    seen.add(str(row["memory_id"]))
            self._file_size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            self._file_size = -1
        self._seen = seen

    def _memory_id(self, task, evaluation):
        identity = "|".join([
            str(task.get("entity_id") or task.get("entity") or ""),
            str(task.get("question") or ""),
            str(task.get("domain") or "GENERAL"),
            str(evaluation.get("decision") or ""),
            str(task.get("candidate_id") or ""),
            str(task.get("identity_resolution_status") or ""),
            str(bool(task.get("curator_approved_for_publication"))),
        ])
        # Unscoped legacy IDs remain stable; never use them to certify a
        # scoped task whose historical record may have lost its scope.
        scope = [str(task.get(key) or "") for key in
                 ("topic_id", "related_entity_id", "question_id", "parent_task_id")]
        if any(scope):
            identity = json.dumps(["typed-scope-v1", identity, scope], ensure_ascii=False)
        return "rm:"+hashlib.sha256(identity.encode()).hexdigest()[:24]

    def _existing(self, memory_id):
        try:
            current_size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            return False
        if current_size != self._file_size:
            self._load_index()
        return memory_id in self._seen

    def remember(self,task,evaluation,source_stats):
        memory_id=self._memory_id(task,evaluation)
        rec={"memory_id":memory_id,"question":task.get("question"),
             "entity":task.get("entity_id") or task.get("candidate_id") or task.get("entity"),
             "candidate_id":task.get("candidate_id"),
             "domain":task.get("domain"),
             "decision":evaluation.get("decision"),
             "source_stats":source_stats,
             "observed_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),
             "version":self.VERSION}
        for key in ("topic_id", "related_entity_id", "question_id", "parent_task_id"):
            if task.get(key):
                rec[key] = task[key]
        with self.path.open("a+",encoding="utf8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                if self._existing(memory_id):
                    return {"memory_id":memory_id, "idempotent":True}
                f.seek(0, 2)
                f.write(json.dumps(rec,ensure_ascii=False)+"\n")
                f.flush()
                self._seen.add(memory_id)
                self._file_size = self.path.stat().st_size
                return rec
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
