import pytest
from knowledge_cognition import build_guide_narrative


def fact(text='Dữ kiện mẫu.', year=None, source=True):
    return {'value':text, 'event_year':year, 'source':'HDVIA Verified Knowledge Warehouse', 'source_urls':['https://example.invalid/source'] if source else [],
            'claim_ids':[f'qa:{year}:{text}'] if source else []}


def section(*facts, facet='topic:09', entity='site:sample', label='Lịch sử'):
    return {'entity_id':entity, 'subject':'Điểm mẫu', 'facet':facet, 'label':label, 'facts':list(facts)}


def render(sections, **plan):
    lines, report = build_guide_narrative(plan, sections)
    return '\n'.join(lines), report


def test_distinct_years_same_text():
    answer, report = render([section(fact(year=1901), fact(year=1902))])
    assert '1901' in answer and '1902' in answer and answer.index('1901') < answer.index('1902')
    assert report['fact_count'] == 2


def test_single_reviewed_year_visible():
    answer, report = render([section(fact(year=1802))])
    assert '1802' in answer and report['fact_count'] == 1


def test_dated_and_undated_separate():
    answer, report = render([section(fact(year=1901), fact())])
    assert '1901' in answer and report['fact_count'] == 2


def test_same_year_dedup():
    answer, report = render([section(fact(year=1901), fact(year=1901))])
    assert report['fact_count'] == 1 and answer.count('Dữ kiện mẫu.') == 1


def test_no_invented_year():
    answer, report = render([section(fact())])
    assert 'Năm ' not in answer and report['fact_count'] == 1


def test_unverified_facts_excluded():
    answer, report = render([section(fact('UNVERIFIED', 1901, False), fact('VERIFIED', 1902))])
    assert 'UNVERIFIED' not in answer and '1901' not in answer and 'VERIFIED' in answer


def test_same_text_different_entities_not_deduped():
    _, report = render([section(fact(year=1901)), section(fact(year=1901), entity='site:other')])
    assert report['fact_count'] == 2


def test_duration_counts_year_prefix():
    answer, report = render([section(fact(' '.join(['mẫu']*300), 1901), fact('Dữ kiện ngắn.', 1902))], duration_minutes=1)
    assert report['fact_count'] == 1 and report['omitted_for_duration'] == 1
    assert report['spoken_units'] <= 180 and '1902' in answer and '1901' not in answer


def test_dedup_after_successful_emission():
    # First occurrence has an expensive transition; a later occurrence can fit.
    long_label = ' '.join(['chủ đề']*100)
    answer, report = render([section(fact('Dữ kiện trùng.',1901),facet='topic:10',label=long_label), section(fact('Dữ kiện trùng.',1901),facet='topic:09')],duration_minutes=1)
    assert report['fact_count'] == 1 and 'Dữ kiện trùng.' in answer
    assert report['spoken_units'] <= 180


def test_missing_claim_identity_is_not_narrated():
    row=fact('MISSING CLAIM ID',1901)
    row.pop('claim_ids')
    answer, report=render([section(row)])
    assert 'MISSING CLAIM ID' not in answer
    assert report['fact_count']==0
    assert report['facet_gaps'][0]['reason']=='MISSING_VERIFIED_FACT'
