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
