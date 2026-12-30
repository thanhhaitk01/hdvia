"""Explicit gaps must not disappear behind a number or URL."""
import pytest
from self_qa_loop import evaluate_case

@pytest.mark.parametrize('suffix',['7 ngày','100 km','https://example.org','2026',''])
def test_numeric_or_url_does_not_cover_gap(suffix):
    row=evaluate_case('Thời tiết Huế hôm nay?', 'WEATHER',{
        'intent':'WEATHER','data_status':'REFERENCE',
        'answer':f'Huế có dự báo thời tiết nhưng chưa có đủ dữ liệu {suffix}.'})
    assert 'knowledge_gap_declared' in row['failures'] and not row['ok']

@pytest.mark.parametrize('update',[{'scope_incomplete':True},{'answer_scope_gaps':['history']},
    {'cognition':{'complete':False}}, {'data_status':'ERROR'}, {'data_status':'CONFLICT'},
    {'data_status':'UNVERIFIED'}, {'data_status':'UNAVAILABLE'}])
def test_explicit_incomplete_scope(update):
    row=evaluate_case('Huế ở đâu?', 'GEOGRAPHY',{'intent':'GEOGRAPHY',
        'answer':'Huế nằm ở miền Trung Việt Nam.', **update})
    assert not row['ok'] and 'knowledge_gap_declared' in row['failures']

def test_execution_error_is_not_answer_success():
    row=evaluate_case('Huế ở đâu?', 'GEOGRAPHY',{'ok':False,'intent':'GEOGRAPHY',
        'answer':'Huế nằm ở miền Trung Việt Nam.'})
    assert not row['ok'] and 'answer_execution_failed' in row['failures']

def test_clean_numeric_answer_still_passes(reviewed_answer):
    data = reviewed_answer("Huế", "topic:01", "GEOGRAPHY",
                           "Huế nằm ở miền Trung Việt Nam, có tọa độ khoảng 16 độ vĩ Bắc.")
    row = evaluate_case("Huế ở đâu?", "GEOGRAPHY", data)
    assert row['ok'], row
