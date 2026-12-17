"""Verify actual request/evaluation/research handoffs without network or facts."""
from unittest.mock import patch
from intelligence_orchestrator import IntelligenceOrchestrator, request_route
from knowledge_depth_engine import KnowledgeDepthEngine
from knowledge_recognition import recognize
from research_brain import ResearchBrain, task_identity
from selfqa_feedback_loop import offline

def fixture():
    rec=recognize("Lịch sử Mỹ Sơn")
    subject=next(e for e in rec["entities"] if e["entity_id"]=="dst:my-son")
    payload={"answer":"Chưa đủ thông tin", "data_status":"UNKNOWN","places":[subject],
             "cognition":{"action":"LOOKUP","total":1,"complete":False,"fulfilled":0,
                          "coverage":[{"entity_id":subject["entity_id"],"topic_id":"topic:09","status":"MISSING"}]}}
    return subject,payload

def test_request_uses_one_policy_even_if_planner_fails(tmp_path):
    orch=IntelligenceOrchestrator(tmp_path)
    with patch.object(orch,"plan_user_query",side_effect=RuntimeError("fixture")):
        cns=orch.begin_user_request("fixture",[],primary_intent="HISTORY",intents=["WEATHER"])
    assert cns["stage"]=="CNS_DEGRADED"
    assert cns["request_route"]==request_route("HISTORY",["WEATHER"])

def test_actual_evaluation_handoff_is_held_and_does_not_store_raw_query(tmp_path):
    subject,payload=fixture()
    orch=IntelligenceOrchestrator(tmp_path)
    with offline():
        audit=orch.finalize_user_answer({},"Lịch sử Mỹ Sơn", "HISTORY",[],[subject],payload)["cognitive_control"]
    receipt=audit["research_feedback"]
    assert receipt["candidate_count"]==1 and receipt["retained_count"]==0
    assert receipt["state"]=="REVIEW_PLAN_ONLY"
    assert not receipt["execution_authorized"] and not receipt["publication_authorized"]
    assert not orch.memory.data["tasks"]

def test_duplicate_scope_and_unknown_subject_do_not_create_task():
    subject,payload=fixture()
    row={"entity_id":subject["entity_id"],"topic_id":"topic:09","state":"MISSING"}
    typed={"action":"LOOKUP","matrix":[row]}
    brain=ResearchBrain()
    tasks=brain.answer_gap_questions(typed,{},[subject])
    assert len(tasks)==1
    assert tasks[0]["required_claim_scopes"]==[{"entity_id":subject["entity_id"],"topic_id":"topic:09"}]
    assert tasks[0]["execution_authorized"] is False
    assert task_identity(tasks[0])==task_identity(brain.answer_gap_questions(typed,{},[subject])[0])
    assert not brain.answer_gap_questions({**typed,"matrix":[row,row]}, {}, [subject])
    assert not brain.answer_gap_questions(typed,{},[{**subject,"name":"unregistered private name"}])
    assert not brain.answer_gap_questions(typed,{"focus_mismatch":True},[subject])

def test_related_question_identity_survives_same_name():
    brain=KnowledgeDepthEngine()
    a=brain.related_entity_questions({"name":"Fixture","entity_id":"qa:a"})
    b=brain.related_entity_questions({"name":"Fixture","entity_id":"qa:b"})
    assert all(row["entity_id"]=="qa:a" for row in a)
    assert not set(map(task_identity,a)) & set(map(task_identity,b))


def test_invalid_second_feedback_task_prevents_all_writes(tmp_path, monkeypatch):
    from unittest.mock import Mock
    orch=IntelligenceOrchestrator(tmp_path)
    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    monkeypatch.setattr(orch.memory,"_shared",Mock())
    monkeypatch.setattr(orch.memory,"remember_task",Mock())
    monkeypatch.setattr(orch.research,"answer_gap_questions",lambda *a:[{},{}])
    safe={"task_id":"qa:one","review_only":True,"execution_authorized":False,
          "source_read_authorized":False,"publication_authorized":False,
          "curator_approved_for_publication":False}
    import pytest
    for invalid in ({**safe,"task_id":"qa:two","execution_authorized":True},dict(safe)):
        monkeypatch.setattr(orch.research,"plan",lambda *a,**k:[safe,invalid])
        with pytest.raises(ValueError):
            orch.answer_feedback({}, {}, [], retain=True)
        orch.memory.remember_task.assert_not_called()


