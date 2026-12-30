import xml.etree.ElementTree as ET
import json
import os

import pytest

from qa.phase1_regression import ROOT, PG, history, matches, partition, stopped_environment


def test_offline_lanes_keep_stop_and_remove_other_connections():
    parent = {
        "HDVIA_AUTOMATION_STOP": "1", "PATH": "test-path",
        "HDVIA_QA_KNOWLEDGE_DATABASE_URL": "test-placeholder",
    }
    assert stopped_environment(parent, ("PATH",)) == {
        "HDVIA_AUTOMATION_STOP": "1", "HDVIA_PRODUCTION_LEDGER_READ": "0", "PATH": "test-path",
    }
    with pytest.raises(ValueError, match="STOP=1"):
        stopped_environment({**parent, "HDVIA_AUTOMATION_STOP": "0"}, ("PATH",))
    with pytest.raises(ValueError, match="production ledger"):
        stopped_environment({**parent, "HDVIA_PRODUCTION_LEDGER_READ": "1"}, ("PATH",))


def test_local_research_model_keeps_process_stop(model_research_stop):
    from research_task_admission import research_stopped

    parent = os.environ.get("HDVIA_AUTOMATION_STOP")
    assert model_research_stop["HDVIA_AUTOMATION_STOP"] == "0"
    assert not research_stopped()
    model_research_stop["HDVIA_AUTOMATION_STOP"] = "1"
    assert research_stopped()
    assert os.environ.get("HDVIA_AUTOMATION_STOP") == parent


def test_contexts_are_disjoint_even_in_one_module():
    pg = next(iter(PG)) + "::test_db"
    b2 = "tests/test_b2_runtime_postgres.py::test_b2_runtime"
    clean, old = "tests/a.py::test_empty", "tests/a.py::test_seeded"
    nodes = [clean, old, pg, b2]
    assert partition(nodes, [old], 2) == {
        "clean-0": [clean], "history": [old], "postgres": [pg], "postgres-b2": [b2]}
    for invalid in ([pg], [b2], [old, old], ["missing"], []):
        with pytest.raises(ValueError):
            partition(nodes, invalid, 2)


def test_replay_refuses_checkout():
    with pytest.raises(ValueError, match="checkout"):
        history(ROOT)


def test_duplicate_receipt_cannot_mask_missing_test():
    ids = ["tests/a.py::Test::test_x[a/b]", "tests/a.py::Test::test_y"]
    x, y = [ET.Element("testcase", classname="tests.a.Test", name=name)
            for name in ("test_x[a/b]", "test_y")]
    assert matches(ids, [y, x])
    assert not matches(ids, [x, x])


def test_execution_observations_bind_sha_and_ignore_failed_case_traces(tmp_path):
    from qa.clean_foundation_ci import execution_observations
    from qa.unified_learning_handoff import _digest

    sha = "a" * 40
    suite = ET.Element("testsuite")
    case = ET.SubElement(suite, "testcase", classname="tests.fixture", name="integration")
    properties = ET.SubElement(case, "properties")
    trace = {"target_sha": sha, "process_ids": ["04"], "handoff": ["recognition", "reasoning"],
             "observed": {"revision": 1}}
    prop = ET.SubElement(properties, "property", name="hdvia.execution.v1",
                         value=json.dumps({**trace, "trace_sha256": _digest(trace)}))
    report = tmp_path / "fixture.xml"
    ET.ElementTree(suite).write(report)
    result = execution_observations([report], sha)
    assert result["traces"][0]["test"] == "tests.fixture::integration"
    assert len(result["processes"]) == 28 and len(result["handoffs"]) == 11
    assert sum(row["state"] == "ISOLATED_TRACE_OBSERVED" for row in result["processes"]) == 1
    assert sum(row["state"] == "ISOLATED_TRACE_OBSERVED" for row in result["handoffs"]) == 1
    assert not result["independent_operator_verified"] and not result["runtime_verified"]
    with pytest.raises(ValueError, match="Unbound"):
        execution_observations([report], "b"*40)
    with pytest.raises(ValueError, match="duplicate"):
        execution_observations([report, report], sha)
    prop.set("value", json.dumps({**trace, "trace_sha256": "c"*64}))
    ET.ElementTree(suite).write(report)
    with pytest.raises(ValueError, match="invalid execution trace"):
        execution_observations([report], sha)
    ET.SubElement(case, "failure")
    ET.ElementTree(suite).write(report)
    assert execution_observations([report], sha)["traces"] == []


def test_stopped_selection_holds_only_the_exact_live_reader(monkeypatch, capsys):
    from qa.phase1_regression import LIVE_READER_CASE, stopped_cases
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    other = "tests/other.py::" + LIVE_READER_CASE.split("::")[1]
    similar = LIVE_READER_CASE + "_stopped"
    nodes = [other, LIVE_READER_CASE, similar]
    assert stopped_cases(nodes) == [other, similar]
    assert LIVE_READER_CASE in capsys.readouterr().out
    assert len(nodes) == 3
    for invalid in ([other], [LIVE_READER_CASE], nodes + [LIVE_READER_CASE], nodes + [other]):
        with pytest.raises(ValueError):
            stopped_cases(invalid)
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "1")
    with pytest.raises(ValueError, match="production"):
        stopped_cases(nodes)


def test_partial_offline_regression_never_grants_full_acceptance():
    from qa.phase1_regression import LIVE_READER_CASE, regression_outcome
    assert regression_outcome(False, [LIVE_READER_CASE]) == ("FAIL", False)
    assert regression_outcome(True, [LIVE_READER_CASE]) == ("HOLD", False)
    assert regression_outcome(True, []) == ("PASS", True)


def test_public_ci_runs_the_independent_selfqa_on_the_head_and_declares_the_hold():
    flow = (ROOT / ".github/workflows/hdvia-performance-baseline.yml").read_text()
    selection = next(line for line in flow.splitlines() if "knowledge-boundaries.xml" in line)
    assert "--hold-live-reader" in selection and "tests/test_issue59_release_gates.py" in selection
    assert flow.count("--hold-live-reader") == 1
    job = flow.split("\n  selfqa-pr-head:\n", 1)[1].split("\n  performance:\n")[0]
    assert "ref: ${{ github.event.pull_request.head.sha }}" in job
    assert "persist-credentials: false" in job and "--mode pr-head" in job
    assert "ci_fixture_replay tests --offline" in job
    assert "continue-on-error" not in job and "secrets." not in job
    for suite in ("temporal_reasoning", "detail_inference", "review_reasoning", "phase1_regression"):
        assert f"tests/test_{suite}.py" in job
