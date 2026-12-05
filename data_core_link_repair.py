"""Safe, field-limited reconciliation for generated knowledge references."""

from typing import Any


def should_skip_legacy_auto_knowledge(kind: str, record_id: str, core_knowledge_ids: set[str]) -> bool:
    """Prefer the linked core representation when the same generated ID exists."""
    return kind == "knowledge" and str(record_id or "") in core_knowledge_ids


def reconcile_auto_knowledge_links(
    existing: dict[str, Any],
    canonical: dict[str, Any],
    destination_ids: set[str],
    admin_ids: set[str],
) -> dict[str, Any]:
    """Repair only dangling/missing links on generated records; preserve all other fields."""
    result = dict(existing)
    record_id = str(result.get("knowledge_id") or "")
    if not record_id.startswith("kn:auto:"):
        return result

    for field, allowed in (("destination_id", destination_ids), ("admin_id", admin_ids)):
        current = result.get(field)
        proposed = canonical.get(field)
        if proposed and str(proposed) in allowed:
            if not current or str(current) not in allowed:
                result[field] = str(proposed)
        elif current and str(current) not in allowed:
            result[field] = None
        elif not current:
            result[field] = None
    return result