def test_clean_foundation_missing_historical_receipts_are_not_facts(tmp_path, monkeypatch):
    import historical_province_references as historical
    import national_heritage_designations as heritage
    import national_treasure_references as treasure
    import pytest
    import json

    # Each reader uses a separate temporary checkout, with no old data.
    warehouse=tmp_path/"data"/"warehouse"
    warehouse.mkdir(parents=True)
    readers=[
        (historical, historical.preserved_factual_receipts,
         "historical_public_fact_receipts.json", historical.factual_research_leads),
        (heritage, heritage._load,
         "national_heritage_designation_receipts.json", heritage.reference_leads),
        (treasure, treasure._load,
         "national_treasure_factual_receipts.json", treasure.reference_leads),
    ]
    def clear(reader):
        if hasattr(reader,"cache_clear"):
            reader.cache_clear()
    try:
        for module,reader,name,leads in readers:
            monkeypatch.setattr(module,"__file__",str(tmp_path/(module.__name__+".py")))
            clear(reader)
            assert reader()["records"]==[]
            assert reader()["publication_authorized"] is False
            assert leads("adm:46","HISTORY")==[]
            path=warehouse/name
            path.write_text("not-json",encoding="utf8")
            clear(reader)
            with pytest.raises(json.JSONDecodeError):
                reader()
            path.write_text(json.dumps({"records":[],"publication_authorized":True,
                                       "full_text_saved":0,"conflicts":[]}),encoding="utf8")
            clear(reader)
            with pytest.raises(ValueError):
                reader()
            path.unlink()
            clear(reader)
        assert heritage.coverage_report()["designation_receipts"]==0
        assert treasure.coverage_report()["treasure_receipts"]==0
    finally:
        for _,reader,_,_ in readers:
            clear(reader)


def test_clean_checkout_research_plan_without_archived_receipts():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    for name in ("historical_public_fact_receipts.json",
                 "national_heritage_designation_receipts.json",
                 "national_treasure_factual_receipts.json"):
        assert not (root/"data"/"warehouse"/name).exists()
    subject,_=fixture()
    brain=ResearchBrain()
    questions=brain.answer_gap_questions(
        {"action":"LOOKUP","matrix":[{"entity_id":subject["entity_id"],
                                      "topic_id":"topic:09","state":"MISSING"}]},
        {},[subject])
    assert len(questions)==1
    tasks=brain.plan(questions,max_tasks=1)
    assert len(tasks)==1
    for key in ("official_historical_fact_receipts",
                "national_heritage_designation_receipts",
                "national_treasure_custody_receipts"):
        assert not tasks[0].get(key)
    assert tasks[0]["execution_authorized"] is False
    assert tasks[0]["source_read_authorized"] is False
    assert tasks[0]["publication_authorized"] is False


def test_specialist_review_recovers_after_feedback_failure_without_opening_data_gate(tmp_path):
    from copy import deepcopy
    from unittest.mock import Mock
    subject,payload=fixture()
    original=deepcopy(payload)
    orch=IntelligenceOrchestrator(tmp_path)
    gateway=Mock()
    # Normal request path, with no model or live collector available.
    with offline(), patch.dict("os.environ",{"VERCEL_ENV":"qa",
                    "HDVIA_BETA3_COGNITION_PREVIEW":"0",
                    "HDVIA_AUTOMATION_STOP":"1"}):
        with patch.object(orch.research,"answer_gap_questions",side_effect=RuntimeError("synthetic interruption")):
            initial=orch.begin_user_request("Lịch sử Mỹ Sơn",[subject],primary_intent="HISTORY",intents=[])
            first=orch.finalize_user_answer(initial,"Lịch sử Mỹ Sơn","HISTORY",[],[subject],payload,gateway=gateway)
        assert first["cognitive_control"]["research_feedback"]["state"]=="HOLD_FEEDBACK_UNAVAILABLE"
        assert first["cognitive_control"]["status"]=="NEEDS_REVIEW"
        retry=orch.begin_user_request("Lịch sử Mỹ Sơn",[subject],primary_intent="HISTORY",intents=[])
        second=orch.finalize_user_answer(retry,"Lịch sử Mỹ Sơn","HISTORY",[],[subject],payload,gateway=gateway,retain_feedback=True)
    receipt=second["cognitive_control"]["research_feedback"]
    assert receipt["candidate_count"]==1
    assert receipt["state"]=="HOLD_ISOLATED_FEEDBACK_REQUIRED"
    assert receipt["retained_count"]==0 and receipt["external_calls"]==0
    assert not receipt["execution_authorized"] and not receipt["publication_authorized"]
    assert second["language_review"]["state"]=="LOCAL_PROFILE_PRESENT"
    assert payload==original and not orch.memory.data["tasks"]
    gateway.ask_cognitive.assert_not_called()


