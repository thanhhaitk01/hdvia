"""HDVIA research completion ledger.

Records the terminal outcome of bounded autonomous research tasks so later
learning cycles can distinguish completed work from unresolved gaps.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
import hashlib
import json
import os
import fcntl

class ResearchCompletionLedger:
    VERSION = "2.4.4"

    def __init__(self, root):
        self.path = Path(root) / "data" / "warehouse" / "research_completion_ledger.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._latest = {}
        self._record_ids = set()
        self._index_size = -1
        self._load_index()

    def _load_index(self):
        latest = {}
        record_ids = set()
        try:
            raw = self.path.read_text(encoding="utf8") if self.path.exists() else ""
            for line in raw.splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if not isinstance(row, dict):
                    continue
                cid = row.get("completion_id")
                if cid:
                    latest[str(cid)] = row
                rid = row.get("record_id")
                if rid:
                    record_ids.add(str(rid))
            self._index_size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            self._index_size = -1
        self._latest = latest
        self._record_ids = record_ids

    def _completion_id(self, task: Dict[str, Any]) -> str:
        identity = "|".join([
            str(task.get("entity_id") or task.get("entity") or task.get("place") or ""),
            str(task.get("question") or ""),
            str(task.get("domain") or "GENERAL"),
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
        return "rc:"+hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]

    def _state_fingerprint(self, completion_id: str, decision: str, status: str,
                           evidence: Dict[str, Any]) -> str:
        payload = "|".join([
            completion_id,
            decision,
            status,
            str(evidence.get("independent_sources", evidence.get("source_count", 0))),
            json.dumps(evidence.get("source_families", 0), ensure_ascii=False, sort_keys=True),
            str(evidence.get("status") or ""),
        ])
        return "state:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    def _record_id(self, completion_id: str, state_fingerprint: str) -> str:
        return "rcr:" + hashlib.sha256(
            f"{completion_id}|{state_fingerprint}".encode("utf-8")
        ).hexdigest()[:24]

    def get(self, task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Return the latest state for a task, not the first historical transition."""
        cid = self._completion_id(task)
        try:
            current_size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            return None
        if current_size != self._index_size:
            self._load_index()
        return self._latest.get(cid)

    def is_completed(self, task: Dict[str, Any]) -> bool:
        row = self.get(task)
        if not (row and row.get("status")=="COMPLETED" and row.get("decision")=="DONE"):
            return False
        from tourism_temporal_policy import policy_for, review_due
        # Completion of a review is not perpetual validity of a tariff or
        # programme. A held candidate is still held, even within the interval.
        policy=policy_for(task.get("domain"),task.get("question"))
        return not review_due(policy,row.get("observed_at"))

    def mark(self, task: Dict[str, Any], evaluation: Dict[str, Any],
             evidence: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        evidence = evidence or {}
        cid = self._completion_id(task)
        decision = str(evaluation.get("decision") or "ESCALATE").upper()
        status = "COMPLETED" if decision == "DONE" else "OPEN"
        state_fingerprint = self._state_fingerprint(cid, decision, status, evidence)
        record = {
            "completion_id": cid,
            "record_id": self._record_id(cid, state_fingerprint),
            "state_fingerprint": state_fingerprint,
            "task_id": task.get("task_id"),
            "entity_id": task.get("entity_id"),
            "entity": task.get("entity") or task.get("place"),
            "question": task.get("question"),
            "domain": task.get("domain") or "GENERAL",
            "decision": decision,
            "status": status,
            "source_count": evidence.get("independent_sources", evidence.get("source_count", 0)),
            "source_families": evidence.get("source_families", 0),
            "evidence_status": evidence.get("status"),
            "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),
            "version": self.VERSION,
        }
        for key in ("topic_id", "related_entity_id", "question_id", "parent_task_id"):
            if task.get(key):
                record[key] = task[key]
        # Serialize the read/check/append sequence. Without a lock, two
        # concurrent requests can both observe no current row and append the
        # same deterministic record_id with different observed_at timestamps.
        with self.path.open("a+", encoding="utf8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                current_size = self.path.stat().st_size if self.path.exists() else 0
                if current_size != self._index_size:
                    self._load_index()
                latest = self._latest.get(cid)
                # Only a repeated current state is idempotent. A state seen
                # historically may become current again after a contradiction.
                if latest and latest.get("state_fingerprint") == state_fingerprint:
                    return {**latest, "idempotent": True}
                if latest:
                    record["previous_record_id"] = latest.get("record_id")
                    record["record_id"] = self._record_id(cid, state_fingerprint + "|" + str(latest.get("record_id"))) 
                if record["record_id"] in self._record_ids:
                    raise RuntimeError("research transition identity collision")
                f.seek(0, os.SEEK_END)
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
                self._latest[cid] = record
                self._record_ids.add(record["record_id"])
                self._index_size = self.path.stat().st_size
                return record
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

