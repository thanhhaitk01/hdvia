"""The candidate job must evaluate one exact checkout and publish no raw responses."""
import ast
from pathlib import Path
from textwrap import dedent


FLOW = (Path(__file__).resolve().parents[1] / ".github/workflows/hdvia-candidate-quality-gate.yml").read_text()


def test_candidate_workflow_has_one_stopped_checkout():
    assert FLOW.count("actions/checkout@") == 1
    assert "ref: ${{ github.sha }}" in FLOW
    assert "matrix:" not in FLOW and "baseline" not in FLOW
    assert "HDVIA_AUTOMATION_STOP: '1'" in FLOW
    assert "HDVIA_PRODUCTION_LEDGER_READ: '0'" in FLOW
    assert "HDVIA_LIVE_WEATHER: 'false'" in FLOW
    assert "qa.ci_fixture_replay tests --offline" in FLOW
    assert "latest_report.json" not in FLOW
    assert "full_report.json" not in FLOW


def test_candidate_workflow_consumes_single_verified_scorecard():
    programs = [dedent(block.partition("\n          PY\n")[0])
                for block in FLOW.split("python - <<'PY'\n")[1:]]
    gate, audit = programs
    for source in programs:
        ast.parse(source)
        assert "with offline():" in source
    assert gate.count("loop.run_many(") == gate.count("loop.run_reference_checks(") == 1
    assert "save_report=False" in gate
    assert "observe_execution(question, result)" in gate
    assert "from qa.scorecard import build" in gate
    assert 'card = build(report, observations, target, expected_tree=tree)' in gate
    assert 'card["content_receipt"]' in gate
    assert 'passed = card["score"]["meets_quality"] is True and not card["failures"]' in gate
    assert 'question_score_role="OFFLINE_QUALITY_DIAGNOSTIC_ONLY"' in gate
    assert "offline_threshold_met=passed" in gate
    assert "quality_gate_pass" not in gate and "raise SystemExit" not in gate
    assert "if not passed:" in gate and "::warning::" in gate
    assert "continue-on-error" not in FLOW
