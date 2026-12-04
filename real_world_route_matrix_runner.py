"""Execute the deterministic real-world tourism route matrix and persist an auditable report.

This runner is QA-only. Its results measure software behavior under controlled
inputs; they are NOT a substitute for live HDV field pilot evidence.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import journey_engine.engine as engine_module
from journey_engine import JourneyIntelligenceEngine
from data.system.real_world_route_matrix import build_real_world_route_matrix

REPORT_PATH = Path("data/acquisition/real_world_route_matrix_report.json")


def _weather(_place):
    return [
        {
            "date": f"2026-12-{2+i:02d}",
            "condition": "Mưa" if i == 1 else "Trời quang",
            "code": 61 if i == 1 else 0,
            "tmin": 20,
            "tmax": 28,
            "rain": 60 if i == 1 else 10,
            "wind": 15,
        }
        for i in range(7)
    ]


def _route(_coords):
    return {
        "ok": True,
        "provider": "qa-osrm",
        "freshness": {"state": "LIVE"},
        "data": {"routes": [{"distance": 42000, "duration": 3600}]},
    }


def _checks(row, result):
    expected_days = row["days"]
    days = result.get("days") or []
    weather = result.get("weather") or {}
    impact = result.get("weather_impact") or []
    plan_b = result.get("plan_b") or []
    quality = (result.get("quality") or {}).get("score")

    return {
        "day_place_coverage": len(days) == expected_days and all(d.get("places") for d in days),
        "route_order": [d.get("day") for d in days] == list(range(1, expected_days + 1)),
        "weather_7_day": bool(weather) and all(len(v) == 7 for v in weather.values()),
        "weather_impact": len(impact) == len(days),
        "plan_b": len(plan_b) == len(days),
        "quality_score": isinstance(quality, (int, float)) and quality >= 0,
    }


def run_matrix() -> dict:
    original_route = engine_module.OPEN_API_ADAPTER.route
    engine_module.OPEN_API_ADAPTER.route = _route
    rows = build_real_world_route_matrix()
    results = []
    try:
        engine = JourneyIntelligenceEngine(weather_provider=_weather)
        for row in rows:
            raw = "\n".join(
                f"Ngày {i+1}: {row['places'][i % len(row['places'])]}" for i in range(row["days"])
            )
            try:
                output = engine.analyze(row["name"], raw)
                checks = _checks(row, output)
                failed_checks = [name for name, passed in checks.items() if not passed]
                results.append({
                    "route_id": row["route_id"],
                    "name": row["name"],
                    "route_type": row["route_type"],
                    "condition": row["condition"],
                    "status": "PASS" if not failed_checks else "FAIL",
                    "checks": checks,
                    "failed_checks": failed_checks,
                    "quality_score": (output.get("quality") or {}).get("score"),
                    "expected_days": row["days"],
                    "observed_days": len(output.get("days") or []),
                })
            except Exception as exc:
                results.append({
                    "route_id": row["route_id"],
                    "name": row["name"],
                    "route_type": row["route_type"],
                    "condition": row["condition"],
                    "status": "FAIL",
                    "checks": {},
                    "failed_checks": ["execution_error"],
                    "error": f"{type(exc).__name__}: {exc}",
                })
    finally:
        engine_module.OPEN_API_ADAPTER.route = original_route

    total = len(results)
    passed = sum(r["status"] == "PASS" for r in results)
    failed = total - passed
    check_failures = Counter(
        check for r in results for check in r.get("failed_checks", [])
    )
    type_counts = Counter(r["route_type"] for r in results)
    condition_counts = Counter(r["condition"] for r in results)
    scores = [
        float(r["quality_score"]) for r in results
        if isinstance(r.get("quality_score"), (int, float))
    ]

    report = {
        "schema_version": "1.0",
        "matrix_version": "30-routes-x-4-conditions",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "execution_mode": "deterministic_qa",
        "field_pilot_equivalent": False,
        "total_cases": total,
        "passed_cases": passed,
        "failed_cases": failed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "route_type_counts": dict(sorted(type_counts.items())),
        "condition_counts": dict(sorted(condition_counts.items())),
        "failure_by_check": dict(sorted(check_failures.items())),
        "blocking_cases": [r["route_id"] for r in results if r["status"] != "PASS"],
        "average_quality_score": round(statistics.mean(scores), 4) if scores else None,
        "quality_score_count": len(scores),
        "weather_7_day_coverage_rate": round(
            sum(bool(r["checks"].get("weather_7_day")) for r in results) / total, 4
        ) if total else 0.0,
        "plan_b_coverage_rate": round(
            sum(bool(r["checks"].get("plan_b")) for r in results) / total, 4
        ) if total else 0.0,
        "results": results,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


if __name__ == "__main__":
    report = run_matrix()
    print(
        "REAL_WORLD_ROUTE_MATRIX_REPORT "
        f"total={report['total_cases']} "
        f"passed={report['passed_cases']} "
        f"failed={report['failed_cases']} "
        f"pass_rate={report['pass_rate']:.2%}"
    )
    raise SystemExit(1 if report["failed_cases"] else 0)