def test_empty_shared_topic_keeps_exact_scope_for_held_research(tmp_path,monkeypatch):
    import knowledge_cognition as kc
    import conversation_engine as ce
    from cognitive_evidence_bridge import typed_review
    subject,_=fixture()
    query="Lịch sử Mỹ Sơn"
    monkeypatch.setattr(kc,"_typed_index",lambda:(set(),{}))
    monkeypatch.setattr(kc,"shared_knowledge_authority",lambda:True)
    monkeypatch.setattr(ce,"shared_knowledge_authority",lambda:True)
    orch=IntelligenceOrchestrator(tmp_path)
    with offline():
        engine=ce.ConversationIntelligenceEngine()
        answer=engine._published_cognition_answer(query,"HISTORY",[],[subject])
        assert answer["data_status"]=="UNKNOWN" and not answer["knowledge_evidence"]
        typed=typed_review(answer)
        assert typed["matrix"]==[{"entity_id":"dst:my-son","topic_id":"topic:09","state":"MISSING"}]
        result=orch.finalize_user_answer({},query,"HISTORY",[],[subject],answer)
        feedback=result["cognitive_control"]["research_feedback"]
        assert feedback["candidate_count"]==1 and feedback["state"]=="REVIEW_PLAN_ONLY"
        assert feedback["retained_count"]==0 and feedback["external_calls"]==0
        assert not feedback["execution_authorized"]
        # The narrow path must not accept operational, causal or temporal
        # qualifiers as a whole-topic gap.
        for q,primary in (("Lịch sử Mỹ Sơn năm 1900","HISTORY"),
                          ("Vì sao Mỹ Sơn có giá trị lịch sử","HISTORY"),
                          ("Thời tiết Mỹ Sơn","WEATHER")):
            plan=kc.plan_query(q,recognize(q),primary)
            assert not plan or not plan.get("shared_exact_gap_scope")
        monkeypatch.setattr(kc,"shared_knowledge_authority",lambda:False)
        assert not kc.plan_query(query,recognize(query),"HISTORY")
    assert not orch.memory.data["tasks"]


def test_shared_qualified_history_retains_year_without_claiming_completion(monkeypatch):
    import knowledge_cognition as kc
    import conversation_engine as ce
    subject,_=fixture()
    monkeypatch.setattr(kc,"_typed_index",lambda:(set(),{}))
    monkeypatch.setattr(kc,"shared_knowledge_authority",lambda:True)
    monkeypatch.setattr(ce,"shared_knowledge_authority",lambda:True)
    with offline():
        engine=ce.ConversationIntelligenceEngine()
        query="Lịch sử Mỹ Sơn năm 1900"
        plan=kc.plan_query(query,recognize(query),"HISTORY")
        assert plan["shared_qualified_gap_scope"] and not plan["shared_exact_gap_scope"]
        result=engine._published_cognition_answer(query,"HISTORY",[],[subject])
        assert result["data_status"]=="UNKNOWN" and not result["knowledge_evidence"]
        assert result["cognition"]["requested_year"]=="1900"
        assert not result["cognition"]["complete"]
        assert "1900" in result["answer"] and "Mỹ Sơn" in result["answer"]
        assert [(x["entity_id"],x["topic_id"]) for x in result["cognition"]["coverage"]]==[("dst:my-son","topic:09")]
        food_query="Đặc sản và nguồn gốc món ăn ở Hội An"
        food=kc.plan_query(food_query,recognize(food_query),"FOOD")
        assert food and {"topic:26","topic:26/origin"}<=set(food["topics"])


