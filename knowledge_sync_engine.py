"""HDVIA 2.2 knowledge-event fan-out into downstream intelligence indexes."""
from __future__ import annotations
from pathlib import Path
import json
from typing import Any, Dict

class KnowledgeSyncEngine:
    VERSION = "2.4.1"
    def __init__(self, root):
        self.root = Path(root)
        self.state = self.root / "data" / "warehouse" / "knowledge_sync_state.json"
        self.state.parent.mkdir(parents=True, exist_ok=True)

    def _load_state(self):
        try: return json.loads(self.state.read_text(encoding="utf-8"))
        except Exception: return {"version": self.VERSION, "last_event_index": 0, "processed": 0}


    def _propagate(self, event):
        """Append an explicit downstream propagation receipt for verified knowledge.

        The receipt is intentionally append-only and does not pretend to be a live
        index implementation. Downstream engines can consume it idempotently.
        """
        payload = event.get("payload") or {}
        record = {
            "event_id": event.get("event_id"), "knowledge_id": payload.get("knowledge_id"),
            "entity": payload.get("entity"), "domain": payload.get("domain"),
            "verified_at": event.get("created_at"),
            "targets": ["KNOWLEDGE_GRAPH", "RAG", "JOURNEY", "MEDIA", "CONVERSATION"],
            "status": "READY_FOR_DOWNSTREAM_CONSUMPTION",
        }
        out = self.root / "data" / "warehouse" / "downstream_propagation_receipts.jsonl"
        receipt_id = "rcpt:" + str(event.get("event_id") or "")
        record["receipt_id"] = receipt_id
        if out.exists():
            for line in out.read_text(encoding="utf-8").splitlines():
                try:
                    existing = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if existing.get("receipt_id") == receipt_id:
                    return
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def sync(self) -> Dict[str, Any]:
        event_path = self.root / "data" / "warehouse" / "knowledge_events.jsonl"
        if not event_path.exists(): return {"ok": True, "version": self.VERSION, "processed": 0, "reason": "NO_EVENTS"}
        st = self._load_state(); start = int(st.get("last_event_index", 0)); processed = 0
        lines = event_path.read_text(encoding="utf-8").splitlines()
        for idx, line in enumerate(lines[start:], start=start):
            try: event = json.loads(line)
            except Exception: continue
            if event.get("type") not in {"KNOWLEDGE_VERIFIED", "KNOWLEDGE_UPDATED"}: continue
            processed += 1
            self._propagate(event)
            st["last_event_index"] = idx + 1
        st["processed"] = int(st.get("processed", 0)) + processed
        st["version"] = self.VERSION
        self.state.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"ok": True, "version": self.VERSION, "processed": processed, "total_processed": st["processed"], "last_event_index": st["last_event_index"]}
