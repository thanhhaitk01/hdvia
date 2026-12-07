"""HDVIA research completion ledger.

Records the terminal outcome of bounded autonomous research tasks so later
learning cycles can distinguish completed work from unresolved gaps.
"""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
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

    def _completion_id(self, task: Dict[str, Any], *, legacy=False) -> str:
        identity = "|".join([
            str(task.get("entity_id") or task.get("entity") or task.get("place") or ""),
            str(task.get("question") or ""),
            str(task.get("domain") or "GENERAL"),
            str(task.get("candidate_id") or ""),
            str(task.get("identity_resolution_status") or ""),
            str(bool(task.get("curator_approved_for_publication"))),
        ])
        if not legacy and self._typed_scope(task):
            identity = json.dumps([identity, "typed", self._typed_scope(task)], ensure_ascii=False, separators=(",", ":"))
        return "rc:"+hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]

    @staticmethod
    def _typed_scope(task):
        typed = task.get("typed_research_review_required") is True or str(task.get("question_id") or "").startswith("typed-gap-v3:")
        return str(task.get("topic_id") or "") if typed else ""

    def _matching_previous(self, task, cid):
        row = self._latest.get(cid)
        if row is not None:
            return row
        # Reuse old typed history only if it explicitly names this same facet
        # and was recorded as requiring review. Never borrow another facet's
        # completion or untyped evidence.
        scope = self._typed_scope(task)
        if not scope:
            return None
        old = self._latest.get(self._completion_id(task, legacy=True))
        if old and old.get("review_required") is True and old.get("topic_id")==scope:
            return old
        return None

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
        return self._matching_previous(task, cid)

    def is_completed(self, task: Dict[str, Any]) -> bool:
        row = self.get(task)
        done=bool(row and row.get("status") == "COMPLETED" and row.get("decision") == "DONE")
        if task.get("typed_research_review_required") is True:
            return done and row.get("evidence_status")=="CANDIDATE_REVIEW"
        return done

    def mark(self, task: Dict[str, Any], evaluation: Dict[str, Any],
             evidence: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        evidence = evidence or {}
        cid = self._completion_id(task)
        decision = str(evaluation.get("decision") or "ESCALATE").upper()
        status = "COMPLETED" if decision == "DONE" else "OPEN"
        state_fingerprint = self._state_fingerprint(cid, decision, status, evidence)
        observed = datetime.now(timezone.utc)
        typed = bool(task.get("typed_research_review_required") is True or str(task.get("question_id") or "").startswith("typed-gap-v3:"))
        record = {
            "completion_id": cid,
            "record_id": self._record_id(cid, state_fingerprint),
            "state_fingerprint": state_fingerprint,
            "task_id": task.get("task_id"),
            "entity_id": task.get("entity_id"),
            "entity": task.get("entity") or task.get("place"),
            "question": task.get("question"),
            "domain": task.get("domain") or "GENERAL",
            **({"topic_id": task.get("topic_id"), "review_required": True} if typed else {}),
            "decision": decision,
            "status": status,
            "source_count": evidence.get("independent_sources", evidence.get("source_count", 0)),
            "source_families": evidence.get("source_families", 0),
            "evidence_status": evidence.get("status"),
            "observed_at": observed.isoformat(timespec="seconds").replace("+00:00","Z"),
            "version": self.VERSION,
        }
        # Serialize the read/check/append sequence. Without a lock, two
        # concurrent requests can both observe no current row and append the
        # same deterministic record_id with different observed_at timestamps.
        with self.path.open("a+", encoding="utf8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                current_size = self.path.stat().st_size if self.path.exists() else 0
                if current_size != self._index_size:
                    self._load_index()
                latest = self._matching_previous(task, cid)
                if typed:
                    # A real new typed attempt must refresh its cooldown after
                    # 24h, even when the evidence outcome has not changed.
                    # Concurrent duplicate marks still collapse within the window.
                    same=latest and latest.get("state_fingerprint")==state_fingerprint
                    previous=None
                    if same:
                        try:
                            previous=datetime.fromisoformat(latest["observed_at"].replace("Z","+00:00"))
                        except (KeyError,TypeError,ValueError):
                            pass
                    if same and previous is not None and previous.tzinfo is not None and observed-previous<timedelta(hours=24):
                        return {**latest,"idempotent":True}
                    if record["record_id"] in self._record_ids:
                        record["record_id"]=self._record_id(cid,state_fingerprint+"|"+observed.isoformat()+"|"+str((latest or {}).get("record_id","")))
                elif record["record_id"] in self._record_ids:
                    prior = latest if latest and latest.get("record_id") == record["record_id"] else record
                    return {**prior, "idempotent": True}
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

