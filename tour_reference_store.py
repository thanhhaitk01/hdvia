"""Name-only tour-reference observations stored in the existing warehouse.

This module deliberately creates no table. It writes candidate records to the
existing warehouse_records collection with actor attribution. The generic
review/approval workflow is not yet wired for this custom candidate kind. Legacy tour_reference_observations tables, if
present in older databases, are left untouched and are not read or modified.
"""
from __future__ import annotations

import json
from typing import Any

from tour_reference_discovery import build_name_only_observations

KIND = "tour_reference_observations"


def persist_name_observations(
    connection: Any,
    *,
    source_company_id: str,
    source_url: str,
    place_names: list[str],
    created_by: int,
    observed_at: str | None = None,
) -> dict[str, int]:
    """Persist strict name-only candidates in the existing warehouse."""
    if not isinstance(created_by, int) or created_by <= 0:
        raise ValueError("Thiếu người dùng chịu trách nhiệm nạp dữ liệu")
    rows = build_name_only_observations(
        source_company_id=source_company_id,
        source_url=source_url,
        place_names=place_names,
        observed_at=observed_at,
    )
    existing = set()
    for stored in connection.execute(
        "SELECT payload_json FROM warehouse_records WHERE kind=?", (KIND,)
    ).fetchall():
        raw = stored["payload_json"] if hasattr(stored, "keys") else stored[0]
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            continue
        identity = payload.get("observation_id") if isinstance(payload, dict) else None
        if identity:
            existing.add(str(identity))

    inserted = 0
    for row in rows:
        if row["observation_id"] in existing:
            continue
        payload = json.dumps(row, ensure_ascii=False, sort_keys=True)
        connection.execute(
            """INSERT INTO warehouse_records
               (kind, payload_json, status, created_by, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                KIND, payload, "CANDIDATE", created_by,
                row["observed_at"], row["observed_at"],
            ),
        )
        existing.add(row["observation_id"])
        inserted += 1
    connection.commit()
    return {
        "received": len(rows),
        "inserted": inserted,
        "duplicates": len(rows) - inserted,
    }


def list_name_observations(connection: Any, *, limit: int = 100) -> list[dict[str, Any]]:
    """Return bounded name-only candidates from the existing warehouse."""
    bounded = max(1, min(int(limit), 500))
    rows = connection.execute(
        """SELECT payload_json FROM warehouse_records
           WHERE kind=? AND status IN ('CANDIDATE','DRAFT','ACTIVE','PUBLISHED')
           ORDER BY id DESC LIMIT ?""",
        (KIND, bounded),
    ).fetchall()
    output = []
    for stored in rows:
        raw = stored["payload_json"] if hasattr(stored, "keys") else stored[0]
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(payload, dict) and payload.get("observation_id"):
            output.append(payload)
    return output
