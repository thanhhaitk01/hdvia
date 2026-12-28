from copy import deepcopy
from datetime import datetime, timezone

import pytest

from journey_engine.engine import CACHED_PLACES_BY_NAME
from knowledge_recognition import recognize
from qa import selfqa_technical as technical
from qa.operational_evidence import provider_review_scope
from qa.score_policy import RUBRIC_VERSION
from self_qa_loop import evaluate_case, SelfQALoop
from selfqa_catalog import PLACES, fingerprint
from selfqa_feedback_loop import offline
from test_media_request_alternatives import stored_image
from test_reviewed_answer_scopes import answer_frozen


INSTANT = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
URL = 'https://example.invalid/reviewed-operational-source'
SHA, TREE = 'a' * 40, 'b' * 40


def measured(domain, query, fact):
    entities = recognize(query)['entities']
    subjects = [{k: e[k] for k in ('name', 'entity_id')} for e in entities]
    receipt = dict(receipt_id='simulated-receipt', domain=domain, provider_revision='revision-1',
                   request_sha256=fingerprint(query), subject_ids=[e['entity_id'] for e in entities],
                   source_url=URL, field='scope', status='AUTHORIZED', transport_status=200,
                   observed_at='2026-12-26T15:50:00+00:00', valid_from='2026-12-26T15:00:00+00:00',
                   valid_to='2026-12-26T18:00:00+00:00', fact=fact)
    if domain == 'ROUTE':
        receipt['coordinates'] = [list(CACHED_PLACES_BY_NAME[k][1:]) for k in ('huế', 'đà nẵng')]
    answer = dict(ok=True, data_status='LIVE', intent='CURRENT_EVENTS' if domain == 'EVENT' else domain,
                  subjects=subjects, sources=[URL], operational_evidence=[deepcopy(receipt)], answer=fact)
    return receipt, answer


@pytest.mark.parametrize('domain,question,fact', [
    ('WEATHER', 'Thời tiết Huế hôm nay?', 'Huế trời có mưa nhẹ từ 23:00 giờ Việt Nam.'),
    ('CURRENT', 'Hiện trạng ở Huế hôm nay?', 'Huế tiếp tục áp dụng khung giờ thử của thông báo.'),
    ('SAFETY', 'Ở Huế hôm nay có cảnh báo an toàn gì?', 'Huế có cảnh báo thử về đoạn đường trơn.'),
    ('SERVICE', 'Dịch vụ hỗ trợ ở Huế còn hoạt động không?', 'Huế có điểm hỗ trợ mẫu mở đến 01:00 giờ Việt Nam.'),
    ('EVENT', 'Huế hôm nay có sự kiện nào?', 'Huế có buổi kiểm thử công khai lúc 23:00 giờ Việt Nam.'),
    ('ROUTE', 'Từ Huế đến Đà Nẵng bao xa và mất bao lâu?', 'Tuyến thử Huế đến Đà Nẵng dài 90 km, mất 2 giờ.'),
])
def test_authorized_operational_path(domain, question, fact):
    record, answer = measured(domain, question, fact)
    assert not evaluate_case(question, domain, answer, review_time=INSTANT)['ok']
    with provider_review_scope([record], approved_sources={URL}):
        assert evaluate_case(question, domain, answer, review_time=INSTANT)['ok']
        assert not evaluate_case(question, domain, dict(answer, answer=fact + ' Thêm 900 người.'), review_time=INSTANT)['ok']
        changed = deepcopy(answer)
        changed['operational_evidence'][0]['provider_revision'] = 'different'
        assert not evaluate_case(question, domain, changed, review_time=INSTANT)['ok']
        assert not evaluate_case(question + ' Ngày mai thì sao?', domain, answer, review_time=INSTANT)['ok']


@pytest.mark.parametrize('mutation', [
    {'valid_until': 'unused', 'valid_to': '2026-12-26T16:00:00+00:00'},
    {'valid_from': '2026-12-26T17:00:00+00:00'}, {'observed_at': '2026-12-26T16:30:00+00:00'},
    {'valid_to': '2026-12-26T18:00:00'}, {'transport_status': 429}, {'transport_status': None},
    {'status': 'REVOKED'}, {'status': 'MISSING_SOURCE'}, {'subject_ids': ['dst:ha-noi']},
])
def test_operational_confidence_requires_current_source(mutation):
    question = 'Thời tiết Huế hôm nay?'
    record, answer = measured('WEATHER', question, 'Huế trời có mưa nhẹ từ 23:00 giờ Việt Nam.')
    record.update(mutation)
    answer['operational_evidence'] = [deepcopy(record)]
    with provider_review_scope([record], approved_sources={URL}):
        assert not evaluate_case(question, 'WEATHER', answer, review_time=INSTANT)['ok']


