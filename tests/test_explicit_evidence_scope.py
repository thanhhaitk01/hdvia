from copy import deepcopy
from datetime import datetime, timezone

import pytest

from answer_requirements import apply_detail_gaps, requested_details
from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import recognize
from qa.media_review_scope import _digest, media_review_scope
from qa.operational_evidence import _coordinates, provider_review_scope
from qa.selfqa_technical import observe_execution
from self_qa_loop import evaluate_case
from selfqa_catalog import fingerprint
from selfqa_feedback_loop import offline

WHEN = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
SOURCE = 'https://example.invalid/independent-reviewed-source'


@pytest.fixture
def isolated(monkeypatch):
    for name in ('VERCEL', 'DATABASE_URL', 'POSTGRES_URL', 'HDVIA_PRODUCTION_KNOWLEDGE_READ_URL'):
        monkeypatch.delenv(name, raising=False)
    for name, value in {'VERCEL_ENV':'qa', 'HDVIA_AUTOMATION_STOP':'1', 'HDVIA_PRODUCTION_LEDGER_READ':'0'}.items():
        monkeypatch.setenv(name, value)
    with offline():
        yield


@pytest.mark.parametrize('question', [
    'Cầu Minh Họa xây dựng và trùng tu năm nào?',
    'Cau Minh Hoa trung tu va xay dung nam nao?',
    'Cầu Minh Họa xây dựng năm nào? Trùng tu khi nào?',
])
def test_partial_date_requires_each_action(reviewed_answer, question):
    subject = 'Cầu Minh Họa'
    first = f'{subject} được xây dựng năm 1820.'
    second = f'{subject} được trùng tu năm 1952.'
    result = reviewed_answer(subject, 'topic:09', 'HISTORY', first)
    assert not evaluate_case(question, 'HISTORY', result)['ok']
    partial = apply_detail_gaps(result, requested_details(question))
    assert partial['data_status'] == 'PARTIAL'
    assert partial['knowledge_evidence'] == result['knowledge_evidence']
    assert partial['answer_scope_gaps'] == ['thời điểm trùng tu']
    complete = reviewed_answer(subject, 'topic:09', 'HISTORY', first + ' ' + second)
    assert evaluate_case(question, 'HISTORY', complete)['ok']
    altered = deepcopy(complete)
    altered['knowledge_evidence'][0]['claim_revisions'][0]['revision'] = 99
    assert not evaluate_case(question, 'HISTORY', altered)['ok']


def test_excluded_event_is_not_required(reviewed_answer):
    subject = 'Cầu Minh Họa'
    q = f'{subject} xây dựng năm nào, không cần biết trùng tu năm nào?'
    answer = reviewed_answer(subject, 'topic:09', 'HISTORY', f'{subject} được xây dựng năm 952.')
    assert evaluate_case(q, 'HISTORY', answer)['ok']


def provider_receipt(question, field, fact, **changes):
    entities = recognize(question)['entities']
    return {'receipt_id':field, 'domain':'WEATHER', 'field':field, 'provider_revision':'rev1',
            'fact':fact, 'subject_ids':[e['entity_id'] for e in entities], 'coordinates':_coordinates(entities),
            'source_url':SOURCE, 'request_sha256':fingerprint(question), 'status':'AUTHORIZED', 'transport_status':200,
            'observed_at':'2026-12-26T15:50:00+00:00', 'valid_from':'2026-12-26T15:30:00+00:00',
            'valid_to':'2026-12-26T16:45:00+00:00', **changes}


@pytest.mark.parametrize('mutation', [None, 'expired', '429', 'conflict', 'missing', 'coordinates', 'network', 'revoked'])
def test_operational_replay_through_real_engine(isolated, mutation):
    q = 'Ở Huế, nhiệt độ và độ ẩm hiện tại là bao nhiêu?'
    t = provider_receipt(q, 'temperature', 'Nhiệt độ tại Huế là 26 độ C.')
    h = provider_receipt(q, 'humidity', 'Độ ẩm ở Huế là 70%.')
    rows = [t, h]
    if mutation == 'expired':
        h['valid_to'] = WHEN.isoformat()
    elif mutation == '429':
        h['transport_status'] = 429
    elif mutation == 'conflict':
        rows += [dict(t, receipt_id='different', fact='Nhiệt độ tại Huế là 20 độ C.')]
    elif mutation == 'missing':
        rows = [t]
    elif mutation == 'coordinates':
        h['coordinates'] = [[0, 0]]
    elif mutation == 'network':
        h['transport_status'] = None
    elif mutation == 'revoked':
        h['status'] = 'REVOKED'
    with provider_review_scope(rows, approved_sources={SOURCE}, serving_at=WHEN):
        result = ConversationIntelligenceEngine().answer(q, allow_inline_research=False)
        assert evaluate_case(q, 'WEATHER', result, review_time=WHEN)['ok'] is (mutation is None)
        if mutation is None:
            assert observe_execution(q, result)['operational_evidence'] == rows
            changed = deepcopy(result)
            changed['operational_evidence'][0]['provider_revision'] = 'new'
            assert not evaluate_case(q, 'WEATHER', changed, review_time=WHEN)['ok']
        else:
            assert result['data_status'] == 'UNKNOWN'


