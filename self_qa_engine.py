"""HDVIA 2.4 learned-record self QA.

Runs as a real workflow step instead of being an import-only helper.
It audits learned JSON/JSONL artifacts, reports malformed or incomplete
records, and writes a deterministic QA report for the next learning cycle.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from media_warehouse import license_reuse_allowed

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "data" / "system" / "self_qa_report.json"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate(record: dict[str, Any]) -> dict[str, Any]:
    required = ("entity_id", "source", "confidence")
    missing = [k for k in required if not record.get(k)]
    try:
        confidence = float(record.get("confidence", 0) or 0)
    except (TypeError, ValueError):
        confidence = -1.0
    passed = not missing and 0 <= confidence <= 1
    return {"passed": passed, "missing": missing, "confidence": confidence}


def audit_jsonl(path: Path) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "records": 0,
              "invalid_json": 0, "failed_records": 0, "errors": []}
    if not path.exists():
        return result
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        result["records"] += 1
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            result["invalid_json"] += 1
            result["errors"].append({"line": line_no, "error": str(exc)[:200]})
            continue
        if not isinstance(row, dict):
            result["failed_records"] += 1
            result["errors"].append({"line": line_no, "error": "record_not_object"})
            continue
        check = validate(row)
        if not check["passed"]:
            result["failed_records"] += 1
            result["errors"].append({"line": line_no, **check})
    result["passed"] = result["invalid_json"] == 0 and result["failed_records"] == 0
    return result


def audit_research_memory(path: Path) -> dict[str, Any]:
    """Validate research-memory records against their own schema, not evidence rows."""
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "records": 0,
              "invalid_json": 0, "failed_records": 0, "errors": []}
    if not path.exists():
        result["passed"] = True
        return result
    required = ("memory_id", "question", "decision", "source_stats", "observed_at")
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        result["records"] += 1
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            result["invalid_json"] += 1
            result["errors"].append({"line": line_no, "error": str(exc)[:200]})
            continue
        if not isinstance(row, dict):
            result["failed_records"] += 1
            result["errors"].append({"line": line_no, "error": "record_not_object"})
            continue
        missing = [key for key in required if row.get(key) in (None, "")]
        if not isinstance(row.get("source_stats"), dict):
            missing.append("source_stats_object")
        if missing:
            result["failed_records"] += 1
            result["errors"].append({"line": line_no, "missing": missing})
    result["passed"] = result["invalid_json"] == 0 and result["failed_records"] == 0
    return result


def audit_unique_ids(path: Path, id_field: str) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "id_field": id_field, "duplicates": 0, "checked": 0, "passed": True}
    if not path.exists():
        return result
    seen = set()
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        value = row.get(id_field)
        if not value:
            continue
        result["checked"] += 1
        if value in seen:
            result["duplicates"] += 1
        else:
            seen.add(value)
    result["passed"] = result["duplicates"] == 0
    return result


def audit_current_revisions(path: Path) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "duplicate_current_keys": 0, "checked": 0, "passed": True}
    if not path.exists():
        return result
    seen = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict) or row.get("status") != "VERIFIED":
            continue
        key = row.get("knowledge_id")
        if not key:
            continue
        result["checked"] += 1
        revision = row.get("revision", 1)
        identity = (str(key), str(revision))
        if identity in seen:
            result["duplicate_current_keys"] += 1
        else:
            seen.add(identity)
    # Different revisions of the same knowledge_id are legal.
    result["passed"] = result["duplicate_current_keys"] == 0
    return result


def audit_media_index(path: Path) -> dict[str, Any]:
    """Reject any media record marked verified without explicit pixel evidence."""
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "records": 0,
              "failed_records": 0, "errors": []}
    if not path.exists():
        result["passed"] = True
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        result["failed_records"] = 1
        result["errors"].append({"error": str(exc)[:200]})
        result["passed"] = False
        return result
    records = data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list):
        result["failed_records"] = 1
        result["errors"].append({"error": "records_array_missing"})
        result["passed"] = False
        return result
    for index, row in enumerate(records):
        result["records"] += 1
        if not isinstance(row, dict):
            result["failed_records"] += 1
            result["errors"].append({"index": index, "error": "record_not_object"})
            continue
        marked_verified = bool(row.get("verified")) or row.get("status") in {"VERIFIED", "PIXEL_VERIFIED"}
        if not marked_verified:
            continue
        visual = row.get("visual_verification") or {}
        observed = visual.get("observed_subjects")
        try:
            visual_score = float(visual.get("score", 0) or 0)
        except (TypeError, ValueError):
            visual_score = -1
        rights_ok = (
            license_reuse_allowed(row.get("license"))
            and str(row.get("url") or "").lower().startswith("https://")
            and str(row.get("source_url") or "").lower().startswith("https://")
        )
        pixel_ok = (
            row.get("image_status") == "PIXEL_VERIFIED"
            and visual.get("status") == "VERIFIED"
            and visual_score >= 85
            and str(visual.get("verdict") or "").upper() == "MATCH"
            and isinstance(observed, list)
            and any(str(x).strip() for x in observed)
            and not visual.get("contradictions")
            and rights_ok
        )
        if not pixel_ok:
            result["failed_records"] += 1
            result["errors"].append({"index": index, "media_id": row.get("media_id"),
                                     "error": "verified_without_pixel_or_reuse_rights_evidence"})
    result["passed"] = result["failed_records"] == 0
    return result


def audit_auto_seed_media(path: Path) -> dict[str, Any]:
    """Ensure legacy active media references carry explicit pixel-verification evidence."""
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "records": 0,
              "failed_records": 0, "errors": []}
    if not path.exists():
        result["passed"] = True
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        result["failed_records"] = 1
        result["errors"].append({"error": str(exc)[:200]})
        result["passed"] = False
        return result
    media = ((data.get("legacy") or {}).get("media") or []) if isinstance(data, dict) else []
    for index, row in enumerate(media):
        result["records"] += 1
        if not isinstance(row, dict) or row.get("status") != "ACTIVE":
            continue
        visual = row.get("visual_verification") or {}
        observed = visual.get("observed_subjects")
        try:
            visual_score = float(visual.get("score", 0) or 0)
        except (TypeError, ValueError):
            visual_score = -1
        rights_ok = (
            license_reuse_allowed(row.get("license"))
            and str(row.get("url") or "").lower().startswith("https://")
            and str(row.get("source") or "").lower().startswith("https://")
        )
        pixel_ok = (
            row.get("image_status") == "PIXEL_VERIFIED"
            and visual.get("status") == "VERIFIED"
            and visual_score >= 85
            and str(visual.get("verdict") or "").upper() == "MATCH"
            and isinstance(observed, list)
            and any(str(x).strip() for x in observed)
            and not visual.get("contradictions")
            and rights_ok
        )
        if not pixel_ok:
            result["failed_records"] += 1
            result["errors"].append({"index": index, "media_id": row.get("media_id"),
                                     "error": "active_media_without_pixel_or_reuse_rights_evidence"})
    result["passed"] = result["failed_records"] == 0
    return result


def audit_json(path: Path) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "valid_json": True}
    if not path.exists():
        result["passed"] = True
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        result["top_level_type"] = type(data).__name__
        result["passed"] = True
    except json.JSONDecodeError as exc:
        result["valid_json"] = False
        result["passed"] = False
        result["error"] = str(exc)[:300]
    return result


def run() -> dict[str, Any]:
    checks = [
        audit_jsonl(ROOT / "data" / "warehouse" / "validated_knowledge.jsonl"),
        audit_research_memory(ROOT / "data" / "warehouse" / "research_memory.jsonl"),
        audit_media_index(ROOT / "data" / "warehouse" / "media_index.json"),
        audit_auto_seed_media(ROOT / "data" / "warehouse" / "auto_seed.json"),
        audit_json(ROOT / "data" / "acquisition" / "autonomous_learning_loop.json"),
        audit_json(ROOT / "data" / "system" / "manifest.json"),
        audit_unique_ids(ROOT / "data" / "warehouse" / "knowledge_events.jsonl", "event_id"),
        audit_unique_ids(ROOT / "data" / "warehouse" / "research_memory.jsonl", "memory_id"),
        audit_unique_ids(ROOT / "data" / "warehouse" / "research_completion_ledger.jsonl", "record_id"),
        audit_unique_ids(ROOT / "data" / "warehouse" / "downstream_propagation_receipts.jsonl", "receipt_id"),
        audit_current_revisions(ROOT / "data" / "warehouse" / "validated_knowledge.jsonl"),
    ]
    failures = [c for c in checks if not c.get("passed", True)]
    report = {
        "version": "2.4.5",
        "checked_at": now(),
        "passed": not failures,
        "checks": checks,
        "failure_count": len(failures),
        "policy": "QA_REPORT_ONLY; source-backed records require explicit pixel evidence before media is marked verified",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    report = run()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report.get("passed"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
