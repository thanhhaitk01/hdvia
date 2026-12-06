"""HDVIA canonical promotion with complete provenance and idempotent persistence."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict
import hashlib
import json


class KnowledgePromotionEngine:
    VERSION = "2.4.3"

    def __init__(self, root):
        self.path = Path(root) / "data" / "warehouse" / "validated_knowledge.jsonl"

    @staticmethod
    def _claim_fingerprint(record: Dict[str, Any]) -> str:
        stable = {
            k: record.get(k)
            for k in (
                "knowledge_id",
                "entity_id",
                "topic_id",
                "claim_slot",
                "event_year",
                "as_of",
                "scope",
                "entity",
                "question",
                "value",
                "status",
                "confidence",
                "evidence_grade",
                "sources",
                "source_families",
                "provenance",
            )
        }
        return hashlib.sha256(
            json.dumps(stable, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()

    def _latest_record(self, knowledge_id: str) -> Dict[str, Any] | None:
        if not self.path.exists():
            return None
        latest = None
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if row.get("knowledge_id") == knowledge_id:
                        latest = row
        except OSError:
            return None
        return latest

    def promote(self, task: Dict[str, Any], evidence: Dict[str, Any]) -> Dict[str, Any]:
        if evidence.get("status") != "VERIFIED":
            return {"promoted": False, "reason": "NOT_VERIFIED"}

        selected = evidence.get("selected") or {}
        value = selected.get("value", selected.get("answer"))
        ev = evidence.get("evidence") or []
        kid = "k:" + hashlib.sha256(
            f"{task.get('entity_id') or task.get('entity')}|{task.get('question')}".encode()
        ).hexdigest()[:24]

        record = {
            "knowledge_id": kid,
            "entity_id": task.get("entity_id"),
            "entity": task.get("entity"),
            "question": task.get("question"),
            "domain": task.get("domain"),
            "topic_id": task.get("topic_id"),
            "claim_slot": task.get("claim_slot"),
            "event_year": selected.get("event_year"),
            "as_of": selected.get("as_of"),
            "scope": selected.get("scope"),
            "value": value,
            "status": "VERIFIED",
            "confidence": evidence.get("confidence"),
            "evidence_grade": evidence.get("evidence_grade"),
            "sources": [x.get("source") for x in ev if x.get("source")],
            "source_families": evidence.get("source_family_names", []),
            "provenance": ev,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "version": self.VERSION,
        }

        previous = self._latest_record(kid)
        if previous and self._claim_fingerprint(previous) == self._claim_fingerprint(record):
            return {"promoted": False, "reason": "ALREADY_CURRENT", "record": previous}

        record["revision"] = int(previous.get("revision", 0)) + 1 if previous else 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

        return {
            "promoted": True,
            "reason": "UPDATED" if previous else "CREATED",
            "record": record,
        }
