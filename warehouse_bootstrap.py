import json


def insert_missing_warehouse_records(
    connection, *, kind, id_field, records, admin_id, now,
    identity_fields=None, identity_groups=None, default_status="ACTIVE",
):
    """Insert missing rows by stable ID, using natural keys only as a legacy fallback.

    When both existing and incoming records have stable IDs, distinct IDs are
    distinct revisions even if title/place match. Natural keys prevent duplicate
    rows only when at least one side lacks the stable ID.
    """
    if identity_groups is not None:
        groups = tuple(tuple(group) for group in identity_groups)
    else:
        groups = tuple((field,) for field in (identity_fields or (id_field,)))
    groups = tuple(group for group in groups if group)
    primary_group = next(
        (group for group in groups if len(group) == 1 and group[0] == id_field),
        None,
    )

    def natural_keys(payload):
        keys = []
        for group in groups:
            if group == primary_group:
                continue
            values = tuple(
                str(payload.get(field) or "").strip().casefold()
                for field in group
            )
            if all(values):
                keys.append((group, values))
        return keys

    existing_primary = set()
    natural_all = set()
    natural_idless = set()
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
        primary_value = (
            str(payload.get(id_field) or "").strip().casefold()
            if primary_group else ""
        )
        if primary_value:
            existing_primary.add(primary_value)
        keys = natural_keys(payload)
        natural_all.update(keys)
        if not primary_value:
            natural_idless.update(keys)

    inserted = 0
    for payload in records if isinstance(records, list) else []:
        if not isinstance(payload, dict):
            continue
        primary_value = (
            str(payload.get(id_field) or "").strip().casefold()
            if primary_group else ""
        )
        keys = natural_keys(payload)
        if primary_value:
            if primary_value in existing_primary or any(
                key in natural_idless for key in keys
            ):
                continue
        elif not keys or any(key in natural_all for key in keys):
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
        if primary_value:
            existing_primary.add(primary_value)
        natural_all.update(keys)
        if not primary_value:
            natural_idless.update(keys)
        inserted += 1
    return inserted
