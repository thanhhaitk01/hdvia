import json


def insert_missing_warehouse_records(
    connection, *, kind, id_field, records, admin_id, now,
    identity_fields=None, identity_groups=None, default_status="ACTIVE",
):
    """Insert one row per stable/natural identity within a warehouse kind.

    identity_groups are OR alternatives; fields within a group form one
    composite natural key. This prevents a repeated title at a different place
    from being mistaken for the same knowledge/experience record.
    """
    if identity_groups is not None:
        groups = tuple(tuple(group) for group in identity_groups)
    else:
        groups = tuple((field,) for field in (identity_fields or (id_field,)))
    groups = tuple(group for group in groups if group)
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
        for group in groups:
            values = tuple(str(payload.get(field) or "").strip().casefold() for field in group)
            if all(values):
                existing.add((group, values))

    inserted = 0
    for payload in records if isinstance(records, list) else []:
        if not isinstance(payload, dict):
            continue
        identities = []
        for group in groups:
            values = tuple(str(payload.get(field) or "").strip().casefold() for field in group)
            if all(values):
                identities.append((group, values))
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
