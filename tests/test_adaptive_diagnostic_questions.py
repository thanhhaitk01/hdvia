import copy
import pytest
from adaptive_research_engine import AdaptiveResearchEngine

@pytest.mark.parametrize('grade', tuple(AdaptiveResearchEngine.DIAGNOSTIC_QUESTIONS))
def test_diagnostic_is_prioritized(grade):
    engine = AdaptiveResearchEngine()
    task = {'entity': 'Huế', 'domain': 'HISTORY', 'question': 'Câu hỏi gốc'}
    evidence = {'status': 'CANDIDATE', 'evidence_grade': grade}
    originals = copy.deepcopy((task, evidence))
    rows = engine.followups(task, evidence, max_questions=1)
    assert rows[0]['question'] == engine.DIAGNOSTIC_QUESTIONS[grade]
    assert rows[0]['adaptive_generation'] == 1
    assert (task, evidence) == originals


def test_conflict_overrides_grade():
    engine = AdaptiveResearchEngine()
    assert engine.next_questions({}, {'status': 'CONFLICT', 'evidence_grade': 'SINGLE_FAMILY'})[0] == engine.DIAGNOSTIC_QUESTIONS['CONFLICTING']


def test_fallback_and_catalog_compatibility():
    engine = AdaptiveResearchEngine()
    expected = engine.DOMAIN_QUESTIONS['HISTORY']
    assert engine.next_questions({'domain':'HISTORY'}, {'evidence_grade':'FUTURE_GRADE'}) == expected
    assert engine.next_questions({'domain':'HISTORY','catalog_reference_review':True}, {'evidence_grade':'NONE'}) == expected


def test_no_immediate_repeat_and_budget():
    engine = AdaptiveResearchEngine()
    question = engine.DIAGNOSTIC_QUESTIONS['NONE']
    task = {'question': question.upper(), 'domain':'HISTORY'}
    evidence = {'status':'UNVERIFIED', 'evidence_grade':'NONE'}
    rows = engine.followups(task, evidence, max_questions=2)
    assert len(rows) == 2
    assert all(row['question'].casefold() != question.casefold() for row in rows)
    assert engine.followups({**task,'adaptive_generation':2}, evidence) == []
    assert engine.followups(task, evidence, max_questions=0) == []
    assert engine.followups(task, {'status':'VERIFIED','evidence_grade':'NONE'}) == []
    assert engine.followups(task, {'status':'CANDIDATE_REVIEW','evidence_grade':'NONE'}) == []


def test_national_hold_preserved():
    engine = AdaptiveResearchEngine()
    task = {'task_id':'r:parent','question_id':'national:example','entity_id':'dst:hue','domain':'HISTORY',
            'execution_authorized':False,'source_read_authorized':False,'review_only':True}
    row, = engine.followups(task, {'status':'CANDIDATE','evidence_grade':'NONE'}, max_questions=1)
    assert row['parent_task_id'] == 'r:parent'
    assert row['national_scope_id'] == 'national:example'
    assert row['review_only'] is True
    assert row['execution_authorized'] is False
    assert row['source_read_authorized'] is False
    assert row['publication_policy'] == 'REVIEW_REQUIRED'
    assert row['curator_approved_for_publication'] is False
