import json


def insert_missing_warehouse_records(
    connection, *, kind, id_field, records, admin_id, now,
    identity_fields=None, default_status="ACTIVE",
):
    """Insert one row per stable/natural identity within a warehouse kind.

    A legacy and a linked-core record may describe the same destination but use
    different schema IDs. Shared identity fields prevent duplicate logical rows
    without rewriting or overwriting any existing curated record.
    """
    fields = tuple(dict.fromkeys((identity_fields or (id_field,))))
    existing = set()
    stored = connection.execute(
        "SELECT payload_json FROM warehouse_records WHERE kind=?", (kind,)
    ).fetchall()
    for row in stored:
        try:
            payload = json.loads(row[0])
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        for field in fields:
            value = str(payload.get(field) or "").strip().casefold()
            if value:
                existing.add((field, value))

    inserted = 0
    for payload in records if isinstance(records, list) else []:
        if not isinstance(payload, dict):
            continue
        identities = [
            (field, str(payload.get(field) or "").strip().casefold())
            for field in fields
            if str(payload.get(field) or "").strip()
        ]
        if not identities or any(identity in existing for identity in identities):
            continue
        timestamp = now()
        connection.execute(
            "INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (
                kind,
                json.dumps(payload, ensure_ascii=False),
                payload.get("status", default_status) or default_status,
                admin_id,
                timestamp,
                payload.get("updated_at", timestamp),
            ),
        )
        existing.update(identities)
        inserted += 1
    return inserted
