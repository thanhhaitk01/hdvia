"""Four strengthened functions reuse existing owners, no real knowledge or paid calls."""
import os
from unittest.mock import patch
import pytest
from cognitive_control import attach, metacognitive_state
from hdvia_automation_control import Ledger, task_inputs, execute, validate_resource_budget
from test_hdvia_automation_control import inputs
from hdvia_evolution_control import plan, compare_technology_trial
from vercel_process_routing import routing_report

def test_metacognition_runs_on_existing_answer_path():
    result = {"answer": "Thiếu dữ liệu", "data_status": "UNKNOWN"}
    audit = attach({}, "Thông tin lịch sử", "HISTORY", [], [], result)["cognitive_control"]
    state = audit["metacognition"]
    assert state["state"] == "EVIDENCE_GAP"
    assert "history" in state["missing_dimensions"]
    assert not state["truth_verified"] and not state["execution_authorized"]
    assert result == {"answer": "Thiếu dữ liệu", "data_status": "UNKNOWN"}

def test_metacognition_never_converts_coverage_to_truth():
    base = {"status": "COVERAGE_PRESENT", "requested": ["history"], "coverage_unknown": []}
    assert metacognitive_state(base)["state"] == "COVERAGE_PRESENT_UNVERIFIED"
    assert metacognitive_state({**base, "missing_subject_count": 1})["state"] == "SCOPE_UNCERTAIN"
    assert metacognitive_state({**base, "typed_review": {"conflict_count": 1}})["state"] == "CONFLICT"

@pytest.mark.parametrize("parallel", [False, True])
def test_resource_stop_during_work_preserves_uncommitted_checkpoint(tmp_path, parallel):
    ledger = Ledger(tmp_path / "control.sqlite")
    try:
        ledger.seed(task_inputs(*inputs(2)))
        def stop_after_start(*args):
            result = execute(*args)
            os.environ["HDVIA_AUTOMATION_STOP"] = "1"
            return result
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0"}):
            with patch("hdvia_automation_control.execute", side_effect=stop_after_start):
                report = (ledger.parallel_cycle(max_starts=1, workers=1) if parallel
                          else ledger.cycle(max_starts=1))
            assert report["starts"] == 1 and report["checkpoint_delta"] == 0
            assert ledger.claim(100) is None
        assert ledger.stats()["checkpointed"] == 0
    finally:
        ledger.close()

@pytest.mark.parametrize("seconds", [float("nan"), float("inf"), True, 0, 121])
def test_invalid_resource_budgets(seconds):
    with pytest.raises(ValueError):
        validate_resource_budget(1, seconds)

def trial():
    baseline = {"sha": "a"*40, "suite_digest": "c"*64, "cases": 20,
                "passed": 18, "critical_failures": 0, "p95_ms": 100, "cost_microusd": 50}
    return {"baseline": baseline, "candidate": {**baseline, "sha": "b"*40, "passed": 19}}

def test_technology_comparison_only_recommends_review():
    pair = trial()
    result = plan("a"*40, technology_trial=pair)["technology_adaptation"]
    assert result["state"] == "INDEPENDENT_REVIEW_REQUIRED"
    assert not result["observations_verified"] and not result["integration_authorized"]
    pair["candidate"]["critical_failures"] = 1
    assert compare_technology_trial("a"*40, pair)["state"] == "HOLD_REGRESSION"
    pair["candidate"]["suite_digest"] = "d"*64
    with pytest.raises(ValueError):
        compare_technology_trial("a"*40, pair)

def test_supervision_does_not_confuse_local_tick_with_independent_monitor():
    env = {"VERCEL_ENV": "production", "HDVIA_NATIVE_CRON_ENABLED": "1", "CRON_SECRET": "x"*32}
    result = routing_report(env, {"state": "RECEIPT_PRESENT", "latest": {"slot": 10, "status":"WEATHER_COMPLETED", "weather_count":1, "weather_failed":0}}, clock=lambda:3000)
    review = result["supervision"]
    assert len(review["held_processes"]) == 7
    assert len(review["partial_processes"]) == 5
    assert len(review["plan_only_processes"]) == 2
    assert len(review["unobserved_processes"]) == 14
    assert review["accepted_process_count"] == 0
    assert not review["independent_monitor_verified"] and not review["clearance_authorized"]


def test_ten_technology_groups_preserve_ownership_and_hold_unverified_trials():
    from pathlib import Path
    from hdvia_process_registry import validate_technology_inventory,PROCESS_IDS,BRAIN_OWNERS,SUPPORT_OWNERS
    rows=validate_technology_inventory(Path(__file__).resolve().parents[1])
    assert [g["id"] for g in rows]==[f"{i:02}" for i in range(1,11)]
    owners=BRAIN_OWNERS|SUPPORT_OWNERS
    assert all(g["owner_file"]==owners[g["responsibility"]] and set(g["process_ids"])<=set(PROCESS_IDS)
               and g["pending_technology_trials"] and g["acceptance"]=="NOT_VERIFIED" for g in rows)
    assert all(not g[k] for g in rows for k in ("execution_authorized","data_acquisition_authorized",
        "provider_activation_authorized","integration_authorized","release_authorized"))
    review=plan("a"*40)["technology_review"]
    assert review==rows
    review[0]["process_ids"].clear()
    assert plan("a"*40)["technology_review"]==rows
    with pytest.raises(ValueError,match="Missing technology component"):
        validate_technology_inventory(Path("/nonexistent-qa-technology-fixture"))
