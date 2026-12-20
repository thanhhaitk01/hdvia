"""HDVIA Real-World Readiness gates.

Pure, deterministic release-gate logic. It does not claim readiness from a
single demo; readiness is evaluated from measurable evidence collected by QA,
pilot telemetry, monitoring and recovery drills.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import math
from typing import Any, Mapping

@dataclass(frozen=True)
class GateResult:
    gate: str
    status: str
    score: float
    target: float
    evidence: tuple[str, ...] = ()
    @property
    def passed(self) -> bool:
        return self.status == "PASS"

@dataclass(frozen=True)
class ReadinessReport:
    gates: tuple[GateResult, ...]
    release_stage: str
    blockers: tuple[str, ...]
    next_actions: tuple[str, ...]
    @property
    def ready_for_public_beta(self) -> bool:
        return self.release_stage in {"PUBLIC_BETA_READY", "OFFICIAL_GATE", "OFFICIAL"}
    @property
    def ready_for_official(self) -> bool:
        return self.release_stage == "OFFICIAL"
    def to_dict(self) -> dict[str, Any]:
        return {
            "gates": [asdict(g) for g in self.gates],
            "release_stage": self.release_stage,
            "blockers": list(self.blockers),
            "next_actions": list(self.next_actions),
            "ready_for_public_beta": self.ready_for_public_beta,
            "ready_for_official": self.ready_for_official,
        }

DEFAULT_TARGETS = {
    "system_stability": 0.99,
    "intelligence_evidence": 0.90,
    "real_world_routes": 0.95,
    "pilot_users": 0.90,
    "monitoring": 1.00,
    "recovery": 1.00,
}

def _gate(name: str, score: float, target: float, evidence: list[str]) -> GateResult:
    # Unknown, malformed and out-of-range telemetry is not evidence.
    # In particular NaN must not be clamped to a perfect score.
    if (type(score) not in (int, float) or not 0.0 <= score <= 1.0
            or not math.isfinite(score)):
        return GateResult(name, "BLOCKED", 0.0, target,
                          (*evidence, "INVALID_OR_MISSING_METRIC"))
    return GateResult(name, "PASS" if score >= target else "BLOCKED",
                      round(score, 4), target, tuple(evidence))

def evaluate_readiness(metrics: Mapping[str, Any], *, targets: Mapping[str, float] | None = None) -> ReadinessReport:
    t = dict(DEFAULT_TARGETS)
    if targets:
        for k, v in targets.items():
            # Invalid thresholds must not silently weaken a release gate.
            if (k not in DEFAULT_TARGETS or type(v) not in (int, float)
                    or not 0.0 < v <= 1.0 or not math.isfinite(v)):
                raise ValueError("Invalid readiness threshold")
            t[k] = v
    gates = (
        _gate("system_stability", metrics.get("system_stability", 0), t["system_stability"],
              ["release QA", "regression suite", "deployment health"]),
        _gate("intelligence_evidence", metrics.get("intelligence_evidence", 0), t["intelligence_evidence"],
              ["evidence validation", "live research benchmark"]),
        _gate("real_world_routes", metrics.get("real_world_routes", 0), t["real_world_routes"],
              ["real-world route matrix", "route/itinerary QA"]),
        _gate("pilot_users", metrics.get("pilot_users", 0), t["pilot_users"],
              ["HDV pilot feedback", "field issue closure"]),
        _gate("monitoring", metrics.get("monitoring", 0), t["monitoring"],
              ["health checks", "alerting", "observability"]),
        _gate("recovery", metrics.get("recovery", 0), t["recovery"],
              ["rollback drill", "backup/restore drill"]),
    )
    failed = [g.gate for g in gates if not g.passed]
    if failed:
        stage = "HARDENING"
    elif metrics.get("pilot_complete", False) is not True:
        stage = "PILOT"
    elif metrics.get("public_beta_complete", False) is not True:
        stage = "PUBLIC_BETA_READY"
    elif metrics.get("official_launch_approved", False) is not True:
        stage = "OFFICIAL_GATE"
    else:
        stage = "OFFICIAL"
    blockers = tuple(failed)
    actions = tuple(f"Đạt cổng {gate} và cung cấp bằng chứng kiểm thử thực tế." for gate in failed)
    if not actions and stage == "PILOT":
        actions = ("Chạy pilot có kiểm soát và đóng toàn bộ lỗi nghiêm trọng trước khi mở rộng.",)
    elif not actions and stage == "PUBLIC_BETA_READY":
        actions = ("Mở Public Beta có kiểm soát, theo dõi telemetry và lỗi thực tế.",)
    elif not actions and stage == "OFFICIAL_GATE":
        actions = ("Hội đủ hồ sơ phê duyệt ra mắt chính thức và kế hoạch giám sát.",)
    return ReadinessReport(gates, stage, blockers, actions)

def build_route_matrix_summary(results: list[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for row in results if str(row.get("status", "")).upper() == "PASS")
    return {
        "total_routes": total,
        "passed_routes": passed,
        "failed_routes": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "blocking_routes": [
            row.get("route_id") for row in results
            if str(row.get("status", "")).upper() != "PASS" and row.get("route_id")
        ],
    }
