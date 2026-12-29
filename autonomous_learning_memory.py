"""HDVIA 2.2 research-memory: what was tried, what worked, and why."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import json, hashlib, fcntl, os


class AutonomousLearningMemory:
    VERSION="2.4.2"

    def __init__(self,root):
        self.path=Path(root)/"data"/"warehouse"/"research_memory.jsonl"
        self._shared = None
        self._seen = set()
        self._file_size = -1
        if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") != "file":
            from task_checkpoint_store import configured_task_checkpoints
            self._shared = configured_task_checkpoints()
        else:
            self.path.parent.mkdir(parents=True,exist_ok=True)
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
        from research_brain import claim_qualifiers, requested_claim_scopes
        required = requested_claim_scopes(task)
        if required:
            identity=json.dumps(["required-claim-scopes-v1",identity,required],ensure_ascii=False,sort_keys=True)
        qualifiers=claim_qualifiers(task)
        if qualifiers:
            identity=json.dumps(["qualified-scope-v1",identity,qualifiers],ensure_ascii=False,sort_keys=True)
        return "rm:"+hashlib.sha256(identity.encode()).hexdigest()[:24]

    def _existing(self, memory_id):
        try:
            current_size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            return False
        if current_size != self._file_size:
            self._load_index()
        return memory_id in self._seen

    def get_shared(self, task, evaluation):
        """Retrieve the retained decision for an exact research scope in shared QA."""
        from knowledge_ledger import LedgerUnavailable
        if self._shared is None:
            raise LedgerUnavailable("Shared learning memory is not enabled")
        memory_id = self._memory_id(task, evaluation)
        row = self._shared.current("research-memory:" + memory_id)
        if row is None:
            return None
        payload = row["payload"]
        expected = {"memory_id": memory_id, "question": task.get("question"),
                    "entity": task.get("entity_id") or task.get("candidate_id") or task.get("entity"),
                    "candidate_id": task.get("candidate_id"), "domain": task.get("domain"),
                    "decision": evaluation.get("decision")}
        for key in ("topic_id", "related_entity_id", "question_id", "parent_task_id"):
            expected[key] = task.get(key) or None
        from research_brain import claim_qualifiers, requested_claim_scopes
        if (row["revision"] != 1 or payload.get("required_claim_scopes",[])!=requested_claim_scopes(task) or payload.get("claim_qualifiers",{})!=claim_qualifiers(task)
                or any(payload.get(k) != v for k, v in expected.items())
                or "source_stats" not in payload):
            raise LedgerUnavailable("Invalid retained research memory")
        return payload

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
        from research_brain import claim_qualifiers, requested_claim_scopes
        required=requested_claim_scopes(task)
        if required:
            rec["required_claim_scopes"]=required
        qualifiers=claim_qualifiers(task)
        if qualifiers:
            rec["claim_qualifiers"]=qualifiers
        if self._shared is not None:
            from knowledge_ledger import LedgerUnavailable
            existing = self.get_shared(task, evaluation)
            if existing is not None:
                return {"memory_id":memory_id, "idempotent":True}
            result = self._shared.append("research-memory:" + memory_id, rec, expected_revision=0)
            if result == "COMMITTED":
                return rec
            if self.get_shared(task, evaluation) is not None:
                return {"memory_id":memory_id, "idempotent":True}
            raise LedgerUnavailable("Could not confirm research memory write")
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