def test_source_intake_planner_and_collector_share_routing():
    from source_intake_contract import route_candidates
    from source_research_engine import SourceResearchEngine
    task, = ResearchBrain().plan([{"entity_id":"dst:hoi-an","entity":"Hội An",
                                    "domain":"HISTORY","question":"Lịch sử Hội An"}])
    collector = SourceResearchEngine()
    advice = task["source_intake_advice"]
    ordered, _ = route_candidates(task, can_collect=collector.connector_manager.can_collect)
    assert advice["release"] == "1.0.0"
    assert advice["ordinary_connector_candidates"] == ordered
    assert advice["scope"]["entity_id"] == "dst:hoi-an"
    assert advice["reference_candidate_total"] > 0
    assert not advice["execution_authorized"] and not advice["publication_authorized"]
    assert not advice["claim_verified"] and advice["external_calls"] == 0
    assert "vn_state_archives" not in ordered
    from source_independence_engine import SourceIndependenceEngine
    family = SourceIndependenceEngine().family
    fallback, _ = route_candidates(task, can_collect=lambda s: family(s) != "wikimedia"
                                   and collector.connector_manager.can_collect(s))
    assert all(family(s) != "wikimedia" for s in fallback)
    assert set(fallback) <= set(ordered)


def test_source_intake_respects_review_lane_and_exact_scope():
    from source_intake_contract import route_candidates
    from research_brain import refresh_research_advisory
    base = {"entity_id":"dst:my-son","entity":"Mỹ Sơn","domain":"HISTORY",
            "question":"Lịch sử Mỹ Sơn","review_only":True,"execution_authorized":False,
            "source_read_authorized":False}
    task, = ResearchBrain().plan([{**base,"required_claim_scopes":[
        {"entity_id":"dst:my-son","topic_id":"topic:09"}]}])
    advice = task["source_intake_advice"]
    assert advice["lane"] == "SPECIALIZED_EXISTING_CONTRACT"
    assert advice["state"] == "HELD" and not advice["ordinary_connector_candidates"]
    assert advice["scope"]["required_claim_scopes"] == task["required_claim_scopes"]
    refreshed = refresh_research_advisory({**task,"source_intake_advice":{"execution_authorized":True}})
    assert refreshed["execution_authorized"] is False
    assert refreshed["source_intake_advice"]["execution_authorized"] is False
    for bad in (None, [], ["not_registered"], "wikipedia", [1]):
        ordered, _ = route_candidates({**base,"review_source_allowlist":bad},can_collect=lambda s:True)
        assert not ordered


def test_reference_review_queue_prioritizes_exact_independent_catalogues(tmp_path):
    from memory_brain import MemoryBrain
    from source_intake_contract import scoped_review_candidates
    task = {"entity_id":"dst:hoi-an","entity":"Hội An","domain":"HISTORY",
            "question":"Lịch sử Hội An", "alternative_reference_plan":{
                "scoped_candidates":[{"url":"https://untrusted.example.org/private"}]}}
    scoped = scoped_review_candidates(task)
    assert any("hoianheritage.net" in r["locator"] for r in scoped)
    assert not any("untrusted.example.org" in r["locator"] for r in scoped)
    with offline():
        memory = MemoryBrain(tmp_path)
        result = memory.source_review_queue([task], limit=1)
        first = result["rows"][0]
        assert first["exact_catalogue_scope_hint"] is True
        assert first["reference_id"] in {r["reference_id"] for r in scoped}
        assert first["read_authorized"] is False and first["publication_authorized"] is False
        next_page = memory.source_review_queue([task], limit=1,
                    exclude_ids=[first["reference_id"]])
        assert next_page["rows"][0]["reference_id"] != first["reference_id"]
        assert result["additional_external_calls"] == 0
        unrelated = memory.source_review_queue(
            [{**task,"entity_id":"dst:ha-noi","entity":"Hà Nội"}],limit=500)
        assert first["reference_id"] not in {r["reference_id"] for r in unrelated["rows"]
                                             if r["exact_catalogue_scope_hint"]}


def test_review_order_preserves_family_diversity_before_reuse():
    from source_intake_contract import order_reference_reviews
    rows = {
        "a":{"registry_hints":["vn_state_archives"]},
        "b":{"registry_hints":["vn_vietphap_archives"]},
        "c":{"registry_hints":["vn_national_history_museum"]},
        "d":{"registry_hints":["wikidata"]},
    }
    reviews = {"d":{"classification":"OPEN_DATA_IMPORT_CANDIDATE"}}
    ordered = order_reference_reviews(rows, list(rows), wanted=rows, reviews=reviews)
    assert ordered == ["a","c","b","d"]


