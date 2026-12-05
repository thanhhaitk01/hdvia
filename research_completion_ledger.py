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
    VERSION = "2.4.2"

    def __init__(self, root):
        self.path = Path(root) / "data" / "warehouse" / "research_completion_ledger.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _completion_id(self, task: Dict[str, Any]) -> str:
        identity = "|".join([
            str(task.get("entity_id") or task.get("entity") or task.get("place") or ""),
            str(task.get("question") or ""),
            str(task.get("domain") or "GENERAL"),
        ])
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
        latest = None
        if not self.path.exists():
            return None
        try:
            for line in self.path.read_text(encoding="utf8").splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict) and row.get("completion_id") == cid:
                    latest = row
        except OSError:
            return None
        return latest

    def is_completed(self, task: Dict[str, Any]) -> bool:
        row = self.get(task)
        return bool(row and row.get("status") == "COMPLETED" and row.get("decision") == "DONE")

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
        # Serialize the read/check/append sequence. Without a lock, two
        # concurrent requests can both observe no current row and append the
        # same deterministic record_id with different observed_at timestamps.
        with self.path.open("a+", encoding="utf8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                f.seek(0)
                latest = None
                already_recorded = False
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(row, dict):
                        continue
                    if row.get("completion_id") == cid:
                        latest = row
                    if row.get("record_id") == record["record_id"]:
                        already_recorded = True
                if already_recorded:
                    prior = latest if latest and latest.get("record_id") == record["record_id"] else record
                    return {**prior, "idempotent": True}
                f.seek(0, os.SEEK_END)
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
                return record
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

