"""Scoped tasks may only be suppressed by a matching current verified claim."""
import pytest
import continuous_learning_worker as worker

BASE = {"entity_id":"poi:1", "entity":"A", "domain":"HISTORY", "question":"Q?"}
URL = "https://example.invalid/fixture"
VERIFIED = {**BASE, "status":"VERIFIED", "knowledge_id":"k:fixture",
            "topic_id":"topic:09", "sources":[URL],
            "provenance":[{"url":URL,"source":"QA","locator":"p.1"}]}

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
    record = dict(VERIFIED, **scope)
    record["provenance"] = [{**VERIFIED["provenance"][0],
                             "related_entity_id":scope["related_entity_id"]}]
    assert check(monkeypatch, tmp_path, dict(BASE, **scope), record)

def test_legacy_unscoped(monkeypatch, tmp_path):
    assert check(monkeypatch, tmp_path, BASE, VERIFIED)

def test_revoked_claim(monkeypatch, tmp_path):
    assert not check(monkeypatch, tmp_path, BASE, dict(VERIFIED, status="REVOKED"))

def test_expired_claim(monkeypatch, tmp_path):
    assert not check(monkeypatch, tmp_path, BASE, dict(VERIFIED, valid_to="2025-01-01"))

def test_refreshable_not_suppressed(monkeypatch, tmp_path):
    assert not check(monkeypatch, tmp_path, dict(BASE, stale=True), VERIFIED)


@pytest.mark.parametrize("changes", [
    {"sources":[]}, {"provenance":[]}, {"knowledge_id":""},
    {"publication_status":"REVIEW_REQUIRED"}, {"domain":"CULTURE"},
    {"entity_id":"poi:other"},
])
def test_unusable_claim_does_not_close_gap(monkeypatch,tmp_path,changes):
    assert not check(monkeypatch,tmp_path,BASE,dict(VERIFIED,**changes))


def test_name_only_task_does_not_close_from_unbound_claim(monkeypatch,tmp_path):
    assert not check(monkeypatch,tmp_path,{**BASE,"entity_id":None},VERIFIED)


def test_unrequested_relation_cannot_close_general_question(monkeypatch,tmp_path):
    record = dict(VERIFIED, related_entity_id="poi:2",
                  provenance=[dict(VERIFIED["provenance"][0],related_entity_id="poi:2")])
    assert not check(monkeypatch,tmp_path,BASE,record)

@pytest.mark.parametrize("gap",[
    {"reason":"NO_SOURCE;MISSING_REQUESTED_SCOPE"},
    {"scope_incomplete":True},
    {"answer_scope_gaps":["thiếu mốc lịch sử"]},
    {"cognition":{"complete":False}},
])
def test_partial_scope_not_closed_by_single_matching_claim(monkeypatch,tmp_path,gap):
    assert not check(monkeypatch,tmp_path,dict(BASE,**gap),VERIFIED)
