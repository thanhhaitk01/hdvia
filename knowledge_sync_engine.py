"""HDVIA 2.2 knowledge-event fan-out into downstream intelligence indexes."""
from __future__ import annotations
from pathlib import Path
import json
import hashlib
import os
import tempfile
from typing import Any, Dict
from knowledge_event_bus import KnowledgeEventBus, event_store_lock, read_event_rows, append_event_row, read_knowledge_events, event_digest

def _dispatch_receipt(event_id, payload, state):
    revision = payload.get("revision")
    ready = state == "READY_FOR_DOWNSTREAM_CONSUMPTION"
    return {"event_id":event_id,"knowledge_id":payload.get("knowledge_id"),
                   "revision":revision if type(revision) is int and revision > 0 else None,
                   "entity_id":payload.get("entity_id"),"topic_id":payload.get("topic_id"),
                   "related_entity_id":payload.get("related_entity_id"),"domain":payload.get("domain"),
                   "status":state,"consumer_confirmed":False,
                   "targets":["KNOWLEDGE_GRAPH","RAG","JOURNEY","MEDIA","CONVERSATION"] if ready else []}


def _matches_checkpoint(row, expected):
    # JSON types matter: in Python True == 1 and 1.0 == 1.
    return (isinstance(row, dict) and type(row.get("revision")) is int
            and row["revision"] == 1 and isinstance(row.get("payload"), dict)
            and row["payload"] == expected and event_digest(row["payload"]) == event_digest(expected))


def matches_ready_dispatch(dispatch, event_id, record):
    return _matches_checkpoint(dispatch, _dispatch_receipt(
        event_id, record, "READY_FOR_DOWNSTREAM_CONSUMPTION"))


def matches_research_record(task, record):
    """Bind a single-subject research selection to the requested qualifiers."""
    from knowledge_claims import explicit_topic_id
    from research_brain import claim_qualifiers, requested_claim_scopes
    if (not explicit_topic_id(task.get("topic_id")) or task.get("related_entity_id")
            or not task.get("question") or not isinstance(record, dict)
            or any(not task.get(k) or task[k] != record.get(k)
                   for k in ("entity_id", "topic_id", "domain"))):
        return False
    try:
        scopes = requested_claim_scopes(task)
        qualifiers = claim_qualifiers(task)
    except ValueError:
        return False
    return ((not scopes or any(s["topic_id"] == task["topic_id"] for s in scopes))
            and all(type(record.get(k)) is type(v) and record[k] == v for k, v in qualifiers.items()))


def _receipt_index(path):
    index = {}
    for existing in read_event_rows(path):
        rid = existing.get("receipt_id")
        if not isinstance(rid, str) or not rid or rid in index:
            raise ValueError("Invalid or duplicate propagation receipt")
        index[rid] = event_digest(existing)
    return index


