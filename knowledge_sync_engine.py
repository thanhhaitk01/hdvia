"""HDVIA 2.4 verified-knowledge fan-out into downstream indexes.

A VERIFIED knowledge event is materialized into deterministic, idempotent
downstream indexes. These indexes are intentionally separate from curated
warehouse records so the safety boundary remains intact: only VERIFIED
knowledge enters this fan-out.
"""
from __future__ import annotations
from pathlib import Path
import json
from typing import Any, Dict, Iterable

class KnowledgeSyncEngine:
    VERSION = "2.4.2-p0-5"

    TARGETS = (
        "KNOWLEDGE_GRAPH",
        "RAG",
        "JOURNEY",
        "MEDIA",
        "CONVERSATION",
    )

    def __init__(self, root):
        self.root = Path(root)
        self.warehouse = self.root / "data" / "warehouse"
        self.state = self.warehouse / "knowledge_sync_state.json"
        self.receipts = self.warehouse / "downstream_propagation_receipts.jsonl"
        self.index_dir = self.warehouse / "downstream_indexes"
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.state.parent.mkdir(parents=True, exist_ok=True)

    def _load_state(self):
        try:
            data = json.loads(self.state.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {
                "version": self.VERSION,
                "last_event_index": 0,
                "processed": 0,
                "propagated": 0,
            }

    def _read_jsonl(self, path: Path) -> list[dict]:
        if not path.exists():
            return []
        out = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                if isinstance(row, dict):
                    out.append(row)
            except Exception:
                continue
        return out

    def _write_jsonl_unique(self, path: Path, rows: Iterable[dict], key_fields=("knowledge_id",)):
        existing = self._read_jsonl(path)
        index = {}
        order = []
        for row in existing:
            key = tuple(str(row.get(k) or "") for k in key_fields)
            if any(key):
                if key not in index:
                    order.append(key)
                index[key] = row
        changed = 0
        for row in rows:
            key = tuple(str(row.get(k) or "") for k in key_fields)
            if not any(key):
                continue
            if index.get(key) != row:
                if key not in index:
                    order.append(key)
                index[key] = row
                changed += 1
        if changed or not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8") as f:
                for key in order:
                    f.write(json.dumps(index[key], ensure_ascii=False) + "\n")
        return changed

    def _verified_record(self, event: Dict[str, Any]) -> Dict[str, Any] | None:
        payload = event.get("payload") or {}
        if str(payload.get("status") or "VERIFIED").upper() != "VERIFIED":
            return None
        kid = payload.get("knowledge_id")
        if not kid:
            return None
        return {
            **payload,
            "knowledge_id": kid,
            "propagated_from_event": event.get("event_id"),
            "verified_at": event.get("created_at"),
            "propagation_version": self.VERSION,
            "status": "VERIFIED",
        }

    def _materialize_targets(self, record: Dict[str, Any]) -> Dict[str, int]:
        kid = str(record["knowledge_id"])
        entity = str(record.get("entity") or record.get("place") or "")
        domain = str(record.get("domain") or record.get("topic") or "general")
        content = record.get("value", record.get("content", record.get("answer", "")))
        common = {
            "knowledge_id": kid,
            "entity": entity,
            "domain": domain,
            "content": content,
            "source": record.get("sources") or record.get("source") or [],
            "confidence": record.get("confidence"),
            "verified_at": record.get("verified_at"),
            "status": "VERIFIED",
            "propagation_version": self.VERSION,
        }
        indexes = {
            "KNOWLEDGE_GRAPH": {
                **common,
                "node_id": f"knowledge:{kid}",
                "relation": "VERIFIED_KNOWLEDGE",
            },
            "RAG": {
                **common,
                "retrieval_text": " ".join(str(x) for x in [entity, domain, content] if x),
            },
            "JOURNEY": {
                **common,
                "destination": entity,
                "journey_relevance": True,
            },
            "MEDIA": {
                **common,
                "media_relevance": True,
            },
            "CONVERSATION": {
                **common,
                "answer_relevance": True,
            },
        }
        changed = {}
        for target, row in indexes.items():
            path = self.index_dir / f"{target.lower()}_knowledge.jsonl"
            changed[target] = self._write_jsonl_unique(path, [row])
        return changed

    def _propagate(self, event: Dict[str, Any]):
        record = self._verified_record(event)
        if not record:
            return {"propagated": False, "reason": "NOT_VERIFIED_OR_MISSING_ID"}

        changed = self._materialize_targets(record)
        receipt = {
            "event_id": event.get("event_id"),
            "knowledge_id": record["knowledge_id"],
            "entity": record.get("entity"),
            "domain": record.get("domain"),
            "verified_at": record.get("verified_at"),
            "targets": list(self.TARGETS),
            "target_changes": changed,
            "status": "PROPAGATED",
            "version": self.VERSION,
        }
        # Receipts are idempotent by event_id + knowledge_id.
        receipts = self._read_jsonl(self.receipts)
        receipt_key = (str(receipt.get("event_id") or ""), str(receipt["knowledge_id"]))
        if not any((str(x.get("event_id") or ""), str(x.get("knowledge_id") or "")) == receipt_key for x in receipts):
            with self.receipts.open("a", encoding="utf-8") as f:
                f.write(json.dumps(receipt, ensure_ascii=False) + "\n")
        return {"propagated": True, "record": record, "receipt": receipt}

    def sync(self) -> Dict[str, Any]:
        event_path = self.warehouse / "knowledge_events.jsonl"
        if not event_path.exists():
            return {
                "ok": True,
                "version": self.VERSION,
                "processed": 0,
                "propagated": 0,
                "reason": "NO_EVENTS",
            }

        st = self._load_state()
        start = max(0, int(st.get("last_event_index", 0)))
        processed = propagated = 0
        events = self._read_jsonl(event_path)

        for idx, event in enumerate(events[start:], start=start):
            if event.get("type") not in {"KNOWLEDGE_VERIFIED", "KNOWLEDGE_UPDATED"}:
                st["last_event_index"] = idx + 1
                continue
            processed += 1
            result = self._propagate(event)
            propagated += int(result.get("propagated", False))
            st["last_event_index"] = idx + 1

        st["processed"] = int(st.get("processed", 0)) + processed
        st["propagated"] = int(st.get("propagated", 0)) + propagated
        st["version"] = self.VERSION
        st["last_sync_at"] = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        self.state.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {
            "ok": True,
            "version": self.VERSION,
            "processed": processed,
            "propagated": propagated,
            "total_processed": st["processed"],
            "total_propagated": st["propagated"],
            "last_event_index": st["last_event_index"],
            "targets": list(self.TARGETS),
        }
