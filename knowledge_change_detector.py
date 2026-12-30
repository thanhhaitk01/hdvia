"""HDVIA Knowledge Change Detector.

Compares normalized knowledge observations, tracks fingerprints and freshness,
and emits auditable changes. No automatic publication is performed.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
import hashlib, json, math, os, tempfile, fcntl, time
from contextlib import contextmanager


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]


class KnowledgeChangeDetector:
    VERSION = "1.0"
    def __init__(self, state_path: str | Path | None = None):
        self.state_path = Path(state_path) if state_path else Path(__file__).resolve().parent / "data" / "acquisition" / "knowledge_change_state.json"

        self._batch_state = None
        self._dirty = False
        self._before = {}

    def _load(self) -> Dict[str, Any]:
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"version": self.VERSION, "observations": {}}
        if not isinstance(state, dict) or not isinstance(state.get("observations"), dict) or not isinstance(state.get("recent_revisions", {}), dict):
            raise ValueError("Invalid observation store; refusing to overwrite")
        return state

    @contextmanager
    def batch(self):
        """One local snapshot and atomic save per cycle, serialized on this host."""
        if self._batch_state is not None:
            raise RuntimeError("Nested observation batch")
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with self.state_path.with_suffix(self.state_path.suffix + ".lock").open("a+b") as lock:
            deadline = time.monotonic() + 3.0
            while True:
                try:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Observation store is busy")
                    time.sleep(.025)
            try:
                self._batch_state = self._load()
                self._dirty = False
                yield self
                if self._dirty:
                    self._save(self._batch_state)
            finally:
                self._batch_state = None
                self._dirty = False
                self._before.clear()
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def defer_changes(self, keys):
        """Keep unqueued keys at their pre-batch state so a replay sees the change.

        observe replaces rows and revision lists, so retaining their original
        references also preserves the oldest entry in a full history window.
        """
        if self._batch_state is None:
            raise RuntimeError("Deferral requires an active observation batch")
        keys = set(keys)
        if not keys.issubset(self._before):
            raise ValueError("Cannot defer a key not observed in this batch")
        for key in keys:
            previous, history = self._before.pop(key)
            for field, value in (("observations", previous), ("recent_revisions", history)):
                if value is None:
                    self._batch_state[field].pop(key, None)
                else:
                    self._batch_state[field][key] = value
        self._dirty = bool(self._before)

    def _save(self, data: Dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.state_path.parent, delete=False) as f:
                tmp = Path(f.name)
                f.write(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            tmp.replace(self.state_path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)

    def observe(self, key: str, value: Any, *, source: str = "", topic: str = "", observed_at: str | None = None, retained: bool = False) -> Dict[str, Any]:
        if self._batch_state is None:
            with self.batch():
                return self.observe(key, value, source=source, topic=topic, observed_at=observed_at, retained=retained)
        state = self._batch_state; old = state["observations"].get(str(key)); fp = fingerprint(value)
        changed = bool(old and old.get("fingerprint") != fp)
        first = old is None
        # Keep source-check time distinct from this processing pass.
        # Replaying unchanged stored data cannot make it newly verified.
        checked=observed_at if retained else (observed_at or now())
        explicit=bool(observed_at)
        if retained and checked is None and old and not changed and old.get("source")==source and old.get("source_check_time_supplied") is True:
            checked=old.get("observed_at")
            explicit=bool(checked)
        item = {"key": str(key), "topic": topic, "source": source, "fingerprint": fp,
                "value": value, "observed_at": checked, "source_check_time_supplied":explicit,
                "processed_at":now(), "changed": changed,
                "previous_fingerprint": old.get("fingerprint") if old else None,
                "status": "NEW" if first else ("CHANGED" if changed else "UNCHANGED")}
        # Candidate observation history only; not a verified claim ledger.
        # Preserve recent material transitions without unbounded growth.
        history=state.setdefault("recent_revisions",{})
        self._before.setdefault(str(key), (old, history.get(str(key))))
        if changed:
            history[str(key)]=([*history.get(str(key),[]),old])[-20:]
        state["observations"][str(key)] = item; state["updated_at"] = now(); self._dirty = True
        return item

    def stale(self, observed_at: str | None, max_age_hours: float) -> bool:
        if not observed_at: return True
        try:
            dt = datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
            limit = float(max_age_hours)
            return isinstance(max_age_hours, bool) or not math.isfinite(limit) or limit <= 0 or age < 0 or age >= limit
        except Exception:
            return True

    def classify(self, observation: Dict[str, Any], *, max_age_hours: float = 168.0) -> str:
        if observation.get("status") == "CHANGED": return "MATERIAL_CHANGE"
        if self.stale(observation.get("observed_at"), max_age_hours): return "STALE"
        return "STABLE"
