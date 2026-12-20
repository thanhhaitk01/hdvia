"""Held-out phrasing and source-governance regression, no network."""
import pytest
from knowledge_recognition import recognize
from knowledge_cognition import plan_query, synthesize
from knowledge_quality import source_score, assess
from knowledge_intelligence import score_source
from cognitive_control import model_review
from unittest.mock import Mock

@pytest.mark.parametrize('query,facet,action',[
 ('Mỹ Sơn hình thành và phát triển ra sao?', 'topic:09','LOOKUP'),
 ('Mỹ Sơn có quá trình phát triển qua các thời kỳ như thế nào?', 'topic:09','LOOKUP'),
 ('Bún bò Huế gồm những gì?', 'topic:26/ingredients','LOOKUP'),
 ('Bún bò Huế được làm từ những gì?', 'topic:26/ingredients','LOOKUP'),
 ('Bún bò Huế có xuất xứ từ đâu?', 'topic:26/origin','LOOKUP'),
 ('Hội An và Mỹ Sơn khác nhau như thế nào về lịch sử?', 'topic:09','COMPARE'),
 ('Hội An và Mỹ Sơn giống và khác nhau về lịch sử?', 'topic:09','COMPARE'),
])
def test_paraphrases_preserve_exact_scope(query,facet,action):
    r=recognize(query)
    plan=plan_query(query,r,'GENERAL_QA')
    assert plan['action']==action
    assert plan['topics']==[facet]
    assert {job['entity']['entity_id'] for job in plan['jobs']}=={e['entity_id'] for e in r['entities']}
    assert synthesize(plan)['cognition']['topics']==[facet]

@pytest.mark.parametrize('source', ['https://example.org/gov.vn','https://gov.vn.example.org','https://example.org/?x=unesco.org','https://gov.vn@example.org/','fake wikipedia blog','https://wikipedia.org.example.org','https://example.org#openstreetmap'])
def test_untrusted_host_never_gets_publisher_score(source):
    assert source_score(source,'official')==.50
    assert score_source(source,'manual')==.50

@pytest.mark.parametrize('source,expected',[('https://vietnamtourism.gov.vn/a',.95),('https://whc.unesco.org/a',.95),('Wikipedia vi',.80),('https://www.wikidata.org/wiki/Q1',.80),('OpenStreetMap',.75)])
def test_known_source_labels_and_host(source,expected):
    assert score_source(source)==source_score(source)==expected

def test_unknown_timestamp_not_fresh_and_same_host_counted_once():
    q=assess({'source':'https://whc.unesco.org/a'},['https://whc.unesco.org/b','https://whc.unesco.org/c','junk'])
    assert q['freshness_score']<1 and q['corroboration_count']==1
    assert assess({'source':'https://whc.unesco.org/a','updated_at':'2999-01-01T00:00:00Z'})['freshness_score']<1

def test_malformed_provider_output_does_not_break_response(monkeypatch):
    monkeypatch.setenv('VERCEL_ENV','preview');monkeypatch.setenv('HDVIA_COGNITIVE_PREVIEW','1');monkeypatch.setenv('HDVIA_COGNITIVE_BUDGET_APPROVED','1');monkeypatch.setenv('HDVIA_COGNITIVE_PROVIDER','gemini')
    g=Mock();g.ask_cognitive.return_value=None
    assert model_review(g,{'coverage_unknown':['history']})=={'status':'UNAVAILABLE','provider_calls':1}

@pytest.mark.parametrize('tail',['nằm ở khu vực nào','thuộc khu vực nào'])
def test_location_alias_is_reference_not_poi(tail):
    from province_data import province_location_reference
    q='Tỉnh Quảng Ngãi '+tail+'?'
    assert province_location_reference(q,recognize(q))['entity_id']=='adm:51'
    extra=q[:-1]+' và có ranh giới thế nào?'
    assert province_location_reference(extra,recognize(extra)) is None

def test_same_source_does_not_raise_quality_score():
    entry={'source':'https://whc.unesco.org/a'}
    assert assess(entry,['https://whc.unesco.org/b'])['score']==assess(entry,[])['score']

def test_history_paraphrase_actual_answer():
    from conversation_engine import ConversationIntelligenceEngine
    from selfqa_feedback_loop import offline
    from unittest.mock import patch
    from qa.knowledge_coverage_diagnostic import FLAGS
    import os
    with offline(),patch.dict(os.environ,FLAGS):
        result=ConversationIntelligenceEngine().answer('Mỹ Sơn hình thành và phát triển ra sao?',allow_inline_research=False)
    assert result['intent']=='HISTORY'
    assert 'Chăm Pa' in result['answer']
    assert result['data_status']=='VERIFIED'
