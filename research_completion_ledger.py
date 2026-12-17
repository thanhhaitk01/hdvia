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
    VERSION = "2.4.4"

    def __init__(self, root):
        self.path = Path(root) / "data" / "warehouse" / "research_completion_ledger.jsonl"
        self._shared = None
        self._latest = {}
        self._record_ids = set()
        self._index_revision = None
        if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") != "file":
            # Explicit shared mode must not silently read or write local files.
            from task_checkpoint_store import configured_task_checkpoints
            self._shared = configured_task_checkpoints()
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._load_index()

    @staticmethod
    def _stat_revision(stat):
        return (stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)

    def _file_revision(self):
        try:
            return self._stat_revision(self.path.stat())
        except FileNotFoundError:
            return ()

    def _load_index(self):
        """Never advance past corrupt history or cache a different file revision."""
        latest = {}
        record_ids = set()
        try:
            revision=self._file_revision()
            if revision:
                with self.path.open("r",encoding="utf8") as stream:
                    if self._stat_revision(os.fstat(stream.fileno()))!=revision:
                        raise ValueError("Research completion file replaced")
                    raw=stream.read()
                    if self._stat_revision(os.fstat(stream.fileno()))!=revision:
                        raise ValueError("Research completion file changed")
            else:
                raw=""
            if self._file_revision()!=revision:
                raise ValueError("Research completion file changed")
            if raw and not raw.endswith("\n"):
                raise ValueError("Incomplete research completion record")
            for line in raw.splitlines():
                if not line.strip():
                    continue
                row=json.loads(line)
                if (not isinstance(row,dict)
                        or not isinstance(row.get("completion_id"),str) or not row["completion_id"]
                        or not isinstance(row.get("record_id"),str) or not row["record_id"]
                        or row.get("status") not in {"OPEN","COMPLETED"}):
                    raise ValueError("Invalid research completion record")
                # Preserve historical replay order, including legacy duplicate IDs.
                latest[row["completion_id"]]=row
                record_ids.add(row["record_id"])
        except (OSError,ValueError):
            self._index_revision=None
            self._latest={}
            self._record_ids=set()
            raise ValueError("Research completion journal unavailable or invalid") from None
        self._latest=latest
        self._record_ids=record_ids
        self._index_revision=revision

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
        if task.get("required_claim_scopes"):
            from research_brain import requested_claim_scopes
            identity = json.dumps(["required-claim-scopes-v1", identity, requested_claim_scopes(task)],
                                  ensure_ascii=False, sort_keys=True)
        from research_brain import claim_qualifiers
        qualifiers=claim_qualifiers(task)
        if qualifiers:
            identity=json.dumps(["qualified-scope-v1",identity,qualifiers],ensure_ascii=False,sort_keys=True)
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
        if self._shared is not None:
            return self._shared_current(cid)[1]
        if self._file_revision()!=self._index_revision:
            self._load_index()
        return self._latest.get(cid)

    def _shared_current(self, cid):
        from knowledge_ledger import LedgerUnavailable
        checkpoint = self._shared.current("completion:" + cid)
        if checkpoint is None:
            return 0, None
        row = checkpoint["payload"]
        if (row.get("completion_id") != cid
                or row.get("status") not in {"OPEN", "COMPLETED"}
                or not isinstance(row.get("record_id"), str)
                or not isinstance(row.get("state_fingerprint"), str)):
            raise LedgerUnavailable("Invalid shared completion checkpoint")
        return checkpoint["revision"], row

    def _mark_shared(self, cid, record):
        from knowledge_ledger import LedgerUnavailable
        for _ in range(4):
            revision, latest = self._shared_current(cid)
            if latest and latest.get("state_fingerprint") == record["state_fingerprint"]:
                return {**latest, "idempotent": True}
            candidate = dict(record)
            if latest:
                candidate["previous_record_id"] = latest["record_id"]
                candidate["record_id"] = self._record_id(
                    cid, record["state_fingerprint"] + "|" + latest["record_id"])
            result = self._shared.append("completion:" + cid, candidate,
                                         expected_revision=revision)
            if result == "COMMITTED":
                return candidate
            if result == "ALREADY_CURRENT":
                return {**candidate, "idempotent": True}
            # Another writer won. Re-read before attempting the next revision.
        raise LedgerUnavailable("Shared completion checkpoint contention")

    def attempt_key(self, task):
        return "research-attempt:" + self._completion_id(task)

    @staticmethod
    def attempt_time(checkpoint, key):
        from knowledge_ledger import LedgerUnavailable
        if checkpoint is None:
            return None
        row=checkpoint["payload"]
        if (row.get("attempt_key")!=key or row.get("attempt_number")!=checkpoint["revision"]
                or row.get("status")!="STARTED_NOT_COMPLETED"):
            raise LedgerUnavailable("Invalid retained attempt")
        try:
            stamp=datetime.fromisoformat(row["started_at"].replace("Z","+00:00"))
            if stamp.tzinfo is None:
                raise ValueError("Missing attempt timezone")
            return stamp
        except (KeyError,AttributeError,ValueError):
            raise LedgerUnavailable("Invalid retained attempt time") from None

    def begin_shared_attempt(self, task, *, enforce_cooldown=False, max_attempts=None):
        """Record attempt start before provider access, not evidence or completion.

        Caller holds the per-task execution guard. A crashed attempt remains
        visible to the recovery lane, even if no outcome was persisted.
        """
        from knowledge_ledger import LedgerUnavailable
        if self._shared is None:
            raise LedgerUnavailable("Shared attempt tracking unavailable")
        key=self.attempt_key(task)
        checkpoint=self._shared.current(key)
        previous=self.attempt_time(checkpoint,key)
        now=datetime.now(timezone.utc)
        if enforce_cooldown and previous and previous>now-timedelta(hours=1):
            return False
        revision=checkpoint["revision"] if checkpoint else 0
        if max_attempts is not None and revision >= max_attempts:
            return False
        row={"attempt_key":key,"attempt_number":revision+1,
             "status":"STARTED_NOT_COMPLETED","started_at":now.isoformat(timespec="microseconds")}
        if self._shared.append(key,row,expected_revision=revision)!="COMMITTED":
            raise LedgerUnavailable("Could not confirm research attempt")
        return True

    def is_completed(self, task: Dict[str, Any]) -> bool:
        row = self.get(task)
        if not (row and row.get("status")=="COMPLETED" and row.get("decision")=="DONE"):
            return False
        from knowledge_lifecycle_policy import source_review_due
        # A task-completion timestamp controls rescheduling only, not factual
        # freshness or authority to publish. Reopen every dynamic domain.
        return not source_review_due(task.get("domain"),task.get("question"),row.get("observed_at"))

    def pending_quality_review(self, task: Dict[str, Any]):
        """A completed collection is not a current, accepted answer.

        Keep the completion ID and exact scope; legacy completions without a
        quality state need review as well. No writes, new fetch or implicit
        permission. Dynamic scheduling remains governed by is_completed.
        """
        row=self.get(task)
        if not row:
            return None
        state=row.get("quality_state")
        completed = row.get("status")=="COMPLETED" and row.get("decision")=="DONE"
        # Open research and curator review can coexist: retain the review
        # without making an unfinished research task look completed.
        open_curator = row.get("status")=="OPEN" and state=="WAITING_CURATOR"
        # A supervised catalog attempt with missing evidence must reach the
        # independent review lane too. It is still OPEN, not completed.
        gap_key=task.get("recognition_gap_key")
        catalog_open=(row.get("status")=="OPEN"
                      and state=="EVIDENCE_INCOMPLETE"
                      and isinstance(gap_key,str) and gap_key.startswith("gap:")
                      and task.get("question_id")==gap_key
                      and task.get("identity_resolution_status")=="UNRESOLVED"
                      and task.get("curator_approved_for_publication") is False)
        if not (completed or open_curator or catalog_open):
            return None
        actions={
            "WAITING_CURATOR":"REVIEW_EXACT_CANDIDATE",
            "EVIDENCE_INCOMPLETE":"REVIEW_MISSING_EVIDENCE",
            "WAITING_PUBLICATION":"REVIEW_PUBLICATION_HOLD",
            "WAITING_PUBLICATION_OR_SYNC":"REVIEW_PUBLICATION_AND_SYNC",
            "WAITING_ACTUAL_ANSWER_RETEST":"RETEST_EXACT_PUBLISHED_ANSWER",
            "WAITING_FULL_ANSWER_RETEST":"RETEST_EXACT_PUBLISHED_ANSWER",
            "WAITING_REMAINING_SCOPE":"REVIEW_MISSING_SCOPE",
        }
        return {"completion_id":row["completion_id"],"record_id":row["record_id"],
                "task_id":task.get("task_id"),"entity_id":task.get("entity_id"),
                "question":task.get("question"),"domain":task.get("domain"),
                "topic_id":task.get("topic_id"),
                "required_claim_scopes":task.get("required_claim_scopes") or [],
                "quality_state":state or "LEGACY_COMPLETION_UNREVIEWED",
                "next_action":actions.get(state,"REVIEW_LEGACY_COMPLETION"),
                "consumer_check":row.get("consumer_check") or {},
                "reference_review_locator":row.get("reference_review_locator"),
                **({"official_metadata_evidence_ids":row["official_metadata_evidence_ids"]}
                   if row.get("official_metadata_evidence_ids") else {}),
                "review_only":True,"execution_authorized":False,
                "source_read_authorized":False,"publication_authorized":False,
                "quality_gap_closed":False}

    def mark(self, task: Dict[str, Any], evaluation: Dict[str, Any],
             evidence: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        evidence = evidence or {}
        cid = self._completion_id(task)
        decision = str(evaluation.get("decision") or "ESCALATE").upper()
        status = "COMPLETED" if decision == "DONE" else "OPEN"
        state_fingerprint = self._state_fingerprint(cid, decision, status, evidence)
        rejections = evidence.get("task_scope_rejections") or {}
        # Research completion and response quality are independent. Include
        # the stage in the state identity so later consumer acknowledgement
        # cannot be discarded as an identical research completion.
        quality_state = evaluation.get("quality_state")
        consumer_check = evaluation.get("consumer_check") or {}
        locator = evaluation.get("reference_review_locator")
        if locator is not None:
            fields=("task_id","entity_id","question","domain")
            if (quality_state!="WAITING_CURATOR" or not isinstance(locator,dict)
                    or set(locator)!=set(fields+("revision","source_url"))
                    or any(not isinstance(task.get(k),str) or not task[k] or locator.get(k)!=task[k] for k in fields)
                    or type(locator.get("revision")) is not int or not 0<locator["revision"]<10**16
                    or locator.get("source_url")!="https://vi.wikipedia.org/w/index.php?oldid="+str(locator["revision"])):
                raise ValueError("Invalid retained reference review locator")
        if quality_state is not None:
            allowed = {"WAITING_CURATOR","EVIDENCE_INCOMPLETE","WAITING_PUBLICATION",
                       "WAITING_ACTUAL_ANSWER_RETEST","WAITING_PUBLICATION_OR_SYNC",
                       "WAITING_FULL_ANSWER_RETEST","WAITING_REMAINING_SCOPE"}
            if quality_state not in allowed:
                raise ValueError("Invalid research quality state")
            receipt = {k:consumer_check[k] for k in ("status","consumer_confirmed","knowledge_id",
                       "revision","entity_id","topic_id","dispatch_event_id","complete_traceable_scope","read_mode")
                       if k in consumer_check}
            state_fingerprint = "state:" + hashlib.sha256(json.dumps(
                [state_fingerprint,quality_state,receipt],sort_keys=True,ensure_ascii=False
            ).encode("utf-8")).hexdigest()[:24]
        if locator is not None:
            state_fingerprint = "state:" + hashlib.sha256(json.dumps(
                [state_fingerprint,locator],sort_keys=True,ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
        metadata_ids=evaluation.get("official_metadata_evidence_ids") or []
        if (not isinstance(metadata_ids,list) or len(metadata_ids)>4 or any(
                not isinstance(eid,str) or len(eid)!=32 or not eid.startswith("evc:")
                or any(c not in "0123456789abcdef" for c in eid[4:]) for eid in metadata_ids)
                or len(set(metadata_ids))!=len(metadata_ids)):
            raise ValueError("Invalid official metadata evidence IDs")
        if metadata_ids:
            metadata_ids=sorted(metadata_ids)
            state_fingerprint="state:"+hashlib.sha256(json.dumps(
                [state_fingerprint,metadata_ids],separators=(",",":")).encode("utf8")).hexdigest()[:24]
        from adaptive_research_policy import source_families
        failed = source_families(evidence.get("adaptive_failed_families"))
        if failed or rejections:
            state_fingerprint = "state:" + hashlib.sha256(json.dumps(
                [state_fingerprint, failed, rejections], sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()[:24]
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
        if failed:
            record["adaptive_failed_families"] = failed
        if rejections:
            record["task_scope_rejections"] = rejections
        if quality_state is not None:
            record.update(quality_state=quality_state,quality_gap_closed=False,consumer_check=receipt)
        if locator is not None:
            record["reference_review_locator"]=dict(locator)
        if metadata_ids:
            record["official_metadata_evidence_ids"]=metadata_ids
        if task.get("required_claim_scopes"):
            from research_brain import requested_claim_scopes
            record["required_claim_scopes"]=requested_claim_scopes(task)
        for key in ("topic_id", "related_entity_id", "question_id", "parent_task_id"):
            if task.get(key):
                record[key] = task[key]
        if self._shared is not None:
            return self._mark_shared(cid, record)
        # Serialize the read/check/append sequence. Without a lock, two
        # concurrent requests can both observe no current row and append the
        # same deterministic record_id with different observed_at timestamps.
        with self.path.open("a+", encoding="utf8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                current_revision=self._file_revision()
                if current_revision!=self._stat_revision(os.fstat(f.fileno())):
                    raise ValueError("Research completion file replaced before append")
                if current_revision!=self._index_revision:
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
                self._index_revision = self._stat_revision(os.fstat(f.fileno()))
                return record
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