class KnowledgeSyncEngine:
    VERSION = "2.4.1"
    def __init__(self, root):
        self.root = Path(root)
        self.state = self.root / "data" / "warehouse" / "knowledge_sync_state.json"
        self.catalog_references = self.state.with_name("catalog_reference_index.json")
        self._shared = None
        if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") != "file":
            from task_checkpoint_store import configured_task_checkpoints
            self._shared = configured_task_checkpoints()
        else:
            self.state.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _load_object(path, default):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        if not isinstance(data, dict):
            raise ValueError("Invalid knowledge synchronization document")
        return data

    @staticmethod
    def _atomic_write(path, value):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                    dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(path)
            # Persist the directory entry as well as the file contents.
            descriptor = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _load_state(self):
        return self._load_object(self.state, {"version": self.VERSION,
            "last_event_index": 0, "processed": 0})

    def _reference_index(self):
        return self._load_object(self.catalog_references, {})

    def _propagate_reference(self, event):
        entry = event.get("payload") or {}
        task_id = entry.get("task_id")
        if not task_id or entry.get("status") != "EXACT_TITLE_REVIEW_REQUIRED":
            return
        index = self._reference_index()
        if index.get(task_id) == entry:
            return
        index[task_id] = entry
        self._atomic_write(self.catalog_references, index)

    @staticmethod
    def _reference_key(task_id):
        return "catalog-reference:" + hashlib.sha256(task_id.encode("utf8")).hexdigest()

    @staticmethod
    def _valid_reference(row, task_id, entity_id=None):
        return (isinstance(row, dict) and row.get("task_id") == task_id
                and isinstance(row.get("entity_id"), str) and bool(row["entity_id"])
                and (entity_id is None or row["entity_id"] == entity_id)
                and row.get("status") == "EXACT_TITLE_REVIEW_REQUIRED"
                and row.get("reference_only") is True
                and row.get("claim_verified") is False
                and row.get("publication_authorized") is False
                and type(row.get("revision")) is int and 0 < row["revision"] < 10**16)

    def _check_reference_evidence(self, entry, evidence_id):
        from knowledge_ledger import LedgerUnavailable
        from research_evidence_ledger import ResearchEvidenceLedger
        evidence = ResearchEvidenceLedger(self.root).get_shared(evidence_id)
        if not evidence or not self._valid_reference(entry, entry.get("task_id")):
            raise LedgerUnavailable("Missing or invalid shared reference")
        expected = {"title": entry.get("title"), "page_id": entry.get("page_id"),
                    "revision": entry["revision"], "reference_only": True}
        from research_brain import task_identity
        scope=("entity_id","domain","question","topic_id","related_entity_id","candidate_id")
        if (not isinstance(entry.get("question"),str) or not entry["question"].strip()
                or task_identity(entry)!=entry["task_id"]
                or any(evidence.get(k)!=entry.get(k) for k in scope)
                or evidence.get("observation_scope") or evidence.get("task_qualifiers")
                or evidence.get("entity_id") != entry["entity_id"]
                or evidence.get("domain") != entry.get("domain")
                or evidence.get("source") != "wikipedia"
                or evidence.get("revision_id") != entry["revision"]
                or evidence.get("source_url") != "https://vi.wikipedia.org/w/index.php?oldid=" + str(entry["revision"])
                or evidence.get("value_excerpt") != expected):
            raise LedgerUnavailable("Shared evidence does not match reference scope")

    def _shared_reference(self, task_id):
        from knowledge_ledger import LedgerUnavailable
        checkpoint = self._shared.current(self._reference_key(task_id))
        if checkpoint is None:
            return None
        envelope = checkpoint["payload"]
        entry = envelope.get("entry")
        if not self._valid_reference(entry, task_id):
            raise LedgerUnavailable("Invalid shared reference checkpoint")
        self._check_reference_evidence(entry, envelope.get("evidence_id"))
        return checkpoint

    def stage_shared_catalog_reference(self, entry, evidence_id):
        """Index only a source pointer whose candidate evidence is durable."""
        from knowledge_ledger import LedgerUnavailable
        if self._shared is None:
            raise LedgerUnavailable("Shared reference storage is not enabled")
        task_id = entry.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("Missing reference task")
        self._check_reference_evidence(entry, evidence_id)
        key = self._reference_key(task_id)
        for _ in range(4):
            current = self._shared_reference(task_id)
            revision = current["revision"] if current else 0
            if current:
                old = current["payload"]["entry"]
                if (old["entity_id"] != entry["entity_id"]
                        or any(old.get(k)!=entry.get(k) for k in
                               ("domain","question","question_id","topic_id","related_entity_id","candidate_id","page_id"))):
                    raise LedgerUnavailable("Conflicting reference scope")
                if old["revision"] >= entry["revision"]:
                    return 0
            outcome = self._shared.append(key, {"entry": entry, "evidence_id": evidence_id},
                                          expected_revision=revision)
            if outcome == "COMMITTED":
                return 1
            if outcome == "ALREADY_CURRENT":
                continue
        raise LedgerUnavailable("Shared reference checkpoint contention")

    def _select_shared_reference(self, task_ids, entity_id):
        from knowledge_ledger import LedgerUnavailable
        for task_id in task_ids:
            checkpoint = self._shared_reference(task_id)
            if checkpoint is None:
                continue
            row = checkpoint["payload"]["entry"]
            if not self._valid_reference(row, task_id, entity_id):
                continue
            scope = ["CONVERSATION", task_id, entity_id, row["revision"]]
            receipt_id = "read:" + hashlib.sha256(json.dumps(scope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
            receipt = {"receipt_id": receipt_id, "consumer": "CONVERSATION",
                       "task_id": task_id, "entity_id": entity_id, "revision": row["revision"],
                       "evidence_id": checkpoint["payload"]["evidence_id"],
                       "status": "REFERENCE_SELECTED", "claim_verified": False,
                       "publication_authorized": False}
            key = "reference-consumer:" + receipt_id
            result = self._shared.append(key, receipt, expected_revision=0)
            if result == "COMMITTED":
                return row
            current = self._shared.current(key)
            if current and current["revision"] == 1 and current["payload"] == receipt:
                return row
            raise LedgerUnavailable("Could not confirm shared reference receipt")
        return None

    def catalog_references_for(self, task_ids):
        if self._shared is not None:
            result = []
            for task_id in task_ids:
                checkpoint = self._shared_reference(task_id)
                if checkpoint is not None:
                    result.append(checkpoint["payload"]["entry"])
            return result
        index = self._reference_index()
        return [index[task_id] for task_id in task_ids if task_id in index]

    def select_conversation_reference(self, task_ids, *, entity_id):
        """Record an exact reference selected by the conversation consumer.

        This is not a verified claim, publication, or proof of UI delivery.
        No raw question or user identifier is stored. A receipt is idempotent
        for one task, entity and source revision on the local filesystem.
        """
        if self._shared is not None:
            return self._select_shared_reference(task_ids, entity_id)
        with event_store_lock(self.state.parent):
            index = self._reference_index()
            for task_id in task_ids:
                row = index.get(task_id)
                if not isinstance(row, dict) or row.get("task_id") != task_id:
                    continue
                revision = row.get("revision")
                if (row.get("entity_id") != entity_id
                        or row.get("status") != "EXACT_TITLE_REVIEW_REQUIRED"
                        or row.get("reference_only") is not True
                        or row.get("claim_verified") is not False
                        or row.get("publication_authorized") is not False
                        or type(revision) is not int or not 0 < revision < 10**16):
                    continue
                scope = ["CONVERSATION", task_id, entity_id, revision]
                receipt_id = "read:" + hashlib.sha256(json.dumps(scope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
                out = self.state.with_name("reference_consumer_receipts.jsonl")
                receipt = {"receipt_id": receipt_id, "consumer": "CONVERSATION",
                           "task_id": task_id, "entity_id": entity_id,
                           "revision": revision, "status": "REFERENCE_SELECTED",
                           "claim_verified": False, "publication_authorized": False}
                for existing in read_event_rows(out):
                    if existing.get("receipt_id") == receipt_id:
                        if existing != receipt:
                            raise ValueError("Conflicting reference consumer receipt")
                        return row
                append_event_row(out, receipt)
                return row
            return None

    def _propagate(self, event, *, receipt_index=None):
        """Append an explicit downstream propagation receipt for verified knowledge.

        The receipt is intentionally append-only and does not pretend to be a live
        index implementation. Downstream engines can consume it idempotently.
        """
        from knowledge_claims import has_public_evidence
        payload = event.get("payload") or {}
        revision = payload.get("revision")
        exact_revision = type(revision) is int and revision > 0
        # A saved research record may still be AWAITING_SCOPE_REVIEW. An
        # update notification is also not a complete source-backed claim.
        # Neither is proof of readiness or consumption by any downstream engine.
        ready = (event.get("type") == "KNOWLEDGE_VERIFIED" and exact_revision
                 and has_public_evidence(payload))
        state = ("READY_FOR_DOWNSTREAM_CONSUMPTION" if ready else
                 "UPDATE_NOTIFICATION_ONLY" if event.get("type") == "KNOWLEDGE_UPDATED"
                 else "HOLD_SCOPE_OR_REVISION_REVIEW")
        record = {
            "event_id": event.get("event_id"), "knowledge_id": payload.get("knowledge_id"),
            "entity": payload.get("entity"), "domain": payload.get("domain"),
            "entity_id": payload.get("entity_id"), "topic_id": payload.get("topic_id"),
            "related_entity_id": payload.get("related_entity_id"),
            "revision": revision if exact_revision else None,
            "publication_status": payload.get("publication_status"),
            "verified_at": event.get("created_at") if ready else None,
            "targets": ["KNOWLEDGE_GRAPH", "RAG", "JOURNEY", "MEDIA", "CONVERSATION"] if ready else [],
            "status": state, "consumer_confirmed": False,
        }
        out = self.root / "data" / "warehouse" / "downstream_propagation_receipts.jsonl"
        receipt_id = "rcpt:" + str(event.get("event_id") or "")
        record["receipt_id"] = receipt_id
        if receipt_index is None:
            receipt_index = _receipt_index(out)
        digest = event_digest(record)
        if receipt_id in receipt_index:
            if receipt_index[receipt_id] != digest:
                raise ValueError("Conflicting propagation receipt")
            return
        append_event_row(out, record)
        receipt_index[receipt_id] = digest

    def _dispatch_shared_event(self, item):
        from knowledge_claims import has_public_evidence
        from knowledge_ledger import LedgerUnavailable, configured_postgres
        event = item["payload"]
        kind, payload = event.get("type"), event.get("payload")
        if kind not in {"KNOWLEDGE_VERIFIED", "KNOWLEDGE_UPDATED"} or not isinstance(payload, dict):
            raise LedgerUnavailable("Invalid shared event payload")
        event_id = KnowledgeEventBus.identity(kind, payload)
        if event.get("event_id") != event_id or item["task_key"] != "knowledge-event:" + event_id:
            raise LedgerUnavailable("Invalid shared event identity")
        claim_id, revision = payload.get("knowledge_id"), payload.get("revision")
        ready = False
        state = "UPDATE_NOTIFICATION_ONLY" if kind == "KNOWLEDGE_UPDATED" else "HOLD_SCOPE_OR_REVISION_REVIEW"
        if kind == "KNOWLEDGE_VERIFIED" and type(revision) is int and revision > 0 and isinstance(claim_id, str) and claim_id and has_public_evidence(payload):
            current = configured_postgres().current(claim_id)
            ready = current == payload and has_public_evidence(current)
            if ready:
                state = "READY_FOR_DOWNSTREAM_CONSUMPTION"
            elif current and current["revision"] >= revision:
                state = "SUPERSEDED_OR_REVOKED_OR_CONFLICT"
            else:
                # An out-of-order event must remain pending for recovery.
                return "DEFERRED"
        receipt = _dispatch_receipt(event_id, payload, state)
        key = "knowledge-dispatch:" + event_id
        outcome = self._shared.append(key, receipt, expected_revision=0)
        if outcome == "COMMITTED":
            return "COMMITTED"
        else:
            existing = self._shared.current(key)
            if not _matches_checkpoint(existing, receipt):
                raise LedgerUnavailable("Could not confirm dispatch receipt")
        return "ALREADY_DISPATCHED"

    # This checkpoint is scheduling metadata only. Dispatch receipts remain
    # the sole acknowledgement, and the cursor never grants publication.
    REPLAY_CURSOR_KEY = "knowledge-replay-cursor:v1"
    REPLAY_CURSOR_SCHEMA = "HDVIA_SHARED_REPLAY_CURSOR_V1"

    def _read_replay_cursor(self):
        import re
        from knowledge_ledger import LedgerUnavailable
        row = self._shared.current(self.REPLAY_CURSOR_KEY)
        if row is None:
            return 0, None
        revision, payload = row.get("revision"), row.get("payload")
        if (type(revision) is not int or not 1 <= revision < 2147483647
                or not isinstance(payload, dict)
                or set(payload) != {"schema", "after_key"}
                or payload["schema"] != self.REPLAY_CURSOR_SCHEMA):
            raise LedgerUnavailable("Invalid shared replay cursor checkpoint")
        key = payload["after_key"]
        if key is not None and (not isinstance(key, str) or not re.fullmatch(
                r"knowledge-event:evt:[0-9a-f]{24}", key)):
            raise LedgerUnavailable("Invalid shared replay cursor key")
        return revision, key

    def _write_replay_cursor(self, revision, previous, next_key):
        from knowledge_ledger import LedgerUnavailable
        if next_key == previous:
            return "UNCHANGED"
        result = self._shared.append(self.REPLAY_CURSOR_KEY,
            {"schema": self.REPLAY_CURSOR_SCHEMA, "after_key": next_key},
            expected_revision=revision)
        if result == "COMMITTED":
            return "ADVANCED" if next_key is not None else "WRAPPED"
        if result in {"STALE_REVISION", "ALREADY_CURRENT"}:
            # Another worker advanced the hint. Do not overwrite its
            # revision or retry the metadata write in this replay.
            return "CONCURRENT"
        raise LedgerUnavailable("Could not confirm shared replay cursor")

    REPLAY_DISPATCH_BUDGET = 100
    REPLAY_HEAD_QUOTA = 50
    REPLAY_PAGE_BUDGET = 4

    def _sync_shared(self):
        """Recheck the head while reserving capacity for a saved tail cursor.

        A saturated head cannot spend the entire dispatch budget once a
        rotation is active. Unused tail capacity is returned to the buffered
        head on wrap, without acknowledging or selecting any event twice.
        The cursor remains a scheduling hint, never a dispatch receipt.
        """
        processed = attempted = deferred = scanned = 0
        cursor_status = "NOT_NEEDED"
        cursor_revision = None
        previous = None
        tail_exhausted = False
        pages = 1

        def consume(items, attempt_cap):
            nonlocal processed, attempted, deferred, scanned
            examined = 0
            last = None
            for item in items:
                if attempted >= attempt_cap:
                    break
                outcome = self._dispatch_shared_event(item)
                scanned += 1
                examined += 1
                last = item["task_key"]
                if outcome == "DEFERRED":
                    deferred += 1
                else:
                    attempted += 1
                    if outcome == "COMMITTED":
                        processed += 1
            return examined, last

        head = self._shared.pending_knowledge_events()
        if len(head) == 100:
            # A full head is a lower bound on load, not proof that more
            # events exist. Save a hint even if every head item is ready.
            cursor_revision, previous = self._read_replay_cursor()
        head_cap = (self.REPLAY_HEAD_QUOTA if previous is not None
                    else self.REPLAY_DISPATCH_BUDGET)
        head_examined, cursor = consume(head, head_cap)
        head_attempts = attempted
        tail_attempts = 0
        wrap_fill_attempts = 0
        last_page_full = len(head) == 100

        if len(head) == 100 and attempted < self.REPLAY_DISPATCH_BUDGET:
            # Only skip forward for this scan; the pending predicate and
            # the next head/wrap continue to cover unacknowledged keys.
            if previous is not None and previous > cursor:
                cursor = previous
            tail_start = cursor
            for _ in range(self.REPLAY_PAGE_BUDGET - 1):
                pending = self._shared.pending_knowledge_events(after_key=cursor)
                pages += 1
                before = attempted
                examined, last = consume(pending, self.REPLAY_DISPATCH_BUDGET)
                tail_attempts += attempted - before
                if last is not None:
                    cursor = last
                last_page_full = len(pending) == 100
                tail_exhausted = not last_page_full and examined == len(pending)
                if attempted == self.REPLAY_DISPATCH_BUDGET or tail_exhausted:
                    break

            if tail_exhausted and attempted < self.REPLAY_DISPATCH_BUDGET:
                # Only buffered head items below the initial tail boundary
                # were skipped. Never re-examine a row from the tail scan.
                remainder = [item for item in head[head_examined:]
                             if item["task_key"] <= tail_start]
                before = attempted
                consume(remainder, self.REPLAY_DISPATCH_BUDGET)
                wrap_fill_attempts = attempted - before

        if cursor_revision is not None:
            next_key = None if tail_exhausted else cursor
            cursor_status = self._write_replay_cursor(cursor_revision, previous, next_key)
        return {"ok":True,"version":self.VERSION,"processed":processed,
                "pending_scanned":scanned,"pending_deferred":deferred,
                "dispatch_attempts":attempted,"pages_scanned":pages,
                "head_dispatch_attempts":head_attempts,
                "tail_dispatch_attempts":tail_attempts,
                "wrap_fill_attempts":wrap_fill_attempts,
                "tail_quota_reserved":previous is not None,
                "scan_budget_reached":pages == self.REPLAY_PAGE_BUDGET
                                      and last_page_full and attempted < self.REPLAY_DISPATCH_BUDGET,
                "replay_cursor_status":cursor_status,
                "shared":True,"consumer_confirmed":False}

    def confirm_research_consumption(self, task, promotion, sync):
        """Exercise the real local synthesizer on the exact published revision.

        Shared mode records selection through the existing consumer checkpoint.
        It is NOT a full conversation retest, UI delivery, or factual approval.
        No provider requests and no changes to source/curator authority.
        """
        from knowledge_claims import has_public_evidence
        from knowledge_lifecycle_policy import classify
        record = promotion.get("record") or {}
        status = {"status":"WAITING_CONSUMER","consumer_confirmed":False,
                  "quality_gap_closed":False}
        if (self._shared is None or sync.get("ok") is not True
                or not (promotion.get("promoted") is True or promotion.get("reason") == "ALREADY_CURRENT")
                or not has_public_evidence(record)
                or classify(task.get("domain"),task.get("question"))["review_interval_hours"] is not None):
            return status
        if not matches_research_record(task, record):
            return status
        from knowledge_ledger import configured_postgres, LedgerUnavailable
        kid, revision = record.get("knowledge_id"), record.get("revision")
        if not isinstance(kid,str) or type(revision) is not int or revision < 1:
            return status
        try:
            if configured_postgres().current(kid) != record:
                return {**status,"status":"CURRENT_REVISION_MISMATCH"}
            event_id=KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED",record)
            dispatch=self._shared.current("knowledge-dispatch:"+event_id)
            if not matches_ready_dispatch(dispatch,event_id,record):
                return status
            from knowledge_recognition import recognize
            from knowledge_cognition import plan_query, synthesize, answer_scoped_qa
            from cognitive_evidence_bridge import exact_claim_revisions, typed_review
            recognition=recognize(task["question"])
            entities=recognition.get("entities",[])
            if len(entities)!=1 or entities[0].get("entity_id")!=task["entity_id"]:
                return {**status,"status":"HOLD_CONSUMER_IDENTITY"}
            # Only explicit isolated QA uses the bounded end-to-end trial;
            # other established transports retain their current authority.
            if os.environ.get("VERCEL_ENV")=="qa":
                result=answer_scoped_qa(task["question"],recognition,task["domain"])
                if not result or result.get("cognition",{}).get("action")!="LOOKUP":
                    return {**status,"status":"HOLD_CONSUMER_SCOPE"}
                trial=result.get("scoped_read_trial") or {}
                if trial.get("planning_and_synthesis_same_generation") is not True:
                    return {**status,"status":"CONSUMER_CHECK_UNAVAILABLE"}
            else:
                plan=plan_query(task["question"],recognition,task["domain"])
                if not plan or plan.get("action")!="LOOKUP":
                    return {**status,"status":"HOLD_CONSUMER_SCOPE"}
                result=synthesize(plan)
                trial={}
            selected=any(e.get("entity_id")==task["entity_id"] and e.get("claim_key")==task["topic_id"]
                         and e.get("status")=="VERIFIED"
                         and not e.get("regional_context_only") and not e.get("background_only")
                         and (exact_claim_revisions(e) or {}).get(kid)==revision
                         for e in result.get("knowledge_evidence",[]) if isinstance(e,dict))
            if not selected:
                return {**status,"status":"CONSUMER_NOT_SELECTED"}
            review=typed_review(result)
            if (review.get("identity_scope_unresolved") or review.get("time_scope_unresolved")
                    or not any(row["entity_id"]==task["entity_id"] and row["topic_id"]==task["topic_id"]
                               and row["state"] in {"TRACEABLE","PARTIAL_TRACEABLE"}
                               for row in review.get("matrix",[]))):
                return {**status,"status":"HOLD_CONSUMER_SCOPE"}
            # Verify a durable selection by the real synthesizer, not just the
            # presence of matching text or a dispatch in a returned envelope.
            expected=_selection_receipt("COGNITION_FACET",kid,revision,task["entity_id"],task["topic_id"],event_id)
            if not _matches_checkpoint(self._shared.current("knowledge-consumer:"+expected["receipt_id"]),expected):
                return {**status,"status":"WAITING_CONSUMER"}
            # A later revision must not be acknowledged as this selection.
            if configured_postgres().current(kid)!=record:
                return {**status,"status":"CURRENT_REVISION_MISMATCH"}
            covered={(r["entity_id"],r["topic_id"]) for r in review.get("matrix",[]) if r["state"]=="TRACEABLE"}
            complete=review["status"]=="TRACEABLE_SCOPE" and all(
                (s["entity_id"],s["topic_id"]) in covered for s in task.get("required_claim_scopes") or [])
            return {**status,"status":"SELECTED_FOR_SYNTHESIS",
                    "read_mode":trial.get("mode","EXISTING_AUTHORITY"),
                    "consumer_confirmed":True,"knowledge_id":kid,"revision":revision,
                    "entity_id":task["entity_id"],"topic_id":task["topic_id"],
                    "dispatch_event_id":event_id,"complete_traceable_scope":complete}
        except (LedgerUnavailable, ValueError, OSError):
            return {**status,"status":"CONSUMER_CHECK_UNAVAILABLE"}

    def sync(self) -> Dict[str, Any]:
        if self._shared is not None:
            return self._sync_shared()
        event_path = self.root / "data" / "warehouse" / "knowledge_events.jsonl"
        with event_store_lock(self.state.parent):
            if not event_path.exists() and not self.state.exists():
                return {"ok": True, "version": self.VERSION, "processed": 0, "reason": "NO_EVENTS"}
            lines = read_knowledge_events(event_path)
            st = self._load_state()
            start = st.get("last_event_index", 0)
            total = st.get("processed", 0)
            if (type(start) is not int or type(total) is not int
                    or not 0 <= start <= len(lines) or not 0 <= total <= start):
                raise ValueError("Invalid knowledge synchronization checkpoint")
            # Pin the previously consumed event, so a valid but replaced
            # history cannot silently resume at the wrong position. Old
            # checkpoints without an anchor are migrated on the next sync.
            anchor = event_digest(lines[start - 1]) if start else None
            if "last_event_digest" in st and st["last_event_digest"] != anchor:
                raise ValueError("Knowledge synchronization checkpoint anchor mismatch")
            # Under the same event-store lock, read receipts once per replay.
            # Update the in-memory index only after each durable append; a
            # crash before checkpoint commit is safe to replay.
            receipt_index = None
            processed = 0
            for idx, event in enumerate(lines[start:], start=start):
                if event.get("type") == "CATALOG_REFERENCE_REVIEWED":
                    self._propagate_reference(event)
                    processed += 1
                elif event.get("type") in {"KNOWLEDGE_VERIFIED", "KNOWLEDGE_UPDATED"}:
                    if receipt_index is None:
                        out = self.state.with_name("downstream_propagation_receipts.jsonl")
                        receipt_index = _receipt_index(out)
                    self._propagate(event, receipt_index=receipt_index)
                    processed += 1
                # Unknown event kinds are intentionally ignored, not retried.
                st["last_event_index"] = idx + 1
            st["processed"] = total + processed
            st["last_event_digest"] = event_digest(lines[-1]) if lines else None
            st["version"] = self.VERSION
            # Checkpoint advances only after durable, idempotent writes.
            self._atomic_write(self.state, st)
            return {"ok": True, "version": self.VERSION, "processed": processed,
                    "total_processed": st["processed"], "last_event_index": st["last_event_index"]}


def _selection_receipt(consumer, kid, revision, entity_id, topic_id, event_id):
    scope = [consumer, kid, revision, entity_id, topic_id, bool(event_id)]
    receipt_id = "select:" + hashlib.sha256(json.dumps(scope, ensure_ascii=False, separators=(",", ":")).encode("utf8")).hexdigest()
    return {"receipt_id":receipt_id,"consumer":consumer,"knowledge_id":kid,
               "revision":revision,"entity_id":entity_id,"topic_id":topic_id,
               "status":"SELECTED_FOR_SYNTHESIS","dispatch_event_id":event_id,
               "ui_delivery_confirmed":False}


def confirm_cognition_selection(entity_id, topic_id, fact, *, consumer="COGNITION_FACET"):
    """Record exact claim selection by the real facet synthesizer in isolated QA.

    A selection is not proof that the answer reached a user or that another
    downstream engine consumed it. Revalidate current scope/revision before
    acknowledging; do not persist the question, answer, or user identifier.
    """
    if consumer not in {"COGNITION_FACET","COGNITION_RELATION","COGNITION_EXPLANATION","COGNITION_COMPARISON"}:
        raise ValueError("Invalid cognition consumer")
    if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") == "file":
        return True
    from knowledge_claims import has_public_evidence
    from knowledge_ledger import LedgerUnavailable, configured_postgres
    from task_checkpoint_store import configured_task_checkpoints
    ids = fact.get("claim_ids") or []
    revisions = fact.get("claim_revisions") or []
    if not ids:
        return not revisions and not fact.get("source_urls")
    from cognitive_evidence_bridge import exact_claim_revisions
    if not exact_claim_revisions(fact):
        return False
    # The manual independent retest is offline and read-only. Revalidate
    # selected revisions against its frozen, pre-read ledger and dispatch
    # view instead of opening a socket or creating a consumption receipt.
    from qa.frozen_answer_scope import frozen_selection
    decision = frozen_selection(entity_id, topic_id, revisions)
    if decision is not None:
        return decision
    store = configured_task_checkpoints()
    ledger = configured_postgres()
    receipts = []
    for ref in revisions:
        kid, revision = ref.get("knowledge_id"), ref.get("revision")
        if type(revision) is not int or revision < 1 or not isinstance(kid, str):
            return False
        row = ledger.current(kid)
        if (not row or row.get("revision") != revision
                or row.get("entity_id") != entity_id or row.get("topic_id") != topic_id
                or not has_public_evidence(row)):
            return False
        event_id = KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED", row)
        dispatch = store.current("knowledge-dispatch:" + event_id)
        # Previously reviewed imported claims may not have a dispatch event.
        # Record only what is actually observed, never invent a handoff.
        if dispatch is not None and not matches_ready_dispatch(dispatch, event_id, row):
            return False
        receipt = _selection_receipt(consumer, kid, revision, entity_id, topic_id, event_id if dispatch else None)
        receipts.append(receipt)
    for receipt in receipts:
        key = "knowledge-consumer:" + receipt["receipt_id"]
        outcome = store.append(key, receipt, expected_revision=0)
        if outcome != "COMMITTED":
            current = store.current(key)
            if not _matches_checkpoint(current, receipt):
                raise LedgerUnavailable("Could not confirm selected claim receipt")
    return True
