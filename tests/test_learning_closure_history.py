"""Real stable-answer consumption and research/quality separation."""
import pytest

from research_result_evaluator import ResearchResultEvaluator
from selfqa_feedback_loop import offline
from conversation_engine import ConversationIntelligenceEngine
from self_qa_loop import evaluate_case
from knowledge_layer import load_typed_claims

@pytest.mark.parametrize("name,eid,marks", [
    ("Hội An","dst:hoi-an",("XVII","1999")),
    ("Huế","dst:hue",("1802","1945","1993")),
    ("Hà Nội","dst:ha-noi",("1010","1831","1954")),
    ("Hạ Long","dst:ha-long",("1993","Hoành Bồ","2020")),
    ("Thành phố Hồ Chí Minh","adm:79",("1698","1976","2025")),
    ("Quảng Ngãi","rec:447e8be38c9a259a1644",("1976","1989","2025")),
])
def test_reviewed_history_reaches_real_answer(name,eid,marks,monkeypatch):
    monkeypatch.setenv("VERCEL_ENV","production")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION","1")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","0")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED","0")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH","0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")
    cid=f"typed-v3:{eid}:topic:09"
    with offline():
        claim=next(row for row in load_typed_claims() if row["knowledge_id"]==cid)
        engine=ConversationIntelligenceEngine()
        for query in (f"Các mốc hình thành và biến đổi quan trọng của {name} là gì?", f"Lịch sử {name}"):
            answer=engine.answer(query,allow_inline_research=False)
            assert answer["data_status"]=="VERIFIED", (query,answer["answer"])
            assert all(m in answer["answer"] for m in marks), query
            assert any(e.get("entity_id")==eid and e.get("claim_key")=="topic:09" and cid in e.get("claim_ids",[]) and set(e.get("source_urls",[]))==set(claim["sources"]) for e in answer["knowledge_evidence"]),query
            result=evaluate_case(query,"HISTORY",answer)
            assert result["ok"], (query,result["failures"])
            assert result["quality_feedback"]["state"]=="TRACEABLE_ANSWER_PASSED"

@pytest.mark.parametrize("status,pipeline,expected", [
    ("CANDIDATE_REVIEW",{},"WAITING_CURATOR"),
    ("UNVERIFIED",{},"EVIDENCE_INCOMPLETE"),
    ("VERIFIED",{"promotion":{"promoted":False}},"WAITING_PUBLICATION"),
    ("VERIFIED",{"promotion":{"promoted":True,"record":{}},"sync":{"ok":True}},"WAITING_PUBLICATION_OR_SYNC"),
])
def test_research_completion_never_closes_answer_gap(status,pipeline,expected):
    result=ResearchResultEvaluator().evaluate({},{"status":status},[],pipeline=pipeline)
    assert result["quality_state"]==expected
    assert result["quality_gap_closed"] is False

def test_untraceable_claim_cannot_be_a_closed_quality_gap():
    result=evaluate_case("Lịch sử Hội An","HISTORY",{"answer":"Lịch sử Hội An qua nhiều mốc hình thành và phát triển.","intent":"HISTORY","data_status":"VERIFIED","places":[{"name":"Hội An"}],"cognition":{"complete":True,"total":1,"fulfilled":1,"coverage":[{"entity_id":"dst:hoi-an","topic_id":"topic:09","status":"AVAILABLE","fact_count":1}]}})
    assert not result["ok"] and result["quality_feedback"]["state"]=="OPEN"
    assert result["quality_feedback"]["missing_scopes"][0]["topic_id"]=="topic:09"
