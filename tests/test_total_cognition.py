import pytest
from reasoning_engine import ReasoningEngine, has_temporal_signal
from knowledge_gap_engine import KnowledgeGapEngine

@pytest.mark.parametrize('query', ['Lịch sử Mai Châu', 'Mai Hắc Đế là ai?', 'Hoa mai vàng', 'Thương mại địa phương'])
def test_name_not_a_temporal_signal(query):
    assert not has_temporal_signal(query)

@pytest.mark.parametrize('query', ['Mai đi Huế', 'Ngày mai đến Huế', 'Sáng mai ở Huế', 'Huế có mưa không?', 'Giờ mở cửa'])
def test_real_temporal_signal(query):
    assert has_temporal_signal(query)

def test_compound_reasoning_preserves_requirements():
    result = ReasoningEngine().analyze('Gợi ý tuyến tham quan nếu ngày mai mưa lớn và cần an toàn')
    assert {'TEMPORAL', 'ROUTE', 'SAFETY', 'RECOMMENDATION'}.issubset(result['intents'])
    assert {'freshness','route_time','official_alerts','alternatives','tradeoffs'}.issubset(result['requirements'])

def test_stable_record_not_queued_for_name_only():
    assert KnowledgeGapEngine().detect('Lịch sử Mai Châu', answer='Nội dung đã có nguồn đối chiếu.', sources=['fixture'])['gaps'] == []

def test_operational_gap_recomputed_not_trusted_from_audit():
    record = {'query':'Khoảng cách ngày 2', 'intent':'ROUTE', 'domain':'ROUTE', 'answer':'Nội dung đã có nguồn đối chiếu.', 'sources':['fixture'], 'confidence':'HIGH', 'data_status':'VERIFIED', 'places':[{'name':'Huế'}], 'days':[{'day':1, 'places':['Huế'], 'distance_km':10, 'routing_confidence':'LIVE'}], 'central_nervous_system':{'cognitive_control':{'status':'COVERAGE_PRESENT'}}}
    gap, = KnowledgeGapEngine().from_record(record)
    assert 'MISSING_REQUESTED_SCOPE' in gap['reason']
    record['days'][0]['day'] = 2
    record['central_nervous_system']['cognitive_control']['status'] = 'NEEDS_REVIEW'
    assert KnowledgeGapEngine().from_record(record) == []