def _asset(slug, kind='image', day=21):
    stamp = f'2026-12-{day}T08:00:00+07:00'
    binding = dict(kind=kind, media_id=slug, entity_id='dst:hue', revision=3, media_url=f'https://example.invalid/{slug}', source_url=SOURCE)
    return {**binding, 'state':'APPROVED', 'rights':'DISPLAY_ALLOWED', 'license':'CC BY 4.0',
            'rights_valid_to':'2027-01-01T00:00:00+00:00', 'locator':'QA fixture location',
            'captured_at':stamp, 'capture_basis':'SOURCE_CAPTURE_METADATA',
            'content_review': {'state':'EXACT_CONTENT_CONFIRMED', 'binding_sha256':_digest(binding),
                               'reviewed_at':'2026-12-26T10:00:00+00:00',
                               'capture_sha256':_digest({'media_id':slug,'revision':3,'captured_at':stamp})}}


@pytest.mark.parametrize('question,assets,mode', [
    ('Ảnh và video đại diện đã kiểm chứng về Huế?', ['photo','film'],'ILLUSTRATION'),
    ('Ảnh đại diện mới nhất của Huế là ảnh nào?', ['older','recent'],'LATEST_IN_SCOPED_SNAPSHOT'),
    ('Kiểm kê kho ảnh của Huế có hồ sơ gắn sai địa điểm không?', ['photo','blocked'],'INVENTORY'),
])
def test_reviewed_media_through_real_engine(isolated, question, assets, mode):
    records = [_asset(name, 'video' if name == 'film' else 'image', 21+i) for i,name in enumerate(assets)]
    if mode == 'INVENTORY':
        asset = records[1]
        asset.update(state='QUARANTINED', entity_id='dst:other')
        relevant = {key:asset[key] for key in ('media_id','entity_id','revision','media_url','source_url','kind')}
        relevant.update(review_entity_id='dst:hue', decision='WRONG_SUBJECT')
        asset['inventory_review'] = {'decision':'WRONG_SUBJECT','reviewed_at':WHEN.isoformat(),
                                     'binding_sha256':_digest(relevant)}
    receipt = dict(request_sha256=fingerprint(question), entity_id='dst:hue', assets=records,
                   inventory_sha256=_digest(records), complete_comparison=True, complete_inventory=True,
                   scope='EXACT_REQUEST_SNAPSHOT',checked_at=WHEN.isoformat())
    engine = ConversationIntelligenceEngine()
    with media_review_scope([receipt], allowed_sources={SOURCE}, instant=WHEN):
        result = engine.answer(question, allow_inline_research=False)
        assert result.get('media_mode') == mode
        assert evaluate_case(question,'MEDIA',result,review_time=WHEN)['ok']
        changed = deepcopy(result)
        changed['media_evidence'][0]['source_url'] = 'https://example.invalid/wrong'
        assert not evaluate_case(question,'MEDIA',changed,review_time=WHEN)['ok']
        if mode == 'LATEST_IN_SCOPED_SNAPSHOT':
            assert [r['media_id'] for r in result['media_evidence']] == ['recent']
    assert not evaluate_case(question,'MEDIA',result,review_time=WHEN)['ok']
    records[0]['rights'] = 'WITHDRAWN'
    receipt['inventory_sha256'] = _digest(records)
    with media_review_scope([receipt], allowed_sources={SOURCE}, instant=WHEN):
        result = engine.answer(question, allow_inline_research=False)
        assert not evaluate_case(question,'MEDIA',result,review_time=WHEN)['ok']


def test_one_reviewed_sentence_can_supply_two_distinct_dates(reviewed_answer):
    name = 'Cầu Minh Họa'
    q = f'{name} xây dựng và trùng tu năm nào?'
    sentence = f'{name} được xây dựng năm 1820 và được trùng tu năm 1952.'
    assert evaluate_case(q, 'HISTORY', reviewed_answer(name, 'topic:09','HISTORY',sentence))['ok']


def test_unbound_province_cannot_be_replaced_by_another_valid_province():
    from coverage_registry import scoped_administration
    from conversation_engine import _registry_scope_answer

    place = {'name':'Thành phố Huế', 'entity_type':'PROVINCE', 'entity_id':'adm:01', 'admin_unit':'Thành phố Hà Nội'}
    assert scoped_administration(place)['admin_unit'] is None
    lines, state, sources, missing = _registry_scope_answer([place],'ADMIN')
    assert state == 'UNKNOWN' and not sources and missing == [place['name']]
    assert not any('Hà Nội' in line for line in lines)
