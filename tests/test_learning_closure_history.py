"""Real stable-answer consumption and research/quality separation."""
import pytest

from research_result_evaluator import ResearchResultEvaluator
from selfqa_feedback_loop import offline
from conversation_engine import ConversationIntelligenceEngine
from self_qa_loop import evaluate_case
from knowledge_layer import load_typed_claims
from test_knowledge_publication_regressions import reviewed_claim, append_claims

def isolate_claims(monkeypatch, tmp_path, *rows):
    import knowledge_layer
    path=tmp_path/"qa-synthetic-ledger.jsonl"
    append_claims(path,*rows)
    monkeypatch.setattr(knowledge_layer,"VERIFIED_KNOWLEDGE_FILE",path)


@pytest.mark.parametrize("name,eid,marks", [
    ("Hội An","dst:hoi-an",("XVII","1999")),
    ("Huế","dst:hue",("1802","1945","1993")),
    ("Hà Nội","dst:ha-noi",("1010","1831","1954")),
    ("Hạ Long","dst:ha-long",("1993","Hoành Bồ","2020")),
    ("Thành phố Hồ Chí Minh","adm:79",("1698","1976","2025")),
    ("Quảng Ngãi","rec:447e8be38c9a259a1644",("1976","1989","2025")),
])
def test_reviewed_history_reaches_real_answer(name,eid,marks,monkeypatch,tmp_path):
    monkeypatch.setenv("VERCEL_ENV","production")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION","1")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","0")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED","0")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH","0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")
    cid=f"typed-v3:{eid}:topic:09"
    # Keep real identity/routing labels, but use fictional, non-historical facts.
    marks=tuple(f"mốc QA {i+1}" for i in range(len(marks)))
    isolate_claims(monkeypatch,tmp_path,reviewed_claim(knowledge_id=cid,entity_id=eid,entity=name, question=f"Lịch sử {name}",value="Dữ kiện lịch sử giả lập: " + "; ".join(marks) + ".",publication_status="APPROVED_FOR_PUBLICATION"))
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


@pytest.mark.parametrize("name,eid,dishes", [
    ("Đà Nẵng","dst:da-nang",("Mì Quảng","Bánh tráng cuốn thịt heo")),
    ("Hội An","dst:hoi-an",("Mì Quảng","Cao lầu")),
    ("Huế","dst:hue",("Bún bò Huế","Bánh bèo")),
    ("Hà Nội","dst:ha-noi",("Bún chả","Bún thang")),
    ("Hạ Long","dst:ha-long",("Chả mực","ngán")),
    ("Đà Lạt","dst:da-lat",("Bánh căn","Bánh tráng nướng")),
    ("Thành phố Hồ Chí Minh","adm:79",("Cơm tấm","Hủ tiếu")),
    ("Quảng Ngãi","rec:447e8be38c9a259a1644",("Don","Ram bắp")),
])
def test_food_origin_and_serving_reach_real_answer(name,eid,dishes,monkeypatch,tmp_path):
    monkeypatch.setenv("VERCEL_ENV","production")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION","1")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","0")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED","0")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH","0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")
    dishes=("món mẫu QA A","món mẫu QA B")
    isolate_claims(monkeypatch,tmp_path,*[reviewed_claim(
        knowledge_id=f"typed-v3:{eid}:topic:26/{facet}",entity_id=eid,entity=name,domain="FOOD",
        topic_id=f"topic:26/{facet}",question=f"Ẩm thực {name}",
        value=f"Dữ kiện QA {facet}: {dishes[0]} và {dishes[1]}; nguồn gốc chưa thống nhất.",
        publication_status="APPROVED_FOR_PUBLICATION") for facet in ("origin","serving")])
    with offline():
        engine=ConversationIntelligenceEngine()
        for query in (f"Nguồn gốc và cách thưởng thức các món đặc trưng tại {name} như thế nào?", f"Ẩm thực {name}: nguồn gốc và cách thưởng thức món đặc trưng?"):
            answer=engine.answer(query,allow_inline_research=False)
            assert answer["data_status"]=="VERIFIED", (query,answer["answer"])
            assert all(d.lower() in answer["answer"].lower() for d in dishes),query
            evidence=[e for e in answer["knowledge_evidence"] if e.get("entity_id")==eid]
            for facet in ("origin","serving"):
                topic=f"topic:26/{facet}"
                assert any(e.get("claim_key")==topic and f"typed-v3:{eid}:{topic}" in e.get("claim_ids",[]) and e.get("source_urls") for e in evidence),query
            result=evaluate_case(query,"FOOD",answer)
            assert result["ok"] and result["quality_feedback"]["state"]=="TRACEABLE_ANSWER_PASSED", (query,result["failures"])
            if name=="Hội An":
                assert "chưa thống nhất" in answer["answer"]


def test_legacy_detail_gap_routes_exact_missing_facets():
    from selfqa_research_queue import SUBJECTS, build_handoff, json_bytes
    q="Nguồn gốc và cách thưởng thức các món đặc trưng tại Huế như thế nào?"
    with offline():
        r=evaluate_case(q,"FOOD",{"answer":"Ẩm thực Huế có bún bò và nhiều món bánh.","intent":"FOOD","data_status":"PARTIAL","places":[{"name":"Huế"}],"answer_scope_gaps":["nguồn gốc từng món","cách thưởng thức từng món"]})
        assert not r["ok"]
        scopes=r["quality_feedback"]["missing_scopes"]
        assert {(s["entity_id"],s["topic_id"]) for s in scopes}=={("dst:hue","topic:26/origin"),("dst:hue","topic:26/serving")}
        sha="a"*40
        from qa.score_policy import RUBRIC_VERSION
        report={"target_sha":sha,"review_version":RUBRIC_VERSION,"questions_evaluated":300,"passed":299,"failed":1,"entities":sorted(SUBJECTS),"failures":[{**r,"entity_name":"Huế"}],"failure_types":{"knowledge_gap_declared":1},"evidence_layers":{}}
        handoff=build_handoff(json_bytes(report),event_sha=sha,checkout_sha=sha,target_sha=sha)
        task,=handoff["research_plans"]
        assert task["entity_id"]=="dst:hue" and task.get("topic_id") is None
        assert {s["topic_id"] for s in task["required_claim_scopes"]}=={"topic:26/origin","topic:26/serving"}
        assert task["execution_status"]=="WAIT_APPROVED_EXECUTOR"
