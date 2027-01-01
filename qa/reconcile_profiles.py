"""Offline audit of the previously approved archive against the authoritative ledger.

Input is a caller-provided historical file already pinned by the project's
clean-foundation inventory. It is never part of a runtime lookup. This module
does not grant permission to publish, alter a status, write or open a database.
"""
from collections import Counter
from hashlib import sha256
import json

from knowledge_claims import (claim_source_urls, has_public_evidence,
                              validate_ledger_record)
from reviewed_question_support import consistent_citations

ARCHIVE_SHA256 = "88fab0e87ee0ba3f2e102cd2d7ffb1cb8e8fb2b1033f9389302fbe7353fbb347"
ARCHIVE_BLOB = "1b4d6be300d01703a670c3e2d361cb32db4724e9"
NARROW = {
    1: "topic:16/heritage_summary", 9: "topic:16/heritage_summary",
    **dict.fromkeys((13, 19, 21, 22, 23), "topic:15/biography"),
    25: "topic:27/structure", 36: "topic:09/chronology",
    38: "topic:12/administrative_transition", 48: "topic:09/chronology",
    **dict.fromkeys((70, 71, 72, 73), "topic:27/landscape"),
    120: "topic:25/lacquer",
}


def _current(rows):
    by_id = {}
    for row in rows:
        key = validate_ledger_record(row)
        if key in by_id or type(row.get("revision")) is not int:
            raise ValueError("Snapshot must contain one active revision per identity")
        by_id[key] = row
    return by_id


def _trace(old, current, index):
    key = validate_ledger_record(old)
    if (old.get("verification_method") != "MANUAL_AUTHORITATIVE_SOURCE_REVIEW"
            or old.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or not has_public_evidence(old)):
        return "unapproved"
    if current is None:
        return "missing"
    lineage = current.get("archive_lineage") or {}
    if (current["knowledge_id"] != key or current.get("revision") != 1
            or lineage.get("source_blob") != ARCHIVE_BLOB
            or lineage.get("source_sha256") != ARCHIVE_SHA256
            or lineage.get("row_number") != index
            or lineage.get("original_topic_id") != old["topic_id"]
            or lineage.get("approved_revision") != old["revision"]
            or current.get("topic_id") != NARROW.get(index, old["topic_id"])
            or current.get("publication_authorized") is not True
            or current.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or not has_public_evidence(current) or not consistent_citations(current)
            or current.get("related_entity_id") or current.get("answer_scope")
            or claim_source_urls(current) != old["sources"]):
        return "review"
    for field in ("entity", "entity_id", "value", "as_of", "unit", "scope", "valid_from",
                  "valid_to", "verification_method", "evidence_grade", "updated_at", "sources"):
        if current.get(field) != old.get(field):
            return "review"
    for receipt, original in zip(current["provenance"], old["provenance"], strict=True):
        expected = {**original, "entity_id": old["entity_id"], "topic_id": current["topic_id"],
                    "revision": current["revision"], "status": "VERIFIED"}
        if receipt != expected:
            return "review"
    return "matched"


def reconcile(archive, before, after):
    if not isinstance(archive, bytes) or sha256(archive).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("Unexpected source archive")
    original = json.loads(archive)["records"]
    if len(original) != 132 or len(_current(original)) != 132:
        raise ValueError("Archive inventory changed")
    base, current = _current(before), _current(after)
    if not base or any(current.get(k) != v for k, v in base.items()):
        raise ValueError("An existing record was changed or removed")
    status = Counter(_trace(r, current.get(r["knowledge_id"]), n)
                     for n, r in enumerate(original, 1))
    return {"archive": dict(status), "unchanged": len(base),
            "added": len(current) - len(base), "total": len(current),
            "publication_authorized": False, "training_credit": False}
