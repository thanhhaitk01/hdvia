"""Private input handling on synthetic, disconnected test data only."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from unittest.mock import patch

import pytest

import knowledge_layer
from qa import reviewed_qa_preflight as pre
from qa.reviewed_snapshot import baseline_digest, extend_snapshot, partition_candidates, read_inputs
from selfqa_catalog import fingerprint
from test_explicit_evidence_scope import isolated
from test_reviewed_answer_scopes import claim
from test_reviewed_inputs import WEATHER, MEDIA, SHA, WHEN, assert_closed, bundle
from test_reviewed_qa_preflight import probe
from test_selfqa_quality_gate import report, verify

TREE = "c" * 40


def sample():
    return dict(claim("demo:1", "dst:hue", "Huế", "topic:27", "ARCHITECTURE",
                      "Ví dụ giả lập về kiến trúc ở Huế."), question="Ví dụ về kiến trúc tại Huế?")


def envelope(rows, base=()):
    return dict(schema="hdvia-approved-snapshot-v1", target_sha=SHA, target_tree=TREE,
                baseline_sha256=baseline_digest(base), purpose="INTERNAL_QA_ONLY",
                publication_authorized=False, execution_authorized=False, claims=rows)


def pin(data):
    raw = data if type(data) is bytes else json.dumps(data).encode()
    return raw, sha256(raw).hexdigest()


def run(data, base=(), **kwargs):
    return extend_snapshot(tuple(map(json.dumps, base)), pin(data), target_sha=SHA, target_tree=TREE, **kwargs)


def test_partition_before_answer_rejects_all_competing_topics(isolated):
    existing = dict(sample(), status="REVOKED")
    other = dict(existing, knowledge_id="demo:2", topic_id="topic:18")
    repeated = dict(other, knowledge_id="demo:3", question="Khác tên")
    fresh = dict(sample(), knowledge_id="demo:4", topic_id="topic:26")
    collision = dict(sample(), knowledge_id="demo:5")
    base = [existing]
    groups = partition_candidates(base, [collision, other, fresh, repeated])
    assert groups == {"separate": [fresh], "existing": [collision], "ambiguous": [other, repeated]}
    for rejected in [[collision], [other, repeated], [dict(fresh, knowledge_id=existing["knowledge_id"])]]:
        with pytest.raises(ValueError):
            run(envelope(rejected, base), base)
    rows, summary = run(envelope([fresh], base), base)
    assert list(map(json.loads, rows)) == base + [fresh] and existing["status"] == "REVOKED"
    assert summary["additional_count"] == 1 and summary["execution_authorized"] is False


@pytest.mark.parametrize("change", [
    {"publication_authorized": 1}, {"publication_status": None}, {"review_only": True},
    {"status": "REVOKED"}, {"question": ""}, {"value": " "}, {"provenance": []},
    {"sources": []}, {"record_id": "old"}, {"valid_to": "2020-12-12"},
])
def test_supplement_requires_existing_approval_and_content(isolated, change):
    with pytest.raises(ValueError):
        run(envelope([dict(sample(), **change)]))


@pytest.mark.parametrize("change", [
    {"publication_authorized": 0}, {"execution_authorized": True}, {"purpose": "SERVE"},
    {"claims": []}, {"baseline_sha256": "0"*64}, {"target_sha": TREE}, {"target_tree": SHA},
    {"extra": None},
])
def test_wrong_review_scope(isolated, change):
    with pytest.raises(ValueError):
        run({**envelope([sample()]), **change})


def test_replay_rejects_duplicate_keys_changed_pin_and_future_effective_date(isolated):
    raw, _ = pin(envelope([sample()]))
    with pytest.raises(ValueError):
        run(b'{"execution_authorized":false,' + raw[1:])
    with pytest.raises(ValueError):
        extend_snapshot((), (raw, "0"*64), target_sha=SHA, target_tree=TREE)
    with pytest.raises(ValueError):
        run(envelope([dict(sample(), valid_from="2022-01-01")]), instant=datetime(2020, 1, 1, tzinfo=timezone.utc))


def install(monkeypatch, tmp_path, prefix, payload):
    file = tmp_path / (prefix + ".json")
    raw, pin_value = pin(payload)
    file.write_bytes(raw)
    monkeypatch.setenv(prefix + "_PATH", str(file))
    monkeypatch.setenv(prefix + "_SHA256", pin_value)
    return file


def test_wrong_pin_or_ci_holds_before_connect(probe, monkeypatch, tmp_path):
    path = install(monkeypatch, tmp_path, "HDVIA_QA_SUPPLEMENT", envelope([sample()]))
    monkeypatch.setenv("CI", "true")
    assert pre.inspect_stopped(".", selfqa=True)["state"] == "HOLD"
    monkeypatch.delenv("CI")
    assert pre.inspect_stopped(".")["state"] == "HOLD"
    path.write_bytes(b"{}")
    assert pre.inspect_stopped(".", selfqa=True)["state"] == "HOLD"
    monkeypatch.delenv("HDVIA_QA_SUPPLEMENT_SHA256")
    with pytest.raises(ValueError):
        read_inputs(os.environ)
    probe[1].assert_not_called()


def test_edited_file_discards_whole_result(probe, monkeypatch, tmp_path):
    path = install(monkeypatch, tmp_path, "HDVIA_QA_SUPPLEMENT", envelope([sample()]))

    def replace(*args, **kwargs):
        path.write_bytes(b"{}")
        return {"content": {"passed": 300}}

    with patch.object(pre, "score_stopped_qa", side_effect=replace):
        result = pre.inspect_stopped(".", selfqa=True)
    assert result["state"] == "HOLD" and "selfqa" not in result and str(path) not in str(result)


def test_replay_is_never_a_signed_gate_input_even_if_relabeled(report):
    report["selfqa"]["detached_inputs"] = {"supplement": {}}
    with pytest.raises(ValueError):
        verify(report)


def test_both_kinds_reach_engine_and_same_evaluator_without_changing_base(probe, monkeypatch, tmp_path):
    ledger = probe[1].return_value
    ledger.snapshot.return_value = ()
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    install(monkeypatch, tmp_path, "HDVIA_QA_SUPPLEMENT", envelope([sample()]))
    install(monkeypatch, tmp_path, "HDVIA_QA_RECEIPTS", dict(bundle(), target_tree=TREE))
    with patch.object(pre.PostgresTaskCheckpoints, "current_many", return_value={}), \
            patch.object(pre.PostgresTaskCheckpoints, "append", side_effect=AssertionError), \
            patch.object(pre, "datetime", wraps=datetime) as clock:
        clock.now.return_value = WHEN
        result = pre.inspect_stopped(".", selfqa=True)
    assert result["state"] == "QA_REPLAY_ONLY", (result["stage"], result.get("selfqa", {}).get("execution"))
    assert result["web_acceptance"] == "PENDING" and not result["publication_authorized"]
    score = result["selfqa"]
    assert score["execution"]["executed"] == 300 and len(score["references"]) == 15
    assert score["detached_inputs"]["receipts"]["provider_receipts"] == 1
    assert score["detached_inputs"]["supplement"]["additional_count"] == 1
    by_question = {row["question_sha256"]: row["diagnostic"] for row in score["cases"]}
    assert all(by_question[fingerprint(q)] is None for q in (WEATHER, MEDIA))
    assert str(tmp_path) not in str(result) and sample()["value"] not in str(result)
    assert ledger.snapshot.return_value == () and knowledge_layer._stopped_qa_snapshot.get() is None
    assert_closed()
