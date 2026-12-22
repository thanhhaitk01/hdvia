"""HDVIA data-integrity QA for evidence-backed knowledge and learning stores."""
from __future__ import annotations
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from source_independence_engine import SourceIndependenceEngine
from verification_policy_engine import VerificationPolicyEngine

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "data" / "system" / "self_qa_report.json"
POLICY = VerificationPolicyEngine()
INDEPENDENCE = SourceIndependenceEngine()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_research_memory(row: dict[str, Any]) -> dict[str, Any]:
    required = ("memory_id", "question", "domain", "decision", "source_stats")
    missing = [key for key in required if row.get(key) in (None, "", {})]
    stats = row.get("source_stats")
    if stats is not None and not isinstance(stats, dict):
        missing.append("source_stats_object")
    elif isinstance(stats, dict) and ("source_count" not in stats or "status" not in stats):
        missing.append("source_stats_source_count_status")
    return {"passed": not missing, "missing": missing}


def validate_knowledge(row: dict[str, Any]) -> dict[str, Any]:
    required = ("knowledge_id", "domain", "entity", "question", "value", "status",
                "confidence", "evidence_grade", "sources", "source_families", "provenance")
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
    provenance = row.get("provenance")
    if not isinstance(provenance, list) or not provenance:
        missing.append("provenance_nonempty")
        provenance = []

    comparable = []
    for item in provenance:
        if not isinstance(item, dict):
            continue
        claim = item.get("claim_value")
        if claim is None:
            claim = item.get("value")
        if claim is None or isinstance(claim, (dict, list, tuple, set)):
            continue
        comparable.append(item)

    actual_families = INDEPENDENCE.assess(comparable)["families"] if comparable else []
    declared = row.get("source_families")
    declared_families = sorted({str(x) for x in declared if str(x)}) if isinstance(declared, list) else []
    if not comparable:
        missing.append("comparable_provenance_required")
    if declared_families != actual_families:
        missing.append("source_families_must_match_comparable_provenance")
    if len(actual_families) < policy["min_families"]:
        missing.append("comparable_source_families_below_domain_policy")
    if len(actual_families) == 1 and confidence > 0.74:
        missing.append("single_family_confidence_cap")
    grade = str(row.get("evidence_grade") or "").upper()
    if grade == "MULTI_FAMILY" and len(actual_families) < 2:
        missing.append("multi_family_grade_requires_two_comparable_families")

    return {
        "passed": not missing,
        "missing": sorted(set(missing)),
        "confidence": confidence,
        "comparable_provenance": len(comparable),
        "actual_source_families": actual_families,
        "declared_source_families": declared_families,
    }


def audit_jsonl(path: Path, validator: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
                *, required: bool = False, min_records: int = 0) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "records": 0,
              "invalid_json": 0, "failed_records": 0, "errors": []}
    if not path.exists():
        result["passed"] = False if required else None
        if required:
            result["errors"].append({"error": "required_file_missing"})
        else:
            result["warning"] = "store_not_materialized_in_repository"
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


def audit_research_memory(path: Path) -> dict[str, Any]:
    """Legacy-aware audit for nested research-memory records."""
    return audit_jsonl(path, validate_research_memory, required=False, min_records=0)


def audit_unique_ids(path: Path, id_field: str, identity_fields: tuple[str, ...] | None = None) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "id_field": id_field,
              "duplicates": 0, "repeated_records": 0, "invalid_records": 0, "checked": 0, "passed": True}
    if not path.exists():
        return result
    seen = {}
    for line in path.read_bytes().splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            result["invalid_records"] += 1
            continue
        if not isinstance(row, dict):
            result["invalid_records"] += 1
            continue
        value = row.get(id_field)
        if not value:
            continue
        result["checked"] += 1
        identity = ({field: row.get(field) for field in identity_fields}
                    if identity_fields else row)
        fingerprint = json.dumps(identity, ensure_ascii=False, sort_keys=True)
        if value in seen:
            if seen[value] == fingerprint:
                result["repeated_records"] += 1
            else:
                result["duplicates"] += 1
        else:
            seen[value] = fingerprint
    result["passed"] = not (result["duplicates"] or result["invalid_records"])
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
        identity = (str(key), str(row.get("revision", 1)))
        if identity in seen:
            result["duplicate_current_keys"] += 1
        else:
            seen.add(identity)
    result["passed"] = result["duplicate_current_keys"] == 0
    return result


