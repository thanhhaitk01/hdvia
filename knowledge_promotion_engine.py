"""HDVIA canonical promotion with complete provenance and idempotent persistence."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict
import fcntl
import hashlib
import json
import os
import tempfile

from knowledge_claims import (LedgerFormatError, citation_url, claim_revision, explicit_topic_id,
                              has_public_evidence, latest_claims, ledger_rows, read_packaged_ledger,
                              requires_curator_review)
from knowledge_integrity import record_bytes
from knowledge_ledger import LedgerUnavailable, configured_postgres, postgres_enabled

PACKAGED_LEDGER = Path(__file__).resolve().parent / "data" / "warehouse" / "validated_knowledge.jsonl"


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
                "related_entity_id",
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
        if not isinstance(evidence, dict) or evidence.get("status") != "VERIFIED":
            return {"promoted": False, "reason": "NOT_VERIFIED"}
        if os.environ.get("HDVIA_LEARNING_CANDIDATE_ONLY") == "1" or requires_curator_review(task):
            return {"promoted": False, "reason": "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"}

        # fcntl serializes writers only on one filesystem. A Vercel instance
        # cannot acknowledge a durable publication using this local JSONL file.
        if not postgres_enabled() and (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") in {"production", "preview"}):
            return {"promoted": False, "reason": "SERVERLESS_LEDGER_UNAVAILABLE"}

        from evidence_engine import EvidenceEngine
        selected = evidence.get("selected")
        ev = evidence.get("evidence", [])
        invalid = {"promoted": False, "reason": "INVALID_EVIDENCE_PAYLOAD"}
        if (not isinstance(selected, dict) or not isinstance(ev, list) or
                any(not isinstance(row, dict) or
                    (row.get("source") is not None and not isinstance(row["source"], str)) for row in ev)):
            return invalid
        value = EvidenceEngine.observation_value(selected)
        if value is None or (isinstance(value, str) and not value.strip()):
            return invalid
        if any(EvidenceEngine._reference_only(row) for row in [selected, *ev]):
            return {"promoted":False,"reason":"HELD_FOR_IDENTITY_AND_CURATOR_REVIEW",
                    "hold_detail":"REFERENCE_ONLY_EVIDENCE"}
        if any(EvidenceEngine.held_for_review(row) for row in [selected, *ev]):
            return {"promoted": False, "reason": "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW",
                    "hold_detail": "OBSERVATION_REVIEW_REQUIRED"}
        # Agreement among observations is not proof that they answer this task.
        # Do not re-label a conflicting source identity as the task identity.
        for row in [selected, *ev]:
            for key in ("entity_id", "candidate_id", "topic_id", "domain", "related_entity_id"):
                actual, expected = row.get(key), task.get(key)
                if actual not in (None, "") and actual != expected:
                    return {"promoted":False,"reason":"HELD_FOR_IDENTITY_AND_CURATOR_REVIEW",
                            "hold_detail":"OBSERVATION_TASK_SCOPE_MISMATCH","field":key}
            if (row.get("question") and task.get("question") and
                    EvidenceEngine._norm(row["question"]) != EvidenceEngine._norm(task["question"])):
                return {"promoted": False, "reason": "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW",
                        "hold_detail": "OBSERVATION_TASK_SCOPE_MISMATCH", "field": "question"}
        # The legacy public promotion schema cannot safely express all of
        # these qualifiers. Preserve them in candidate evidence instead of
        # silently publishing a flattened, potentially expired claim.
        qualifiers = ("valid_from","valid_to","as_of","time_scope","event_year","scope","unit","claim_slot")
        if any(row.get(key) not in (None,"") for row in [task, selected, *ev] for key in qualifiers):
            return {"promoted":False,"reason":"HELD_FOR_IDENTITY_AND_CURATOR_REVIEW",
                    "hold_detail":"QUALIFIED_CLAIM_REQUIRES_SCOPE_REVIEW"}
        try:
            identity = f"{task.get('entity_id') or task.get('entity')}|{task.get('question')}".encode("utf-8")
        except UnicodeError:
            return invalid
        kid = "k:" + hashlib.sha256(identity).hexdigest()[:24]

        record = {
            "knowledge_id": kid,
            "entity_id": task.get("entity_id"),
            "entity": task.get("entity"),
            "question": task.get("question"),
            "domain": task.get("domain"),
            # Only an explicit reviewed scope can be used by public readers.
            # Existing unspecialized research remains available for review.
            "topic_id": explicit_topic_id(task.get("topic_id")),
            "related_entity_id": task.get("related_entity_id"),
            "value": value,
            "status": "VERIFIED",
            "confidence": evidence.get("confidence"),
            "evidence_grade": evidence.get("evidence_grade"),
            "sources": list(dict.fromkeys(citation_url(x) or x["source"]
                                          for x in ev if x.get("source"))),
            "source_families": evidence.get("source_family_names", []),
            "provenance": ev,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "version": self.VERSION,
        }
        record["publication_status"] = (
            "APPROVED_FOR_PUBLICATION" if has_public_evidence(record) else "AWAITING_SCOPE_REVIEW"
        )
        # Both backends must receive valid JSON and UTF-8. A partial or
        # unreadable file record would hide all previously verified claims.
        try:
            record_bytes(record)
        except (ValueError, TypeError, RecursionError):
            return invalid

        if postgres_enabled():
            return self._promote_postgres(record)
        try:
            return self._promote_file(record)
        except (OSError, LedgerFormatError):
            return {"promoted": False, "reason": "LEDGER_UNAVAILABLE"}

    def _existing_result(self, previous, record):
        if previous and previous.get("status") == "REVOKED":
            return {"promoted": False, "reason": "REVOKED_REQUIRES_REVIEW", "record": previous}
        if previous:
            # Keep legacy knowledge IDs and withdrawal semantics. A different
            # reviewed scope is not a new revision of this same claim.
            for key in ("domain", "topic_id", "related_entity_id"):
                old, new = previous.get(key), record.get(key)
                if key == "related_entity_id":
                    conflict = old != new and bool(old or new)
                else:
                    # A legacy unscoped claim may acquire its reviewed topic;
                    # a scoped claim may not lose or change that scope.
                    conflict = bool(old) and old != new
                if conflict:
                    return {"promoted": False, "reason": "HELD_SCOPE_CONFLICT", "record": previous}
        if previous and self._claim_fingerprint(previous) == self._claim_fingerprint(record):
            return {"promoted": False, "reason": "ALREADY_CURRENT", "record": previous}
        return None

    def _promote_postgres(self, record):
        try:
            ledger = configured_postgres()
            previous = ledger.current(record["knowledge_id"])
            existing = self._existing_result(previous, record)
            if existing:
                return existing
            expected = claim_revision(previous) if previous else 0
            status = ledger.append(record, expected_revision=expected)
            if status != "COMMITTED":
                current = ledger.current(record["knowledge_id"])
                return self._existing_result(current, record) or {"promoted": False, "reason": status}
            return {"promoted": True, "reason": "UPDATED" if previous else "CREATED",
                    "record": {**record, "revision": expected + 1}}
        except (LedgerUnavailable, LedgerFormatError):
            return {"promoted": False, "reason": "LEDGER_UNAVAILABLE"}

    def _promote_file(self, record):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        packaged = self.path.resolve() == PACKAGED_LEDGER
        # Do not create an empty replacement for a missing release snapshot.
        if packaged and not self.path.is_file():
            raise LedgerFormatError("Packaged knowledge ledger is missing")
        with self.path.open("a+b") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            fh.seek(0)
            rows = read_packaged_ledger(self.path) if packaged else ledger_rows(fh)
            previous = latest_claims(rows).get(record["knowledge_id"])
            existing = self._existing_result(previous, record)
            if existing:
                return existing
            record["revision"] = claim_revision(previous) + 1 if previous else 1
            fh.write(record_bytes(record) + b"\n")
            fh.flush()
            os.fsync(fh.fileno())
            if packaged:
                fh.seek(0)
                checksum = hashlib.file_digest(fh, "sha256").hexdigest()
                manifest = self.path.with_suffix(".jsonl.sha256")
                with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=manifest.parent, delete=False) as tmp:
                    tmp_path = Path(tmp.name)
                    try:
                        tmp.write(checksum + "\n")
                        tmp.flush()
                        os.fsync(tmp.fileno())
                        tmp_path.replace(manifest)
                        directory = os.open(manifest.parent, os.O_RDONLY | os.O_DIRECTORY)
                        try:
                            os.fsync(directory)
                        finally:
                            os.close(directory)
                    finally:
                        tmp_path.unlink(missing_ok=True)

        return {
            "promoted": True,
            "reason": "UPDATED" if previous else "CREATED",
            "record": record,
        }
