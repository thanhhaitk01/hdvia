from adaptive_research_policy import source_families, order_sources, next_action
from adaptive_research_engine import AdaptiveResearchEngine


def test_order_prefers_independent_family_without_adding_sources():
    original = ['wiki', 'wikidata', 'unknown', 'official', 'museum']
    families = {'wiki':'wiki', 'wikidata':'wiki', 'unknown':'', 'official':'government', 'museum':'museum'}
    assert order_sources({'adaptive_seen_families':['wiki']}, original, families.get) == ['official','museum','wiki','wikidata','unknown']
    assert original == ['wiki','wikidata','unknown','official','museum']


def test_supervised_and_missing_strategy_preserve_order():
    for task in ({}, {'adaptive_seen_families':['wiki'],'review_lane':True}, {'adaptive_seen_families':['wiki'],'catalog_reference_review':True}):
        assert order_sources(task,['a','b'],lambda x: x) == ['a','b']


def test_bounded_family_list():
    assert source_families([' WIKI ', 'wiki', None], 'bad', ['official']) == ['wiki','official']
    assert len(source_families([str(i) for i in range(100)])) == 16


def test_child_carries_family_history_only_for_single_family():
    engine = AdaptiveResearchEngine()
    task = {'task_id':'r:root','entity':'Huế','domain':'HISTORY','adaptive_seen_families':['old']}
    result = engine.followups(task, {'status':'CANDIDATE','evidence_grade':'SINGLE_FAMILY','source_family_names':['wiki']},max_questions=1)
    assert result[0]['adaptive_seen_families'] == ['old','wiki']
    assert 'adaptive_seen_families' not in engine.followups(task, {'status':'CONFLICT','evidence_grade':'SINGLE_FAMILY','source_family_names':['wiki']},max_questions=1)[0]


def test_actions_distinguish_review_unavailability_and_retry():
    assert next_action('CONFLICT',[]) == 'ESCALATE_UNRESOLVED'
    assert next_action('CONFLICT',[{}]) == 'TRY_DIFFERENT_METHOD'
    assert next_action('LIVE_UNAVAILABLE',[]) == 'DEFER_SOURCE_UNAVAILABLE'
    assert next_action('VERIFIED',[]) == 'CHECK_PUBLICATION_AND_CONSUMPTION'
    assert next_action('CANDIDATE_REVIEW',[]) == 'CURATOR_REVIEW'


def test_evaluator_exhausted_conflict_remains_open_without_false_retry():
    from research_result_evaluator import ResearchResultEvaluator
    evaluator = ResearchResultEvaluator()
    result = evaluator.evaluate({}, {'status':'CONFLICT'}, [])
    assert result['decision'] == 'ESCALATE'
    assert result['adaptive_action'] == 'ESCALATE_UNRESOLVED'
    assert result['quality_gap_closed'] is False
    assert result['publication_authorized'] is False
    assert evaluator.evaluate({}, {'status':'CONFLICT'}, [{}])['decision'] == 'RESEARCH_AGAIN'


def test_evaluator_keeps_publication_and_review_separate():
    from research_result_evaluator import ResearchResultEvaluator
    evaluator = ResearchResultEvaluator()
    assert evaluator.evaluate({}, {'status':'VERIFIED'}, [])['quality_state'] == 'WAITING_PUBLICATION'
    result = evaluator.evaluate({}, {'status':'CANDIDATE_REVIEW'}, [])
    assert result['decision'] == 'DONE'
    assert result['quality_state'] == 'WAITING_CURATOR'
    assert result['publication_authorized'] is False