def audit_json(path: Path, *, required: bool = False, validate: Callable[[Any], bool] | None = None) -> dict[str, Any]:
    result = {"path": str(path.relative_to(ROOT)), "exists": path.exists(), "valid_json": True}
    if not path.exists():
        result["passed"] = not required
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        result["top_level_type"] = type(data).__name__
        result["passed"] = validate(data) if validate else True
    except json.JSONDecodeError as exc:
        result["valid_json"] = False
        result["passed"] = False
        result["error"] = str(exc)[:300]
    return result


def candidate_learning_completed(data: Any) -> bool:
    if not isinstance(data, dict) or data.get("ok") is not True:
        return False
    execution = data.get("execution")
    return (isinstance(execution, dict) and execution.get("ok") is True
            and execution.get("stopped") is False and type(execution.get("promoted_claims")) is int
            and execution["promoted_claims"] == 0)


def run() -> dict[str, Any]:
    warehouse = ROOT / "data" / "warehouse"
    # Code-only PR regression runs may not contain runtime-generated warehouse
    # files. The live learning workflow explicitly enables the strict gate
    # after acquisition and sync, so missing learned data cannot pass release QA.
    require_learned_store = os.environ.get("HDVIA_REQUIRE_LEARNED_STORE", "0") == "1"
    candidate_run = os.environ.get("HDVIA_LEARNING_CANDIDATE_ONLY") == "1"
    checks = [
        audit_jsonl(warehouse / "validated_knowledge.jsonl", validate_knowledge,
                    required=require_learned_store, min_records=1 if require_learned_store else 0),
        audit_jsonl(warehouse / "research_memory.jsonl", validate_research_memory,
                    required=require_learned_store, min_records=1 if require_learned_store else 0),
        audit_json(ROOT / "data" / "acquisition" / "autonomous_learning_loop.json", required=candidate_run,
                   validate=candidate_learning_completed if candidate_run else None),
        audit_json(ROOT / "data" / "system" / "manifest.json"),
        audit_unique_ids(warehouse / "knowledge_events.jsonl", "event_id"),
        audit_unique_ids(warehouse / "research_memory.jsonl", "memory_id"),
        audit_unique_ids(warehouse / "research_completion_ledger.jsonl", "record_id", ("completion_id", "state_fingerprint")),
        audit_unique_ids(warehouse / "downstream_propagation_receipts.jsonl", "receipt_id"),
        audit_current_revisions(warehouse / "validated_knowledge.jsonl"),
    ]
    if candidate_run:
        from evidence_content import valid_content_binding
        candidates = warehouse / "research_evidence_candidates.jsonl"
        checks.extend([
            audit_jsonl(candidates, lambda row: {"passed": (
                row.get("publication_status") == "NOT_PUBLISHED" and bool(row.get("evidence_id"))
                and bool(row.get("source")) and valid_content_binding(row)
            )}),
            audit_unique_ids(candidates, "evidence_id"),
        ])
    failures = [check for check in checks if check.get("passed") is False]
    warnings = [check for check in checks if check.get("passed") is None]
    verified_check = next((x for x in checks if x.get("path", "").endswith("validated_knowledge.jsonl")), {})
    memory_check = next((x for x in checks if x.get("path", "").endswith("research_memory.jsonl")), {})
    report = {
        "version": "2.4.7",
        "checked_at": now(),
        "passed": not failures,
        "verified_knowledge_records": verified_check.get("records", 0),
        "research_memory_records": memory_check.get("records", 0),
        "checks": checks,
        "failure_count": len(failures),
        "warning_count": len(warnings),
        "warnings": warnings,
        "policy": "RELEASE_BLOCKED_ON_DATA_INTEGRITY_FAILURE; VERIFIED records require comparable source-backed provenance",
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
