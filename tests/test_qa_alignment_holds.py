"""No application or external services needed to diagnose pre-release holds."""
import json
from unittest.mock import Mock

import pytest

from qa import preview_unified_preflight as pre
from qa import reviewed_qa_preflight as checks
from qa import acceptance_board as board
from qa.selfqa_quality_gate import evaluation_identity


def test_unmigrated_ledger_reports_input_without_opening_historical_seed(tmp_path, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "qa")
    wh = tmp_path / "data" / "warehouse"
    wh.mkdir(parents=True)
    (wh / "typed_knowledge_seed_v3.json").write_text('{"records":[]}')
    store, ledger = Mock(), Mock()
    store.current.return_value = {"revision": 1, "payload": {"target_sha": "a"*40}}
    with pytest.raises(pre.CarryoverRequired):
        pre.inspect_worker(tmp_path, ledger, store, "b"*40)
    ledger.snapshot.assert_not_called()
    store.append.assert_not_called()


def test_reason_does_not_include_raw_exceptions():
    report = {"state": "HOLD", "stage": "checkpoint_and_reviewed_inventory"}
    result = checks.inventory_failure(report, pre.CarryoverRequired("secret"))
    assert result["reason"] == "CHECKPOINT_64_REQUIRED"
    assert result["state"] == "HOLD" and "secret" not in str(result)
    assert "reason" not in checks.inventory_failure(report, RuntimeError("secret"))


def test_inventory_extra_public_row_is_not_reviewed():
    a = dict(expected_records=142, current_records=143, exact_expected=142,
             expected_public_records=132, current_public_records=133)
    assert checks.inventory_counts_match(a) is False
    assert checks.inventory_counts_match(dict(a,current_public_records=132)) is True


@pytest.mark.parametrize("candidate,web,expected", [
    ("a"*40, "a"*40, "MATCH"), ("a"*40, "b"*40, "DIFFERENT"),
    ("a"*40, None, "UNKNOWN"), (None, "a"*40, "UNKNOWN")])
def test_version_scope_keeps_technical_results_separate(candidate, web, expected, monkeypatch):
    env={}
    if candidate:
        env={"HDVIA_QA_BOARD_DIRECTORY":"unused","HDVIA_QA_BOARD_PUBLIC_KEY_FILE":"unused"}
        monkeypatch.setattr(board, "_trusted_key", lambda _: object())
        monkeypatch.setattr(board, "_candidate_summary", lambda *_: dict(
            candidate_sha=candidate,candidate_tree="b"*40,content_sha256="d"*64,
            evaluation=evaluation_identity(),technical=300,content=92,references=8,
            items={"10":"TECHNICAL_PASS"}))
    result = board.readiness(env,web,phase="2")
    assert result["version_alignment"] == expected
    assert result["formal_acceptance"]=="LOCKED" and result["release_authorized"] is False
    assert result["web_acceptance"] == "PENDING"
    if candidate:
        assert result["gaps"] == dict(technical=0,content=118,references=7,unassessed=35)


def test_signed_metadata_rejects_duplicate_keys():
    with pytest.raises(ValueError):
        board._read_json(b'{"items":{"01":"FAILED","01":"TECHNICAL_PASS"}}')
