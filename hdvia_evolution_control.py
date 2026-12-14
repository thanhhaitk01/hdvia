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


# Many-to-many capability map. These are review responsibilities, not
# claims that the processes are implemented or accepted.
ABILITY_GROUPS = {
    "recognition": ("04", "05", "14"),
    "reasoning": ("07", "08", "09"),
    "discovery": ("01", "02", "07"),
    "verification": ("03", "05", "11", "12", "13", "14", "15", "16", "22", "26"),
    "knowledge": ("01", "04", "06"),
    "memory": ("06", "24", "25"),
    "coordination": ("17", "18", "21"),
    "recovery": ("19", "24", "28"),
    "optimization": ("20", "23", "25"),
    "critique": ("10", "19", "22"),
    "technology": ("20", "23", "27"),
    "evolution": ("19", "26", "27", "28"),
}
PROCESS_IDS = tuple(f"{n:02d}" for n in range(1, 29))


def capability_review(sha, observations=None):
    """Plan evidence collection from exact-commit, per-process observations.

    An observation is a reported check, not independent acceptance. No status
    is inferred from a module's presence, a related process, or aggregate CI.
    """
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("exact commit SHA required")
    if observations is None:
        observations = {}
    if not isinstance(observations, dict) or any(i not in PROCESS_IDS for i in observations):
        raise ValueError("invalid process observations")
    if set(i for ids in ABILITY_GROUPS.values() for i in ids) != set(PROCESS_IDS):
        raise ValueError("incomplete process coverage")
    rows = {}
    for i in PROCESS_IDS:
        observation = observations.get(i)
        if observation is None:
            state = "unknown"
        else:
            if (not isinstance(observation, dict)
                    or set(observation) != {"sha", "outcome", "evidence_id"}
                    or observation["sha"] != sha
                    or not isinstance(observation["outcome"], str)
                    or observation["outcome"] not in OUTCOMES
                    or not isinstance(observation["evidence_id"], str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}", observation["evidence_id"])):
                raise ValueError("invalid or stale process evidence")
            state = observation["outcome"]
        action = {"success": "INDEPENDENT_REVIEW_REQUIRED",
                  "failure": "DIAGNOSE_AND_PROPOSE_TESTED_PATCH"}.get(state, "COLLECT_MISSING_EVIDENCE")
        rows[i] = {"id": i, "reported_outcome": state, "next_action": action,
                   "evidence_id": observation["evidence_id"] if observation else None,
                   "acceptance": "NOT_VERIFIED"}
    groups = [{"id": name, "process_ids": list(ids),
               "reported_success": sum(rows[i]["reported_outcome"] == "success" for i in ids),
               "reported_failure": sum(rows[i]["reported_outcome"] == "failure" for i in ids),
               "acceptance": "NOT_VERIFIED"} for name, ids in ABILITY_GROUPS.items()]
    priority = {"failure": 0, "unknown": 1, "cancelled": 1, "skipped": 1, "success": 2}
    return {"mode": "PLAN_ONLY", "sha": sha, "groups": groups,
            "processes": sorted(rows.values(), key=lambda row: (priority[row["reported_outcome"]], row["id"])),
            "formal_acceptance": "LOCKED", "production_write": False,
            "release_authorized": False, "external_ai_calls": 0}


def extension_inventory():
    return [{"id": i, "group": group, "name": name, "acceptance": "NOT_VERIFIED"}
            for i, group, name in EXTENSIONS]


def plan(sha, *, self_qa="unknown", integrity="unknown", threshold="unknown",
         regression="unknown", learning="unknown", process_observations=None):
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
            "capability_review": capability_review(sha, process_observations),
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
