"""HDVIA data-integrity QA.

Audits each persisted store against its own schema. Research memory is a record
of decisions and source statistics, not a promoted fact; only validated
knowledge is checked against the evidence/provenance contract.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from verification_policy_engine import VerificationPolicyEngine

ROOT = Path(__file__).resolve().parent
POLICY = VerificationPolicyEngine()
REPORT = ROOT / "data" / "system" / "self_qa_report.json"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_research_memory(row: dict[str, Any]) -> dict[str, Any]:
    required = ("memory_id", "question", "domain", "decision", "observed_at", "source_stats")
    missing = [key for key in required if row.get(key) in (None, "", {})]
    stats = row.get("source_stats")
    if stats is not None and not isinstance(stats, dict):
        missing.append("source_stats_object")
    return {"passed": not missing, "missing": missing}


def validate_knowledge(row: dict[str, Any]) -> dict[str, Any]:
    required = ("knowledge_id", "domain", "entity", "question", "value", "status", "confidence",
                "evidence_grade", "sources", "source_families", "provenance")
    missing = [key for key in required if row.get(key) in (None, "", [], {})]
    try:
        confidence = float(row.get("confidence", -1))
    except (TypeError, ValueError):
        confidence = -1.0
    if not 0 <= confidence <= 1:
        missing.append("confidence_range")
    domain = str(row.get("domain") or "GENERAL").upper()
    policy = POLICY.policy(domain)
    if confidence < policy["min_confidence"]:
        missing.append("confidence_below_domain_policy")
    if str(row.get("status", "")).upper() != "VERIFIED":
        missing.append("status_VERIFIED")
    if not isinstance(row.get("sources"), list) or not row.get("sources"):
        missing.append("sources_nonempty")
    if not isinstance(row.get("source_families"), list) or len(row.get("source_families", [])) < policy["min_families"]:
        missing.append("source_families_below_domain_policy")
    if not isinstance(row.get("provenance"), list) or len(row.get("provenance", [])) < policy["min_families"]:
        missing.append("provenance_below_domain_policy")
    return {"passed": not missing, "missing": sorted(set(missing)), "confidence": confidence}


def audit_jsonl(path: Path, validator: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
                *, required: bool = True, min_records: int = 0) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "records": 0,
              "invalid_json": 0, "failed_records": 0, "errors": []}
    if not path.exists():
        result["passed"] = not required
        if required:
            result["errors"].append({"error": "required_file_missing"})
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
        if validator:
            check = validator(row)
            if not check["passed"]:
                result["failed_records"] += 1
                result["errors"].append({"line": line_no, **check})
    result["passed"] = (result["invalid_json"] == 0 and result["failed_records"] == 0
                        and result["records"] >= min_records)
    if result["records"] < min_records:
        result["errors"].append({"error": "record_count_below_minimum", "minimum": min_records})
    return result


def audit_unique_ids(path: Path, id_field: str) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "id_field": id_field, "duplicates": 0,
              "missing_ids": 0, "checked": 0, "passed": True}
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
            result["missing_ids"] += 1
            continue
        result["checked"] += 1
        if value in seen:
            result["duplicates"] += 1
        else:
            seen.add(value)
    result["passed"] = result["duplicates"] == 0 and result["missing_ids"] == 0
    return result


def audit_current_revisions(path: Path) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "duplicate_current_keys": 0,
              "checked": 0, "passed": True}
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
        identity = (str(key), str(row.get("revision", 1)))
        if identity in seen:
            result["duplicate_current_keys"] += 1
        else:
            seen.add(identity)
    result["passed"] = result["duplicate_current_keys"] == 0
    return result


def audit_json(path: Path) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "valid_json": True}
    if not path.exists():
        result["passed"] = True
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        result["top_level_type"] = type(data).__name__
        result["passed"] = isinstance(data, (dict, list))
    except json.JSONDecodeError as exc:
        result["valid_json"] = False
        result["passed"] = False
        result["error"] = str(exc)[:300]
    return result


def run() -> dict[str, Any]:
    warehouse = ROOT / "data" / "warehouse"
    checks = [
        audit_jsonl(warehouse / "validated_knowledge.jsonl", validate_knowledge,
                    required=True, min_records=1),
        audit_jsonl(warehouse / "research_memory.jsonl", validate_research_memory,
                    required=True, min_records=1),
        audit_json(ROOT / "data" / "acquisition" / "autonomous_learning_loop.json"),
        audit_json(ROOT / "data" / "system" / "manifest.json"),
        audit_unique_ids(warehouse / "knowledge_events.jsonl", "event_id"),
        audit_unique_ids(warehouse / "research_memory.jsonl", "memory_id"),
        audit_unique_ids(warehouse / "research_completion_ledger.jsonl", "record_id"),
        audit_unique_ids(warehouse / "downstream_propagation_receipts.jsonl", "receipt_id"),
        audit_current_revisions(warehouse / "validated_knowledge.jsonl"),
    ]
    failures = [check for check in checks if not check.get("passed", True)]
    report = {
        "version": "2.4.5",
        "checked_at": now(),
        "passed": not failures,
        "checks": checks,
        "failure_count": len(failures),
        "policy": "RELEASE_BLOCKED_ON_DATA_INTEGRITY_FAILURE; only evidence-verified records may be promoted",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    report = run()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
