import json


def insert_missing_warehouse_records(connection, *, kind, id_field, records, admin_id, now):
    """Insert only the first occurrence of each stable ID in a warehouse seed batch."""
    existing = {
        str(json.loads(row[0]).get(id_field) or "")
        for row in connection.execute(
            "SELECT payload_json FROM warehouse_records WHERE kind=?", (kind,)
        ).fetchall()
    }
    inserted = 0
    for payload in records if isinstance(records, list) else []:
        if not isinstance(payload, dict):
            continue
        record_id = str(payload.get(id_field) or "")
        if not record_id or record_id in existing:
            continue
        timestamp = now()
        connection.execute(
            "INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (
                kind,
                json.dumps(payload, ensure_ascii=False),
                payload.get("status", "ACTIVE") or "ACTIVE",
                admin_id,
                timestamp,
                payload.get("updated_at", timestamp),
            ),
        )
        existing.add(record_id)
        inserted += 1
    return inserted
