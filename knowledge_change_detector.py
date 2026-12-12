"""HDVIA Knowledge Change Detector.

Compares normalized knowledge observations, tracks fingerprints and freshness,
and emits auditable changes. No automatic publication is performed.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
import hashlib, json


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]


class KnowledgeChangeDetector:
    VERSION = "1.0"
    def __init__(self, state_path: str | Path | None = None):
        self.state_path = Path(state_path) if state_path else Path(__file__).resolve().parent / "data" / "acquisition" / "knowledge_change_state.json"

    def _load(self) -> Dict[str, Any]:
        try: return json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception: return {"version": self.VERSION, "observations": {}}

    def _save(self, data: Dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.state_path)

    def observe(self, key: str, value: Any, *, source: str = "", topic: str = "", observed_at: str | None = None, retained: bool = False) -> Dict[str, Any]:
        state = self._load(); old = state["observations"].get(str(key)); fp = fingerprint(value)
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
        if changed:
            history[str(key)]=([*history.get(str(key),[]),old])[-20:]
        state["observations"][str(key)] = item; state["updated_at"] = now(); self._save(state)
        return item

    def stale(self, observed_at: str | None, max_age_hours: float) -> bool:
        if not observed_at: return True
        try:
            dt = datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
            return age < 0 or age >= float(max_age_hours)
        except Exception:
            return True

    def classify(self, observation: Dict[str, Any], *, max_age_hours: float = 168.0) -> str:
        if observation.get("status") == "CHANGED": return "MATERIAL_CHANGE"
        if self.stale(observation.get("observed_at"), max_age_hours): return "STALE"
        return "STABLE"
