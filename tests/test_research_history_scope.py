"""Offline regressions against the actual completion and memory ledger modules."""
import hashlib
import json
import pytest
from research_completion_ledger import ResearchCompletionLedger
from autonomous_learning_memory import AutonomousLearningMemory

BASE = {"entity_id": "poi:1", "entity": "A", "domain": "HISTORY", "question": "Q?"}
DONE = {"decision": "DONE"}
EVIDENCE = {"status": "VERIFIED", "independent_sources": 2}

@pytest.mark.parametrize('field', ['topic_id', 'related_entity_id', 'question_id', 'parent_task_id'])
def test_completion_scope(tmp_path, field):
    a, b = [dict(BASE, **{field: v}) for v in ('one', 'two')]
    ledger = ResearchCompletionLedger(tmp_path)
    ledger.mark(a, DONE, EVIDENCE)
    assert not ledger.is_completed(b)
    ledger.mark(b, DONE, EVIDENCE)
    reloaded = ResearchCompletionLedger(tmp_path)
    assert reloaded.is_completed(a) and reloaded.is_completed(b)
    assert reloaded.get(a)['completion_id'] != reloaded.get(b)['completion_id']
    assert reloaded.get(a)[field] == 'one'

@pytest.mark.parametrize('field', ['topic_id', 'related_entity_id', 'question_id', 'parent_task_id'])
def test_memory_scope(tmp_path, field):
    a, b = [dict(BASE, **{field: v}) for v in ('one', 'two')]
    memory = AutonomousLearningMemory(tmp_path)
    first = memory.remember(a, DONE, EVIDENCE)
    second = memory.remember(b, DONE, EVIDENCE)
    assert first['memory_id'] != second['memory_id']
    assert second[field] == 'two'
    assert AutonomousLearningMemory(tmp_path).remember(a, DONE, EVIDENCE)['idempotent']
    assert len(memory.path.read_text().splitlines()) == 2


def test_legacy_keys_unchanged(tmp_path):
    completion = ResearchCompletionLedger(tmp_path)
    memory = AutonomousLearningMemory(tmp_path)
    assert completion._completion_id(BASE) == 'rc:' + hashlib.sha256(b'poi:1|Q?|HISTORY|||False').hexdigest()[:24]
    assert memory._memory_id(BASE, DONE) == 'rm:' + hashlib.sha256(b'poi:1|Q?|HISTORY|DONE|||False').hexdigest()[:24]


def test_legacy_completion_cannot_close_scoped_task(tmp_path):
    ledger = ResearchCompletionLedger(tmp_path)
    ledger.mark(BASE, DONE, EVIDENCE)
    assert not ledger.is_completed(dict(BASE, topic_id='topic:12'))
    assert ledger.is_completed(BASE)


def test_same_scope_completion_state_transitions(tmp_path):
    task = dict(BASE, topic_id='topic:12', question_id='q:1')
    ledger = ResearchCompletionLedger(tmp_path)
    first = ledger.mark(task, DONE, EVIDENCE)
    assert ledger.mark(task, DONE, EVIDENCE)['idempotent']
    ledger.mark(task, {'decision':'RESEARCH_AGAIN'}, {'status':'CONFLICT'})
    assert not ledger.is_completed(task)
    second = ledger.mark(task, DONE, EVIDENCE)
    assert first['record_id'] != second['record_id']
    assert ResearchCompletionLedger(tmp_path).is_completed(task)
    assert len(ledger.path.read_text().splitlines()) == 3


def test_memory_same_scope_is_idempotent(tmp_path):
    task = dict(BASE, topic_id='topic:12', question_id='q:1')
    memory = AutonomousLearningMemory(tmp_path)
    first = memory.remember(task, DONE, EVIDENCE)
    again = memory.remember(dict(task, score=0.9), DONE, EVIDENCE)
    assert again['idempotent'] and first['memory_id'] == again['memory_id']
    assert len(memory.path.read_text().splitlines()) == 1
