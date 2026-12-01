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

class ResearchCompletionLedger:
    VERSION = "2.4.0"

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

    def get(self, task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        cid = self._completion_id(task)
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
                    return row
        except OSError:
            return None
        return None

    def is_completed(self, task: Dict[str, Any]) -> bool:
        row = self.get(task)
        return bool(row and row.get("status") == "COMPLETED" and row.get("decision") == "DONE")

    def mark(self, task: Dict[str, Any], evaluation: Dict[str, Any],
             evidence: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        evidence = evidence or {}
        cid = self._completion_id(task)
        decision = str(evaluation.get("decision") or "ESCALATE").upper()
        status = "COMPLETED" if decision == "DONE" else "OPEN"
        record = {
            "completion_id": cid,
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
        existing = self.get(task)
        if existing:
            if (existing.get("decision"), existing.get("status")) == (decision, status):
                return {**existing, "idempotent": True}
        with self.path.open("a", encoding="utf8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

