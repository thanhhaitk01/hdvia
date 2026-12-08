import json


def insert_missing_warehouse_records(
    connection, *, kind, id_field, records, admin_id, now,
    identity_fields=None, identity_groups=None, default_status="ACTIVE",
):
    """Insert missing rows by stable identifiers with natural-key fallback.

    Single-field identity groups are stable identifiers (aliases are allowed).
    Composite groups are natural keys. Distinct stable IDs remain distinct
    revisions even when their natural key is the same; natural keys suppress a
    duplicate only when one side lacks stable identifiers.
    """
    if identity_groups is not None:
        groups = tuple(tuple(group) for group in identity_groups)
    else:
        groups = tuple((field,) for field in (identity_fields or (id_field,)))
    groups = tuple(group for group in groups if group)
    stable_fields = tuple(group[0] for group in groups if len(group) == 1)
    natural_groups = tuple(group for group in groups if len(group) > 1)

    def identities(payload):
        stable = {
            (field, str(payload.get(field) or "").strip().casefold())
            for field in stable_fields
            if str(payload.get(field) or "").strip()
        }
        natural = set()
        for group in natural_groups:
            values = tuple(
                str(payload.get(field) or "").strip().casefold()
                for field in group
            )
            if all(values):
                natural.add((group, values))
        return stable, natural

    existing_stable = set()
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
        stable, natural = identities(payload)
        existing_stable.update(stable)
        natural_all.update(natural)
        if not stable:
            natural_idless.update(natural)

    pending = []
    inserted = 0
    for payload in records if isinstance(records, list) else []:
        if not isinstance(payload, dict):
            continue
        stable, natural = identities(payload)
        if stable:
            if stable.intersection(existing_stable) or natural.intersection(natural_idless):
                continue
        elif not natural or natural.intersection(natural_all):
            continue

        timestamp = now()
        pending.append((
            kind,
            json.dumps(payload, ensure_ascii=False),
            payload.get("status", default_status) or default_status,
            admin_id,
            timestamp,
            payload.get("updated_at", timestamp),
        ))
        existing_stable.update(stable)
        natural_all.update(natural)
        if not stable:
            natural_idless.update(natural)
        inserted += 1
        if len(pending) >= 100:
            connection.executemany(
                'INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)', pending)
            pending = []
    if pending:
        connection.executemany(
            'INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)', pending)
    return inserted