@pytest.mark.parametrize('change', ['missing', 'reversed'])
def test_operational_route_requires_ordered_coordinates(change):
    question = 'Từ Huế đến Đà Nẵng bao xa và mất bao lâu?'
    record, answer = measured('ROUTE', question, 'Tuyến thử Huế đến Đà Nẵng dài 90 km, mất 2 giờ.')
    if change == 'missing':
        del record['coordinates']
    else:
        record['coordinates'].reverse()
    answer['operational_evidence'] = [deepcopy(record)]
    with provider_review_scope([record], approved_sources={URL}):
        decision = evaluate_case(question, 'ROUTE', answer, review_time=INSTANT)
        assert not decision['ok'] and 'operational_snapshot_mismatch' in decision['failures']


def test_operational_route_cannot_swap_endpoints_or_admit_conflicting_revisions():
    question = 'Từ Huế đến Đà Nẵng bao xa và mất bao lâu?'
    a, answer = measured('ROUTE', question, 'Tuyến thử Huế đến Đà Nẵng dài 90 km, mất 2 giờ.')
    b = dict(a, receipt_id='conflicting', provider_revision='revision-2', fact='Tuyến thử dài 200 km.')
    with provider_review_scope([a, b], approved_sources={URL}):
        assert not evaluate_case(question, 'ROUTE', dict(answer, operational_evidence=[a, b]), review_time=INSTANT)['ok']
    a['subject_ids'].reverse()
    with provider_review_scope([a], approved_sources={URL}):
        assert not evaluate_case(question, 'ROUTE', dict(answer, operational_evidence=[a]), review_time=INSTANT)['ok']


@pytest.fixture
@offline()
def scored(monkeypatch):
    from datetime import datetime
    loop = SelfQALoop()
    original = loop.engine.answer
    answers = []
    def capture(question, **kwargs):
        result = original(question, **{**kwargs, 'allow_inline_research': False})
        answers.append(technical.observe_execution(question, result))
        return result
    with monkeypatch.context() as patch:
        patch.setattr(loop.engine, 'answer', capture)
        report = loop.run_many([dict(name=n, entity_id='selfqa-' + s) for n, s in PLACES], save_report=False)
    report.update(target_sha=SHA, target_tree=TREE,
                  reference_checks=loop.run_reference_checks(review_time=datetime.fromisoformat(report['assessed_at'])))
    return report, dict(target_sha=SHA, target_tree=TREE, count=len(answers), answers=answers)


def test_content_receipt_checks_exact_checkout_and_order(scored):
    report, observations = scored
    binding = technical.content_receipt(report, observations, SHA, TREE)
    assert binding['evaluation']['rubric_version'] == RUBRIC_VERSION
    assert len(binding['cases']) == 300 and len(binding['references']) == 15
    for field, value in [('answer', 'Một câu trả lời bị sửa.'), ('subjects', []),
                         ('media_evidence', [{'media_id': 'edited'}]), ('sources', [URL]),
                         ('knowledge_evidence', [{'claim_revisions': [{'revision': 99}]}])]:
        changed = deepcopy(observations)
        changed['answers'][10][field] = value
        with pytest.raises(ValueError, match='Content binding mismatch'):
            technical.content_receipt(report, changed, SHA, TREE)
    changed = deepcopy(observations)
    changed['answers'][0], changed['answers'][1] = changed['answers'][1], changed['answers'][0]
    with pytest.raises(ValueError, match='Content binding mismatch'):
        technical.content_receipt(report, changed, SHA, TREE)
    for old in (None, 'obsolete'):
        with pytest.raises(ValueError, match='Content evaluator mismatch'):
            technical.content_receipt(dict(report, review_version=old), observations, SHA, TREE)
    with pytest.raises(ValueError, match='Content checkout mismatch'):
        technical.content_receipt(report, observations, SHA, 'c' * 40)


def test_image_grades_only_the_independently_publishable_revision(stored_image):
    import json
    from conversation_engine import ConversationIntelligenceEngine

    index, record = stored_image
    engine = ConversationIntelligenceEngine()
    question = 'Ảnh minh họa đã kiểm chứng về Huế?'
    with offline():
        answer = engine.answer(question, allow_inline_research=False)
        decision = evaluate_case(question, 'MEDIA', answer, review_time=INSTANT)
        assert decision['ok'], decision['failures']
        changed = deepcopy(answer)
        changed['media_evidence'][0]['license'] = 'edited'
        assert not evaluate_case(question, 'MEDIA', changed, review_time=INSTANT)['ok']
        assert not evaluate_case('Ảnh mới nhất về Huế?', 'MEDIA', answer, review_time=INSTANT)['ok']
        data = json.loads(index.read_text())
        data['records'][0]['status'] = 'REVOKED'
        index.write_text(json.dumps(data))
        assert not evaluate_case(question, 'MEDIA', answer, review_time=INSTANT)['ok']
        assert not engine.answer(question, allow_inline_research=False).get('media_evidence')


