"""HDVIA 2.2 append-only knowledge events for module synchronization."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import json, hashlib, os, fcntl, time
from contextlib import contextmanager

@contextmanager
def event_store_lock(directory):
    """One bounded same-host lock for publisher and checkpoint consumers."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "knowledge_events.lock").open("a+b") as lock:
        deadline = time.monotonic() + 5.0
        while True:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Knowledge event store is busy")
                time.sleep(0.025)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

def read_event_rows(path):
    """Do not skip damaged records or advance past a torn append."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    if raw and not raw.endswith("\n"):
        raise ValueError("Incomplete knowledge event record")
    rows = []
    for line in raw.splitlines():
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError("Invalid knowledge event record")
        rows.append(row)
    return rows

def append_event_row(path, row):
    with Path(path).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())

class KnowledgeEventBus:
    VERSION="2.4.1"
    def __init__(self, root):
        self.path = Path(root)/"data"/"warehouse"/"knowledge_events.jsonl"
        self._shared = None
        if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") != "file":
            from task_checkpoint_store import configured_task_checkpoints
            self._shared = configured_task_checkpoints()
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def identity(event_type, payload):
        return "evt:"+hashlib.sha256((event_type+json.dumps(payload,ensure_ascii=False,sort_keys=True)).encode()).hexdigest()[:24]

    def _publish_shared(self, event_id, event_type, payload):
        from knowledge_ledger import LedgerUnavailable
        key = "knowledge-event:" + event_id
        event = {"event_id":event_id,"type":event_type,"payload":payload,
                 "created_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),
                 "version":self.VERSION}
        outcome = self._shared.append(key, event, expected_revision=0)
        if outcome == "COMMITTED":
            return event
        current = self._shared.current(key)
        if current and current["revision"] == 1:
            row = current["payload"]
            if row.get("event_id") == event_id and row.get("type") == event_type and row.get("payload") == payload:
                return row
        raise LedgerUnavailable("Conflicting shared knowledge event")

    def publish(self,event_type:str,payload:dict)->dict:
        event_id = self.identity(event_type, payload)
        if self._shared is not None:
            if event_type not in {"KNOWLEDGE_VERIFIED", "KNOWLEDGE_UPDATED"}:
                raise ValueError("Unsupported shared event type")
            return self._publish_shared(event_id, event_type, payload)
        with event_store_lock(self.path.parent):
            for existing in read_event_rows(self.path):
                if existing.get("event_id")==event_id:
                    return existing
            e={"event_id":event_id,"type":event_type,"payload":payload,"created_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),"version":self.VERSION}
            append_event_row(self.path, e)
            return e