def test_qualified_research_scope_survives_plan_feedback_and_durable_identity(tmp_path):
    import pytest
    from research_brain import claim_qualifiers, refresh_research_advisory
    from adaptive_research_engine import AdaptiveResearchEngine
    from research_completion_ledger import ResearchCompletionLedger
    from autonomous_learning_memory import AutonomousLearningMemory
    from research_task_admission import confirmed_followups
    from knowledge_ledger import LedgerUnavailable
    from evidence_engine import EvidenceEngine
    from scoped_article_research import collect
    from memory_brain import MemoryBrain

    base={"entity_id":"dst:my-son","entity":"Mỹ Sơn","domain":"HISTORY",
          "topic_id":"topic:09","question":"Synthetic qualified fixture"}
    qualified={**base,"event_year":1900,"scope":"Synthetic scope","claim_slot":"qa_period"}
    other={**qualified,"event_year":1901}
    with offline():
        task, alternate=ResearchBrain().plan([qualified,other])
        assert task["task_id"]!=alternate["task_id"]
        assert claim_qualifiers(task)==claim_qualifiers(qualified)
        assert task["publication_policy"]=="REVIEW_REQUIRED"
        assert task["source_intake_advice"]["claim_qualifiers"]==claim_qualifiers(task)
        assert claim_qualifiers(refresh_research_advisory(task))==claim_qualifiers(task)
        children=AdaptiveResearchEngine().followups(task,{"status":"UNVERIFIED"})
        assert children
        planned=ResearchBrain().plan(children)
        assert all(claim_qualifiers(c)==claim_qualifiers(task) and c["review_only"]
                   and not c["execution_authorized"] and not c["source_read_authorized"]
                   for c in planned)
        assert confirmed_followups(planned,planned)==planned
        with pytest.raises(LedgerUnavailable):
            confirmed_followups(planned,[{**planned[0],"event_year":1901},*planned[1:]])
        completion=ResearchCompletionLedger(tmp_path)
        learning=AutonomousLearningMemory(tmp_path)
        decision={"decision":"DONE"}
        assert completion._completion_id(task)!=completion._completion_id(alternate)
        assert learning._memory_id(task,decision)!=learning._memory_id(alternate,decision)
        completion.mark(task,decision)
        assert completion.get(task) is not None and completion.get(alternate) is None
        assert learning.remember(task,decision,{})["claim_qualifiers"]==claim_qualifiers(task)
        memory=MemoryBrain(tmp_path)
        memory.remember_tasks([task])
        with pytest.raises(ValueError):
            memory.remember_tasks([{**task,"event_year":1901}])
        observation={**base,"source":"wikipedia","value":"Synthetic"}
        eligible,rejected=EvidenceEngine.partition_task_observations(task,[observation,
            {**observation,**claim_qualifiers(alternate)},
            {**observation,**claim_qualifiers(task)}])
        assert len(eligible)==1 and len(rejected)==2
        def forbidden(*a,**kw):
            raise AssertionError("No network for unsupported qualified article")
        result=collect({**task,"required_claim_scopes":[{"entity_id":base["entity_id"],
                        "topic_id":base["topic_id"]}]},provider_factory=forbidden)
        assert not result["sources"] and not result["observations"]


def test_actual_ordinary_collection_uses_shared_route_and_no_invented_qualifiers():
    from source_research_engine import SourceResearchEngine
    from source_intake_contract import route_candidates
    from source_independence_engine import SourceIndependenceEngine
    source=SourceResearchEngine()
    task={"entity_id":"dst:hoi-an","entity":"Hội An","domain":"TOURISM",
          "question":"Synthetic fixture","review_lane":True,
          "review_source_allowlist":["wikipedia","openstreetmap"],
          "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
    ordered,_=route_candidates(task,can_collect=source.connector_manager.can_collect)
    assert {"wikipedia","openstreetmap"}<=set(ordered)
    calls=[]
    def fixture(key,*a):
        calls.append(key)
        if key=="wikipedia":
            return {"ok":False,"status_code":429}
        return {"ok":True,"data":[]}
    with offline(),patch.object(source,"_call",side_effect=fixture):
        result=source.collect(task,limit=2)
        assert set(calls)=={"wikipedia","openstreetmap"}
        assert result["source_selection"]["eligible_sources"]==ordered
        assert result["blocked_source_families"]==["wikimedia"]
        assert SourceIndependenceEngine().family("openstreetmap")!="wikimedia"
        calls.clear()
        held=source.collect({**task,"event_year":1900})
        assert not calls and not held["observations"]
        assert held["reference_review"]["status"]=="HOLD_QUALIFIED_SOURCE_ADAPTER"
