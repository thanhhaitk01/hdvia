"""Deterministic, non-publishing resolver for tour-name observations.

A match is only a review suggestion. This module never changes warehouse rows,
creates canonical entities, approves candidates, or publishes knowledge.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List


def normalize_place_name(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("đ", "d")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _active(record: Dict[str, Any]) -> bool:
    status = str(record.get("status") or "").upper()
    return status in {"ACTIVE", "PUBLISHED"}


def suggest_existing_entity_matches(
    observed_name: str,
    *,
    destinations: Iterable[Dict[str, Any]],
    administrative: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    """Return a unique suggestion only when exactly one active entity matches.

    Exact canonical-name/alias matching only. Fuzzy matching is intentionally
    excluded because it can silently join distinct places. Same-name entities
    in different provinces remain ambiguous.
    """
    key = normalize_place_name(observed_name)
    if not key:
        return {"status": "UNRESOLVED", "reason": "EMPTY_NAME", "matches": []}

    matches: List[Dict[str, str]] = []
    for kind, records, id_field in (
        ("destination", destinations, "destination_id"),
        ("administrative", administrative, "admin_id"),
    ):
        for record in records or []:
            if not isinstance(record, dict) or not _active(record):
                continue
            values = [record.get("name"), *(record.get("aliases") or [])]
            if not any(normalize_place_name(value) == key for value in values):
                continue
            rid = str(record.get(id_field) or "").strip()
            name = str(record.get("name") or "").strip()
            if not rid or not name:
                continue
            matches.append({
                "entity_kind": kind,
                "entity_id": rid,
                "canonical_name": name,
                "province_code": str(record.get("province_code") or record.get("parent_code") or ""),
                "province_name": str(record.get("province_name") or ""),
            })

    # Stable de-duplication by typed canonical ID; never collapse different IDs.
    unique = {}
    for match in matches:
        unique[(match["entity_kind"], match["entity_id"])] = match
    ordered = [unique[key] for key in sorted(unique)]
    if len(ordered) == 1:
        return {"status": "SUGGESTED_UNIQUE_MATCH", "reason": "EXACT_NAME_MATCH", "matches": ordered}
    if len(ordered) > 1:
        return {"status": "UNRESOLVED", "reason": "AMBIGUOUS_EXACT_NAME", "matches": ordered}
    return {"status": "UNRESOLVED", "reason": "NO_EXACT_ACTIVE_MATCH", "matches": []}
