"""HDVIA 1.0: bounded evolution planning and operational recovery coordination.

This is deliberately not a source-code agent or release authority.
Existing capability IDs 01–26 and their acceptance evidence stay unchanged.
"""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path

EXTENSIONS = (
    ("27", "evolution", "PROJECT 180 supervised evolution planning"),
    ("28", "operations", "Self-healing and bounded recovery planning"),
)
ROADMAP = (
    ("2.0", 1, 30, "supervised evolution"),
    ("3.0", 31, 60, "tourism intelligence"),
    ("4.0", 61, 90, "ecosystem"),
    ("5.0", 91, 120, "commercialization"),
    ("6.0", 121, 150, "internationalization"),
    ("7.0", 151, 180, "international tourism platform"),
)
OUTCOMES = {"success", "failure", "cancelled", "skipped", "unknown"}


def extension_inventory():
    return [{"id": i, "group": group, "name": name, "acceptance": "NOT_VERIFIED"}
            for i, group, name in EXTENSIONS]


def plan(sha, *, self_qa="unknown", integrity="unknown", threshold="unknown",
         regression="unknown", learning="unknown"):
    """Evaluate explicit CI outcomes; never infer production acceptance."""
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("exact commit SHA required")
    checks = {"self_qa": self_qa, "integrity": integrity, "threshold": threshold,
              "regression": regression, "learning": learning}
    if any(not isinstance(v, str) or v not in OUTCOMES for v in checks.values()):
        raise ValueError("invalid check outcome")
    actions = []
    for name, outcome in checks.items():
        if outcome == "success":
            continue
        action = "COLLECT_MISSING_EVIDENCE"
        if outcome == "failure":
            action = ("PRESERVE_AND_REVIEW_LEARNING_OUTPUT" if name == "learning"
                      else "DIAGNOSE_AND_PROPOSE_TESTED_PATCH")
        actions.append({"check": name, "outcome": outcome, "action": action,
                        "automatic_production_write": False})
    return {"sha": sha, "mode": "PLAN_ONLY", "legacy_capabilities": 26,
            "extensions": extension_inventory(), "inventory_total": 28,
            "checks": checks, "actions": actions,
            "project_180": {"state": "LOCKED_PENDING_1_0_RELEASE_APPROVAL",
                            "roadmap": [{"version": v, "day_from": a, "day_to": b, "goal": g}
                                        for v, a, b, g in ROADMAP]},
            "automatic_recovery_scope": ["bounded_read_retry", "checkpoint_resume",
                                         "non_force_conflict_free_sync"],
            "formal_acceptance": "LOCKED", "production_write": False,
            "release_authorized": False, "schema_change_authorized": False,
            "role_change_authorized": False, "external_ai_calls": 0}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sha", required=True)
    for flag in ("self-qa", "integrity", "threshold", "regression", "learning"):
        p.add_argument("--" + flag, choices=sorted(OUTCOMES), default="unknown")
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    report = plan(a.sha, self_qa=a.self_qa, integrity=a.integrity,
                  threshold=a.threshold, regression=a.regression, learning=a.learning)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"sha": report["sha"], "inventory_total": 28,
                      "open_checks": len(report["actions"]),
                      "formal_acceptance": "LOCKED"}))


if __name__ == "__main__":
    main()
