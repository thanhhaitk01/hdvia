"""Durable, name-only storage for tour-reference observations.

This module never fetches pages or accepts page content. Callers must pass
already-extracted place-name strings; only those names and HDVIA provenance
metadata are persisted. Observations remain unverified candidates.
"""
from __future__ import annotations

import json
from typing import Any, Iterable

from tour_reference_discovery import build_name_only_observations

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tour_reference_observations (
    observation_id TEXT PRIMARY KEY,
    normalized_name TEXT NOT NULL,
    source_domain TEXT NOT NULL,
    source_url TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'CANDIDATE_OBSERVATION',
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""
INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_tour_ref_name "
    "ON tour_reference_observations(normalized_name)"
)


def ensure_schema(connection: Any) -> None:
    """Create the additive observation table and index idempotently."""
    connection.execute(TABLE_SQL)
    connection.execute(INDEX_SQL)


def persist_name_observations(
    connection: Any,
    *,
    source_company_id: str,
    source_url: str,
    place_names: list[str],
    observed_at: str | None = None,
) -> dict[str, int]:
    """Persist a strict name-only batch; repeated page/name pairs are idempotent."""
    rows = build_name_only_observations(
        source_company_id=source_company_id,
        source_url=source_url,
        place_names=place_names,
        observed_at=observed_at,
    )
    ensure_schema(connection)
    inserted = 0
    for row in rows:
        payload = json.dumps(row, ensure_ascii=False, sort_keys=True)
        cursor = connection.execute(
            """INSERT OR IGNORE INTO tour_reference_observations
               (observation_id, normalized_name, source_domain, source_url,
                payload_json, status, verification_status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                row["observation_id"], row["normalized_name"], row["source_domain"],
                row["source_url"], payload, row["status"],
                row["verification_status"], row["observed_at"], row["observed_at"],
            ),
        )
        inserted += max(0, int(getattr(cursor, "rowcount", 0) or 0))
    connection.commit()
    return {"received": len(rows), "inserted": inserted, "duplicates": len(rows) - inserted}


def list_name_observations(connection: Any, *, limit: int = 100) -> list[dict[str, Any]]:
    """Return candidate names only, bounded for safe admin review."""
    ensure_schema(connection)
    bounded = max(1, min(int(limit), 500))
    rows = connection.execute(
        """SELECT payload_json FROM tour_reference_observations
           ORDER BY created_at DESC, observation_id LIMIT ?""",
        (bounded,),
    ).fetchall()
    return [json.loads(row["payload_json"] if hasattr(row, "keys") else row[0]) for row in rows]
