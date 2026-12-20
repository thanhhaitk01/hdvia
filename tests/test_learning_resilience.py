import pytest
from knowledge_gap_engine import KnowledgeGapEngine
from continuous_learning_worker import _bounded_score, _positive_hours

BASE = dict(question='Lịch sử Huế', answer='Nội dung đã được diễn giải đầy đủ.', sources=['Nguồn hồ sơ'], confidence=.9, data_status='VERIFIED')

def test_explicit_scope_gap():
    gaps = KnowledgeGapEngine().from_record(dict(BASE, scope_incomplete=True, entity='Huế'))
    assert 'MISSING_REQUESTED_SCOPE' in gaps[0]['reason']
    assert gaps[0]['place'] == 'Huế'

@pytest.mark.parametrize('sources', [0, 123, True, '   ', [], [None, ' ', 42], {'unexpected':'value'}])
def test_malformed_sources(sources):
    gaps = KnowledgeGapEngine().from_record(dict(BASE, sources=sources))
    assert 'NO_SOURCE' in gaps[0]['reason']

@pytest.mark.parametrize('sources', [['Nguồn hồ sơ'], 'Nguồn hồ sơ', [{'url':'https://example.org'}]])
def test_source_lead_not_lost(sources):
    assert KnowledgeGapEngine().from_record(dict(BASE, sources=sources)) == []

@pytest.mark.parametrize('record', [None, [], 42])
def test_malformed_record(record):
    assert KnowledgeGapEngine().from_record(record) == []

@pytest.mark.parametrize('value', [None, True, float('nan'), float('inf'), -1, 2, 'invalid', {}])
def test_invalid_priority(value):
    assert _bounded_score({'risk':value}, 'risk', .2) == .2

@pytest.mark.parametrize('value', [0, 1, '.75'])
def test_valid_priority(value):
    assert _bounded_score({'risk':value}, 'risk', .2) == float(value)

@pytest.mark.parametrize('value', [None, True, 0, -1, 'invalid', 'nan', 'inf'])
def test_bad_age(value):
    assert _positive_hours(value) == 168.0

def test_good_age():
    assert _positive_hours('12') == 12.0