@pytest.mark.parametrize('year', [951, 1820])
def test_reviewed_construction_can_use_bounded_equivalent_wording(reviewed_answer, year):
    name = 'Cầu Minh Họa'
    question = name + ' xây khi nào?'
    fact = f'{name} được xây dựng vào năm {year}.'
    answer = reviewed_answer(name, 'topic:09', 'HISTORY', fact)
    answer['answer'] = fact.replace('vào năm', 'năm')
    assert evaluate_case(question, 'HISTORY', answer, review_time=INSTANT)['ok']
    answer['answer'] += ' Trùng tu năm 1900.'
    assert not evaluate_case(question, 'HISTORY', answer, review_time=INSTANT)['ok']


def test_local_relationship_grades_requested_facets_with_current_revisions(answer_frozen, monkeypatch):
    from test_local_relationship_scope import RELATION_TOPICS, local_record
    from qa import frozen_answer_scope

    question = 'Đà Nẵng liên hệ với những địa điểm, nhân vật, sự kiện và di sản nào?'
    records = [local_record('Đà Nẵng', 'dst:da-nang', topic) for topic in RELATION_TOPICS]
    monkeypatch.setenv('VERCEL_ENV', 'qa')
    monkeypatch.setenv('HDVIA_AUTOMATION_STOP', '1')
    with offline():
        result = answer_frozen(question, records)
        incomplete = answer_frozen(question, records[:-1])
    claims = {r['knowledge_id']: r for r in records}
    token = frozen_answer_scope._stopped_scope.set((claims, {}))
    try:
        grade = evaluate_case(question, 'RELATIONSHIPS', result, review_time=INSTANT)
        assert grade['ok'], grade['failures']
        assert not evaluate_case(question, 'RELATIONSHIPS', incomplete, review_time=INSTANT)['ok']
        with_old_revision = deepcopy(result)
        with_old_revision['knowledge_evidence'][0]['claim_revisions'][0]['revision'] = 1
        assert not evaluate_case(question, 'RELATIONSHIPS', with_old_revision, review_time=INSTANT)['ok']
        claims[records[-1]['knowledge_id']] = dict(records[-1], status='REVOKED', revision=3)
        assert not evaluate_case(question, 'RELATIONSHIPS', result, review_time=INSTANT)['ok']
    finally:
        frozen_answer_scope._stopped_scope.reset(token)


def test_direct_edge_has_one_direction_and_exact_revision(answer_frozen, monkeypatch):
    from qa import frozen_answer_scope
    from test_reviewed_answer_scopes import claim

    q = 'Nguyễn Du có mối liên hệ về quê quán với Hà Tĩnh không?'
    source, destination = recognize(q)['entities']
    fact = 'Nguyễn Du có quê quán ở Hà Tĩnh.'
    edge = claim('qa:direct', source['entity_id'], source['name'], 'topic:15', 'PEOPLE', fact, URL)
    edge.update(related_entity_id=destination['entity_id'], relation_links=[{
        'target_entity_id': destination['entity_id'], 'relation_type': 'PERSON_HOMETOWN', 'excerpt': fact,
        'review_status': 'ANNOTATED_EXISTING_REVIEWED_CLAIM',
    }])
    edge['provenance'][0]['related_entity_id'] = destination['entity_id']
    monkeypatch.setenv('VERCEL_ENV', 'qa')
    monkeypatch.setenv('HDVIA_AUTOMATION_STOP', '1')
    monkeypatch.setenv('HDVIA_TASK_CHECKPOINT_BACKEND', 'postgres')
    with offline():
        result = answer_frozen(q, [edge])
        reverse = answer_frozen('Hà Tĩnh có mối liên hệ về quê quán với Nguyễn Du không?', [edge])
    assert result['data_status'] == 'VERIFIED' and reverse['data_status'] != 'VERIFIED'
    token = frozen_answer_scope._stopped_scope.set(({edge['knowledge_id']: edge}, {}))
    try:
        assert evaluate_case(q, 'RELATIONSHIPS', result, review_time=INSTANT)['ok']
        changed = deepcopy(result)
        changed['knowledge_evidence'][0]['claim_revisions'][0]['revision'] = 19
        assert not evaluate_case(q, 'RELATIONSHIPS', changed, review_time=INSTANT)['ok']
    finally:
        frozen_answer_scope._stopped_scope.reset(token)
