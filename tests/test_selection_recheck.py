"""Recheck a synthetic QA-only selection against the current read-only checkpoint."""
import json
import os
from unittest.mock import patch

import pytest
from qa import reviewed_qa_preflight as preflight, selfqa_quality_gate as gate
from test_ledger_evidence import sample, TREE
from test_reviewed_qa_preflight import EPOCH, probe
from test_selfqa_quality_gate import selected_files, report, observation_digest


@pytest.fixture
def selected(tmp_path, sample, report):
    prepare, at, _ = sample
    row = prepare()
    target = preflight.target_fingerprint(os.environ, (EPOCH, 42))
    report.update(generation=42, target_sha256=target)
    score = report["selfqa"]
    score["ledger_evidence"] = {k: row["payload"][k] for k in ("statement", "signature")}
    receipt = score["content_receipt"]
    receipt.pop("content_sha256")
    receipt.update(target_tree=TREE, assessed_at=at.isoformat())
    receipt["content_sha256"] = observation_digest(receipt)
    paths, approved, _ = selected_files(tmp_path, report)
    pin = json.loads(approved.read_text())
    pin.update(candidate_tree=TREE, generation=42, target_sha256=target)
    approved.write_text(json.dumps(pin))
    os.environ.update(paths)
    return row


def test_current_record_is_required_after_measurement(selected):
    with patch.object(preflight, "_evaluate", side_effect=AssertionError), \
            patch.object(preflight.PostgresTaskCheckpoints, "current", return_value=selected) as current, \
            patch.object(preflight.PostgresTaskCheckpoints, "append", side_effect=AssertionError) as write:
        result = gate.selected_result(os.environ)
        assert result["state"] == "QUALITY_PASS", result
        assert result["release_authorized"] is result["deployment_authorized"] is False
        assert not write.called
        current.return_value = None
        assert gate.selected_result(os.environ)["state"] == "HOLD"


@pytest.mark.parametrize("fault", ["superseded", "mid_read", "missing", "disconnected", "stale", "changed_tree"])
def test_cannot_display_superseded_selection(selected, probe, fault):
    with patch.object(preflight.PostgresTaskCheckpoints, "current", return_value=selected) as current:
        if fault == "superseded":
            current.return_value = dict(selected, revision=2)
        if fault == "mid_read":
            current.side_effect = [selected, None]
        if fault == "missing":
            current.return_value = None
        if fault == "disconnected":
            current.side_effect = RuntimeError("reader unavailable")
        if fault == "stale":
            probe[1].return_value.scoped_version.return_value = (EPOCH, 43)
        if fault == "changed_tree":
            preflight.checkout_tree.return_value = "e" * 40
        result = gate.selected_result(os.environ)
        assert result["state"] == "HOLD" and result["scorecard"] is None
        assert result["release_authorized"] is False


@pytest.mark.parametrize("override", [
    {"VERCEL_ENV":"production"}, {"HDVIA_AUTOMATION_STOP":"0"},
    {"HDVIA_PRODUCTION_LEDGER_READ":"1"}, {"HDVIA_QA_EVIDENCE_STATEMENT_SHA256": "0"*64},
])
def test_no_connection_outside_stopped_selection(selected, probe, override):
    os.environ.update(override)
    assert gate.selected_result(os.environ)["state"] == "HOLD"
    probe[1].assert_not_called()
