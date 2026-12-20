import pytest
from research_brain import ResearchBrain, task_identity
from adaptive_research_engine import AdaptiveResearchEngine
from scoped_article_research import collect, _spans
from evidence_engine import EvidenceEngine

BASE={"entity_id":"dst:hoi-an","entity":"Hội An","domain":"FOOD",
      "question":"Nguồn gốc và cách thưởng thức món đặc trưng?",
      "required_claim_scopes":[{"entity_id":"dst:hoi-an","topic_id":"topic:26/origin"},
                               {"entity_id":"dst:hoi-an","topic_id":"topic:26/serving"}],
      "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}

def task(**kw):
    row={**BASE,**kw}
    row["task_id"]=task_identity(row)
    return row

@pytest.mark.parametrize("changes",[
    {}, {"execution_authorized":True},
    {"execution_authorized":True,"source_read_authorized":False},
    {"execution_authorized":True,"source_read_authorized":True,"review_only":True},
    {"execution_authorized":True,"source_read_authorized":True,"national_scope_id":"national:fixture"},
    {"execution_authorized":True,"source_read_authorized":True,"review_source_allowlist":["wikidata"]},
    {"execution_authorized":True,"source_read_authorized":True,"review_lane":True},
    {"execution_authorized":True,"source_read_authorized":True,"review_source_allowlist":None},
])
def test_no_unauthorized_calls(changes):
    def deny(*args): raise AssertionError("unexpected provider")
    result=collect(task(**changes),provider_factory=deny)
    assert not result["sources"] and not result["observations"]
    assert result["reference_review"]["claim_verified"] is False

def test_read_body_and_candidate_only(monkeypatch):
    import knowledge_recognition
    monkeypatch.setattr(knowledge_recognition,"recognize",lambda name:{"entities":[{"entity_id":"dst:hoi-an","name":"Hội An","is_geographic":True}]})
    calls=[]
    class Provider:
        def __init__(self,*args): pass
        def get(self,path,params,**kw):
            calls.append(params)
            assert kw=={"timeout":5,"max_attempts":1,"follow_redirects":False}
            if "list" in params:
                assert params["srsearch"]=="Hội An ẩm thực"
                return {"ok":True,"data":{"query":{"search":[{"pageid":12,"title":"Hội An"}]}}}
            return {"ok":True,"data":{"query":{"pages":{"12":{"pageid":12,"title":"Hội An","lastrevid":3,
                    "extract":"== Ẩm thực ==\nĐây là đoạn tư liệu mô phỏng dùng để thử nhận diện phần nội dung ẩm thực theo đúng chủ đề.\n== Địa lý ==\nKhông được lấy đoạn này."}}}}}
    result=collect(task(execution_authorized=True,source_read_authorized=True),limit=2,provider_factory=Provider)
    assert len(calls)==2 and len(result["observations"])==2
    assert result["reference_review"]["article_read"] is True
    for row in result["observations"]:
        assert row["source_url"].endswith("oldid=3") and row["revision_id"]==3
        assert row["value"]["reference_only"] is True
        assert len(row["value"]["extract"].split())<=18
    assert EvidenceEngine().assess(result["observations"],"FOOD")["status"]=="UNVERIFIED"

def test_scope_and_hold_follow_through():
    parent=task(execution_authorized=False,source_read_authorized=False)
    child=AdaptiveResearchEngine().followups(parent,{"status":"CANDIDATE"},max_questions=1)[0]
    planned=ResearchBrain().plan([child])[0]
    assert planned["required_claim_scopes"]==BASE["required_claim_scopes"]
    assert planned["scope_incomplete"] is True
    assert planned["execution_authorized"] is False and planned["source_read_authorized"] is False
    assert planned["publication_policy"]=="REVIEW_REQUIRED"
    with pytest.raises(ValueError):
        ResearchBrain().plan([{**BASE,"required_claim_scopes":[{"entity_id":"dst:other","topic_id":"topic:09"}]}])

def test_no_wrong_section():
    assert _spans("== Địa lý ==\nNội dung mẫu đủ dài nhưng không nói về ẩm thực địa phương.",BASE["required_claim_scopes"])==[]


def test_distinct_missing_scopes_do_not_share_completion(tmp_path):
    from research_completion_ledger import ResearchCompletionLedger
    a=task()
    b=task(required_claim_scopes=[BASE["required_claim_scopes"][0]])
    ledger=ResearchCompletionLedger(tmp_path)
    ledger.mark(a,{"decision":"DONE"},{"status":"CANDIDATE_REVIEW"})
    assert ledger.is_completed(a)
    assert not ledger.is_completed(b)


def test_depth_facets_use_exact_headings_and_remain_reference_only():
    scopes=[{"topic_id":"topic:18/customs"},{"topic_id":"topic:25"},{"topic_id":"topic:20"}]
    raw=("== Phong tục tập quán ==\nĐây là đoạn thử nghiệm về phong tục địa phương có đủ số từ để trích dẫn.\n"
         "== Làng nghề ==\nĐây là đoạn thử nghiệm về nghề thủ công truyền thống tại một địa phương.\n"
         "== Kinh tế ==\nThông tin mô phỏng kinh tế không được gán sang tín ngưỡng hoặc làng nghề.")
    rows=_spans(raw,scopes)
    assert {r[0] for r in rows}=={"topic:18/customs","topic:25"}
    assert all(len(r[2].split())<=18 for r in rows)
    held=task(required_claim_scopes=[{"entity_id":"dst:hoi-an","topic_id":"topic:25"}])
    def deny(*args): raise AssertionError("unexpected provider")
    assert collect(held,provider_factory=deny)["sources"]==[]


def test_craft_economy_uses_heritage_reference_lane_without_widening_general_economy(monkeypatch):
    import scoped_article_research as mod
    import knowledge_recognition
    monkeypatch.setattr(knowledge_recognition,"recognize",lambda name:{"entities":[{"entity_id":"dst:hoi-an","name":"Hội An","is_geographic":True}]})
    calls=[]
    class Provider:
        def __init__(self,*args): pass
        def get(self,path,params,**kw):
            calls.append(params)
            return {"ok":True,"data":{"query":{"search":[]}}}
    craft=task(domain="ECONOMY",required_claim_scopes=[{"entity_id":"dst:hoi-an","topic_id":"topic:25"}],
               execution_authorized=True,source_read_authorized=True)
    result=collect(craft,provider_factory=Provider)
    assert len(calls)==1 and calls[0]["srsearch"]=="Hội An làng nghề"
    assert result["reference_review"]["claim_verified"] is False
    calls.clear()
    ordinary=task(domain="ECONOMY",execution_authorized=True,source_read_authorized=True)
    assert not collect(ordinary,provider_factory=Provider)["sources"]
    assert not calls


def test_explicit_wikivoyage_adapter_is_reference_only_and_same_family(monkeypatch):
    import knowledge_recognition
    from source_independence_engine import SourceIndependenceEngine
    monkeypatch.setattr(knowledge_recognition,"recognize",lambda name:{"entities":[
        {"entity_id":"dst:hoi-an","name":"Hội An","is_geographic":True}]})
    calls=[]
    class Provider:
        def __init__(self,source,base,attribution):
            assert source=="wikivoyage" and base=="https://vi.wikivoyage.org"
        def get(self,path,params,**kw):
            calls.append(params)
            if "list" in params:
                return {"ok":True,"data":{"query":{"search":[{"pageid":13,"title":"Hội An"}]}}}
            return {"ok":True,"data":{"query":{"pages":{"13":{"pageid":13,"title":"Hội An",
                  "lastrevid":4,"extract":"== Ẩm thực ==\nĐây là đoạn giả lập kiểm thử có đủ số từ và không phải tư liệu thực tế."}}}}}
    approved=task(execution_authorized=True,source_read_authorized=True,
                  review_lane=True,review_source_allowlist=["wikivoyage"])
    result=collect(approved,limit=2,provider_factory=Provider)
    assert len(calls)==2 and result["observations"]
    assert all(o["source_url"]=="https://vi.wikivoyage.org/w/index.php?oldid=4"
               and o["value"]["reference_only"] for o in result["observations"])
    assert not result["reference_review"]["publication_authorized"]
    assert EvidenceEngine().assess(result["observations"],"FOOD")["status"]=="UNVERIFIED"
    assert SourceIndependenceEngine().assess([{"source":"wikipedia"},{"source":"wikivoyage"}])["independent_source_families"]==1
    calls.clear()
    assert not collect({**approved,"source_read_authorized":False},provider_factory=Provider)["sources"]
    assert not calls


def test_article_adapter_holds_relationship_scope_even_with_read_grant(monkeypatch):
    import knowledge_recognition
    monkeypatch.setattr(knowledge_recognition,"recognize",lambda name:{"entities":[
        {"entity_id":"dst:hoi-an","name":"Hội An","is_geographic":True}]})
    calls=[]
    class Provider:
        def __init__(self,*args):
            calls.append("provider")
        def get(self,*args,**kwargs):
            return {"ok":True,"data":{"query":{"search":[]}}}
    r=collect(task(execution_authorized=True,source_read_authorized=True,
                   related_entity_id="qa:related"),provider_factory=Provider)
    assert calls==[]
    assert r["reference_review"]["status"]=="HOLD_APPROVED_SCOPED_RESEARCH"
    assert r["observations"]==[]


def test_source_advice_does_not_route_relationship_to_single_subject_article():
    from source_intake_contract import intake_advice
    simple = task(execution_authorized=False, source_read_authorized=False)
    assert intake_advice(simple)["scoped_article_adapter_candidates"] == ["wikipedia"]
    relationship = task(execution_authorized=False, source_read_authorized=False,
                        related_entity_id="qa:related")
    advice = intake_advice(relationship)
    assert advice["scope"]["related_entity_id"] == "qa:related"
    assert advice["scoped_article_adapter_candidates"] == []
    assert advice["execution_authorized"] is False
