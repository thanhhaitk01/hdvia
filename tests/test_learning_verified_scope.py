"""Scoped tasks may only be suppressed by a matching current verified claim."""
import pytest
import continuous_learning_worker as worker

BASE = {"entity_id":"poi:1", "entity":"A", "domain":"HISTORY", "question":"Q?"}
VERIFIED = {**BASE, "status":"VERIFIED"}

def check(monkeypatch, tmp_path, task, record):
    monkeypatch.setattr(worker, "load_current_ledger", lambda path: [record])
    return worker._verified_current_for_task(task, tmp_path)

@pytest.mark.parametrize("field", ["topic_id", "related_entity_id", "question_id", "parent_task_id"])
def test_conflicting_scope(monkeypatch, tmp_path, field):
    assert not check(monkeypatch, tmp_path, dict(BASE, **{field:"one"}), dict(VERIFIED, **{field:"two"}))

@pytest.mark.parametrize("field", ["topic_id", "related_entity_id", "question_id", "parent_task_id"])
def test_missing_scope(monkeypatch, tmp_path, field):
    assert not check(monkeypatch, tmp_path, dict(BASE, **{field:"one"}), VERIFIED)

def test_matching_scope(monkeypatch, tmp_path):
    scope = {"topic_id":"topic:09", "related_entity_id":"poi:2", "question_id":"q:1", "parent_task_id":"r:1"}
    assert check(monkeypatch, tmp_path, dict(BASE, **scope), dict(VERIFIED, **scope))

def test_legacy_unscoped(monkeypatch, tmp_path):
    assert check(monkeypatch, tmp_path, BASE, VERIFIED)

def test_revoked_claim(monkeypatch, tmp_path):
    assert not check(monkeypatch, tmp_path, BASE, dict(VERIFIED, status="REVOKED"))

def test_expired_claim(monkeypatch, tmp_path):
    assert not check(monkeypatch, tmp_path, BASE, dict(VERIFIED, valid_to="2025-01-01"))

def test_refreshable_not_suppressed(monkeypatch, tmp_path):
    assert not check(monkeypatch, tmp_path, dict(BASE, stale=True), VERIFIED)
