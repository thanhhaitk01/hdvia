"""HDVIA canonical promotion with complete provenance and idempotent persistence."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict
import fcntl
import hashlib
import json
import os

from knowledge_claims import (citation_url, claim_revision, explicit_topic_id,
                              has_public_evidence, latest_claims, ledger_rows)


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
                "entity",
                "question",
                "domain",
                "topic_id",
                "value",
                "status",
                "confidence",
                "evidence_grade",
                "publication_status",
                "sources",
                "source_families",
                "provenance",
            )
        }
        return hashlib.sha256(
            json.dumps(stable, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()

    def promote(self, task: Dict[str, Any], evidence: Dict[str, Any]) -> Dict[str, Any]:
        if evidence.get("status") != "VERIFIED":
            return {"promoted": False, "reason": "NOT_VERIFIED"}

        # fcntl serializes writers only on one filesystem. A Vercel instance
        # cannot acknowledge a durable publication using this local JSONL file.
        if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") in {"production", "preview"}:
            return {"promoted": False, "reason": "SERVERLESS_LEDGER_UNAVAILABLE"}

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
            # Only an explicit reviewed scope can be used by public readers.
            # Existing unspecialized research remains available for review.
            "topic_id": explicit_topic_id(task.get("topic_id")),
            "value": value,
            "status": "VERIFIED",
            "confidence": evidence.get("confidence"),
            "evidence_grade": evidence.get("evidence_grade"),
            "sources": list(dict.fromkeys(citation_url(x) or x["source"]
                                          for x in ev if isinstance(x, dict) and x.get("source"))),
            "source_families": evidence.get("source_family_names", []),
            "provenance": ev,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "version": self.VERSION,
        }
        record["publication_status"] = (
            "APPROVED_FOR_PUBLICATION" if has_public_evidence(record) else "AWAITING_SCOPE_REVIEW"
        )

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+b") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            fh.seek(0)
            previous = latest_claims(ledger_rows(fh)).get(kid)
            if previous and previous.get("status") == "REVOKED":
                return {"promoted": False, "reason": "REVOKED_REQUIRES_REVIEW", "record": previous}
            if previous and self._claim_fingerprint(previous) == self._claim_fingerprint(record):
                return {"promoted": False, "reason": "ALREADY_CURRENT", "record": previous}
            record["revision"] = claim_revision(previous) + 1 if previous else 1
            # A partial prior append must not swallow the next complete row.
            if fh.tell():
                fh.seek(-1, 2)
                if fh.read(1) != b"\n":
                    fh.write(b"\n")
            fh.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())

        return {
            "promoted": True,
            "reason": "UPDATED" if previous else "CREATED",
            "record": record,
        }
