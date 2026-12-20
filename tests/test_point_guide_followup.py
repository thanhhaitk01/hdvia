import pytest
from chat_context import operational_followup
from test_guide_followup import tour


def point_tour():
    j = tour([
        {'name':'Đại Nội', 'topics':[{'topic':'Lịch sử','text':'DAI_NOI_FACT'}]},
        {'name':'Chùa Thiên Mụ', 'topics':[{'topic':'Kiến trúc','text':'THIEN_MU_FACT'}]},
    ])
    j['operations']['days'][1]['places'] = ['Đại Nội','Chùa Thiên Mụ','Cầu Trường Tiền']
    return j

@pytest.mark.parametrize('query,include,exclude', [
    ('Ngày 2 thuyết minh về Đại Nội?', 'DAI_NOI_FACT', 'THIEN_MU_FACT'),
    ('Ngày 2 tư liệu thuyết minh tại Chùa Thiên Mụ?', 'THIEN_MU_FACT', 'DAI_NOI_FACT'),
    ('Ngày 2 cần chuẩn bị tư liệu về ĐẠI NỘI?', 'DAI_NOI_FACT', 'THIEN_MU_FACT'),
    ('Ngày 2 thuyết minh về Cầu Trường Tiền?', 'Cầu Trường Tiền: Chưa có tư liệu đúng điểm.', 'DAI_NOI_FACT'),
])
def test_exact_point(query, include, exclude):
    answer = operational_followup(query, point_tour())['answer']
    assert include in answer and exclude not in answer and 'OTHER_DAY' not in answer

@pytest.mark.parametrize('query', [
    'Ngày 2 thuyết minh gì?',
    'Ngày 2 thuyết minh về Đại Nội và Chùa Thiên Mụ?',
    'Ngày 2 thuyết minh và dịch vụ?',
])
def test_preserve_broad_or_multi_point(query):
    answer = operational_followup(query, point_tour())['answer']
    assert 'DAI_NOI_FACT' in answer and 'THIEN_MU_FACT' in answer


def test_exact_point_missing_no_other_site():
    answer = operational_followup('Ngày 2 tư liệu về Cầu Trường Tiền?', point_tour())['answer']
    assert 'THIEN_MU_FACT' not in answer and 'DAI_NOI_FACT' not in answer
    assert 'Chưa có tư liệu đúng điểm.' in answer
