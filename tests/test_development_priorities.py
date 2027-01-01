"""Approved development cases only, no network or writeable production state."""
from copy import deepcopy
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from campaign_rollover import plan, step
from campaign_rollover_worker import empty_state, record, validate_state
from development_priorities import prioritize_claims, valid_targets
from development_review_queue import development_targets, prepare_review
from learning_recheck import reviewed_answer
from test_adaptive_training_engine import claim


SHA = "a" * 40
RUN = 1000


def sample():
    rows = [claim(i, "entity:" + str(i)) for i in range(20)]
    base = dict(sha=SHA, expected_sha=SHA, approved_rows=rows, enabled=lambda: True)
    p = plan(**base, cursor=0)
    s = dict(empty_state(), scope_sha=SHA, snapshot=p["snapshot_sha256"], last_run=RUN,
             status="HOLD_QUALITY_GATE_OR_NEW_EVIDENCE")
    cases = [c for c in p["cases"] if c["level"] <= 2]
    for i in range(0, len(cases), 10):
        batch = cases[i:i+10]
        receipt = step(**base, snapshot=s["snapshot"], case_ids=[c["case_id"] for c in batch],
                       answer=lambda _: {"ok": True, "data_status": "UNKNOWN"})
        s["development_review"] = prepare_review(s, batch, receipt)
        for item in batch:
            record(s, item)
    return rows, cases, validate_state(s)


def test_rotation_no_accepted_cases_no_double_vote():
    rows, cases, s = sample()
    prior = deepcopy(s)
    eligible = {c["family"] for c in cases if c["split"] == "development"}
    visited = set()
    for hour in range(len(eligible)):
        targets = development_targets(s, SHA, RUN, hour)
        assert valid_targets(targets, SHA)
        assert len(targets["items"]) == 3
        visited.update(c["family"] for c in targets["items"])
        selected, report = prioritize_claims(rows, rows[:10], targets, SHA)
        assert report["training_credit"] is False
        assert len(selected) == len({x["knowledge_id"] for x in selected}) == 10
        remaining = 10 - report["inserted"]
        assert remaining > 0 and selected[:remaining] == rows[:remaining]
    assert visited == eligible and prior == s
    assert development_targets(s, "c"*40, RUN, 1) is None
    with pytest.raises(ValueError):
        development_targets(s, SHA, 12, 1)
    assert development_targets({**s, "status": "HOLD_BACKPRESSURE"}, SHA, RUN, 1) is None


def test_replay_uses_exact_approved_prompt_and_never_credits_or_exposes_text():
    rows, cases, s = sample()
    targets = development_targets(s, SHA, RUN, 1)
    called = []
    def answer(prompt):
        from provider_budget import bounded_timeout
        with pytest.raises(TimeoutError):
            bounded_timeout(3)
        called.append(prompt)
        row = next(row for row in rows if row["question"] == prompt)
        return {"ok": True, **reviewed_answer(row)}
    selected, report = prioritize_claims(rows, rows, targets, SHA, answer=answer, enabled=lambda: True)
    assert selected == rows
    assert len(called) == report["replayed"] == report["recovered"] == report["checked"] == 3
    assert all(task["route"] == "RESOLVED_ON_RECHECK" for task in report["tasks"])
    assert report["training_credit"] is False
    assert not any(k in json.dumps(report) for k in ["fixture:", "entity:", "https:", "prompt"])
    with pytest.raises(ValueError):
        prioritize_claims(rows, rows, targets, SHA, answer=answer, enabled=lambda: False)
    assert len(called) == 3


def test_reject_wrong_scope_ambiguous_input_forgery_and_acceptance():
    rows, cases, s = sample()
    targets = development_targets(s, SHA, RUN, 1)
    acc = next(c for c in cases if c["split"] == "acceptance")
    for extra in ({"bit": 1}, {"case_id": "0"*64}, {"family": "0"*64},
                  {k: acc[k] for k in ("case_id", "family", "bit")}):
        changed = deepcopy(targets)
        changed["items"][0].update(extra)
        with pytest.raises(ValueError):
            prioritize_claims(rows, rows, changed, SHA)
    assert not valid_targets(targets, "f"*40)
    for extra in ({"result": "PASS"}, {"bit": False}, {"question": "not accepted"}):
        changed = deepcopy(targets)
        changed["items"][0].update(extra)
        assert not valid_targets(changed, SHA)
    assert not valid_targets({**targets, "items": targets["items"][:1] * 2}, SHA)
    changed = deepcopy(rows)
    changed[0]["question"] += " changed"
    selected, report = prioritize_claims(changed, changed[:4], targets, SHA)
    assert selected == changed[:4] and report["checked"] == 0 and report["status"] == "STALE_SNAPSHOT"


