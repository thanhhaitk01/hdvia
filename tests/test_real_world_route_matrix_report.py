from pathlib import Path
import json

from real_world_route_matrix_runner import REPORT_PATH, run_matrix


def test_real_world_route_matrix_report_is_auditable():
    report = run_matrix()
    assert report["total_cases"] == 120
    assert report["passed_cases"] + report["failed_cases"] == 120
    assert 0.0 <= report["pass_rate"] <= 1.0
    assert report["field_pilot_equivalent"] is False
    assert report["execution_mode"] == "deterministic_qa"
    assert Path(REPORT_PATH).exists()

    saved = json.loads(Path(REPORT_PATH).read_text(encoding="utf-8"))
    assert saved["total_cases"] == report["total_cases"]
    assert len(saved["results"]) == 120
    assert set(saved["condition_counts"]) == {"changed_plan", "normal", "peak", "rain"}


def test_changed_plan_cases_preserve_the_full_requested_day_count():
    report = run_matrix()
    changed_plan = [row for row in report["results"] if row["condition"] == "changed_plan"]
    assert len(changed_plan) == 30
    assert all(row["observed_days"] == row["expected_days"] for row in changed_plan)