def test_workflow_wires_only_this_run_green_checkpoint(tmp_path, monkeypatch):
    import campaign_rollover_worker as worker
    import qa.shared_review_worker as runner
    from capacity_control import CONTRACT, KEYS, make_plan
    _, _, s = sample()
    monkeypatch.chdir(tmp_path)
    for name, value in {"GITHUB_SHA": SHA, "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ID": str(RUN),
                        "GITHUB_RUN_ATTEMPT": "1", "GITHUB_REPOSITORY": worker.REPO,
                        "GITHUB_OUTPUT": str(tmp_path / "output"), "HDVIA_AUTOMATION_STOP": "0",
                        "FROM_CAMPAIGN": "true"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(runner.subprocess, "check_output", lambda *a, **kw: SHA)
    checkpoint = tmp_path / "state.gz"
    checkpoint.write_bytes(gzip.compress(json.dumps(s).encode()))
    monkeypatch.setattr(worker, "STATE_PATH", checkpoint)
    budget = tmp_path / "budget.json"
    monkeypatch.setattr(runner, "CAPACITY_PATH", budget)
    bodies = []
    def invoke(sha, body, validator):
        bodies.append(body)
        return {"ok": True}
    monkeypatch.setattr(runner, "request", invoke)
    sample_data = {"ok": True, "contract": CONTRACT, "sha": SHA,
                   "snapshot": {**dict.fromkeys(KEYS, 0), "db_ms": 20, "sample_limit": 128}}
    for elapsed in (0.3, 7):
        budget.write_text(json.dumps(make_plan(sample_data, SHA, RUN, elapsed=elapsed)))
        runner.main()
    assert valid_targets(bodies[0]["development_targets"], SHA)
    assert "development_targets" not in bodies[1]


def test_operational_probe_under_workflow_python_without_optional_packages(tmp_path):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-S", "-m", "qa.tour_operations_check"],
                            cwd=tmp_path, env={"PYTHONPATH": str(root), "GITHUB_SHA": SHA},
                            capture_output=True, text=True, check=True, timeout=12)
    report = json.loads((tmp_path / "qa-results/tour-operations.json").read_text())
    assert result.stdout.startswith("HDVIA_TOUR_OPERATIONS ") and report["sha"] == SHA
    assert report["checks"] == report["passed"] == 15 and report["failed"] == []
    assert report["external_calls"] == 0 and not report["training_credit"]
    assert not report["release_authorized"]


def test_signed_development_targets_resolve_on_server_and_replay_only_once(tmp_path, monkeypatch):
    import app
    import sqlite3
    from test_release_review_integration import post
    from test_shared_evidence_worker import setup

    rows, _, s = sample()
    targets = development_targets(s, SHA, RUN, 5)
    db = setup(tmp_path)
    for key, value in {"VERCEL_ENV":"production","HDVIA_PRODUCTION_LEDGER_READ":"1",
                       "VERCEL_GIT_COMMIT_SHA":SHA, "HDVIA_PUBLISHED_COGNITION":"1",
                       "HDVIA_AI_AUTO_ENRICH":"0", "HDVIA_AUTOMATION_STOP":"0",
                       "HDVIA_SELF_UPDATE_CRON_TOKEN":"", "HDVIA_AUTO_KNOWLEDGE_ENRICH":"1"}.items():
        monkeypatch.setenv(key,value)
    monkeypatch.setattr(app,"db",db)
    monkeypatch.setattr(app,"verify_self_update_oidc",lambda *a, **kw: True)
    monkeypatch.setattr("production_knowledge_reader.production_snapshot",lambda:tuple(json.dumps(r) for r in rows))
    called = []
    def answer(prompt, *, allow_inline_research):
        assert not allow_inline_research
        called.append(prompt)
        row = next(r for r in rows if r["question"] == prompt)
        return {"ok": True, **reviewed_answer(row)}
    monkeypatch.setattr(app.conversation_engine, "answer", answer)
    assert post(development_targets={**targets, "question":"raw"}).status_code == 400
    rec = post(development_targets=targets).get_json()
    assert rec["ok"] and rec["development_checked"] > 0, rec
    assert post(development_targets=targets).get_json()["development_checked"] == 0
    with sqlite3.connect(tmp_path / "shared.db") as conn:
        row, = conn.execute("SELECT detail FROM audit_logs").fetchall()
    summary = json.loads(row[0])["review"]["development"]
    assert len(called) == summary["recovered"] == rec["development_checked"]
    assert not summary["training_credit"] and "fixture:" not in row[0]
