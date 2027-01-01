"""Four strengthened functions reuse existing owners, no real knowledge or paid calls."""
import os
from unittest.mock import patch
import pytest
from cognitive_control import attach, metacognitive_state
from hdvia_automation_control import Ledger, task_inputs, execute, validate_resource_budget
from test_hdvia_automation_control import inputs
from hdvia_evolution_control import plan, compare_technology_trial
from vercel_process_routing import routing_report

def test_metacognition_runs_on_existing_answer_path():
    result = {"answer": "Thiếu dữ liệu", "data_status": "UNKNOWN"}
    audit = attach({}, "Thông tin lịch sử", "HISTORY", [], [], result)["cognitive_control"]
    state = audit["metacognition"]
    assert state["state"] == "EVIDENCE_GAP"
    assert "history" in state["missing_dimensions"]
    assert not state["truth_verified"] and not state["execution_authorized"]
    assert result == {"answer": "Thiếu dữ liệu", "data_status": "UNKNOWN"}

def test_metacognition_never_converts_coverage_to_truth():
    base = {"status": "COVERAGE_PRESENT", "requested": ["history"], "coverage_unknown": []}
    assert metacognitive_state(base)["state"] == "COVERAGE_PRESENT_UNVERIFIED"
    assert metacognitive_state({**base, "missing_subject_count": 1})["state"] == "SCOPE_UNCERTAIN"
    assert metacognitive_state({**base, "typed_review": {"conflict_count": 1}})["state"] == "CONFLICT"

@pytest.mark.parametrize("parallel", [False, True])
def test_resource_stop_during_work_preserves_uncommitted_checkpoint(tmp_path, parallel):
    ledger = Ledger(tmp_path / "control.sqlite")
    try:
        ledger.seed(task_inputs(*inputs(2)))
        def stop_after_start(*args):
            result = execute(*args)
            os.environ["HDVIA_AUTOMATION_STOP"] = "1"
            return result
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0"}):
            with patch("hdvia_automation_control.execute", side_effect=stop_after_start):
                report = (ledger.parallel_cycle(max_starts=1, workers=1) if parallel
                          else ledger.cycle(max_starts=1))
            assert report["starts"] == 1 and report["checkpoint_delta"] == 0
            assert ledger.claim(100) is None
        assert ledger.stats()["checkpointed"] == 0
    finally:
        ledger.close()

@pytest.mark.parametrize("seconds", [float("nan"), float("inf"), True, 0, 121])
def test_invalid_resource_budgets(seconds):
    with pytest.raises(ValueError):
        validate_resource_budget(1, seconds)

def trial():
    baseline = {"sha": "a"*40, "suite_digest": "c"*64, "cases": 20,
                "passed": 18, "critical_failures": 0, "p95_ms": 100, "cost_microusd": 50}
    return {"baseline": baseline, "candidate": {**baseline, "sha": "b"*40, "passed": 19}}

def test_technology_comparison_only_recommends_review():
    pair = trial()
    result = plan("a"*40, technology_trial=pair)["technology_adaptation"]
    assert result["state"] == "INDEPENDENT_REVIEW_REQUIRED"
    assert not result["observations_verified"] and not result["integration_authorized"]
    pair["candidate"]["critical_failures"] = 1
    assert compare_technology_trial("a"*40, pair)["state"] == "HOLD_REGRESSION"
    pair["candidate"]["suite_digest"] = "d"*64
    with pytest.raises(ValueError):
        compare_technology_trial("a"*40, pair)

def test_supervision_does_not_confuse_local_tick_with_independent_monitor():
    env = {"VERCEL_ENV": "production", "HDVIA_NATIVE_CRON_ENABLED": "1", "CRON_SECRET": "x"*32}
    receipt = {"state": "RECEIPT_PRESENT", "latest": {"slot": 10, "status":"WEATHER_COMPLETED", "weather_count":1, "weather_failed":0}}
    result = routing_report({**env, "HDVIA_AUTOMATION_STOP": "0"}, receipt, clock=lambda:3000)
    review = result["supervision"]
    assert len(review["held_processes"]) == 7
    assert len(review["partial_processes"]) == 5
    assert len(review["plan_only_processes"]) == 2
    assert len(review["unobserved_processes"]) == 14
    assert review["accepted_process_count"] == 0
    assert not review["independent_monitor_verified"] and not review["clearance_authorized"]
    paused = routing_report(env, receipt, clock=lambda:3000)["supervision"]
    assert set(paused["held_processes"]) == set(review["held_processes"] + review["partial_processes"])
    assert not paused["partial_processes"] and paused["accepted_process_count"] == 0


def test_ten_technology_groups_preserve_ownership_and_hold_unverified_trials():
    from pathlib import Path
    from hdvia_process_registry import validate_technology_inventory,PROCESS_IDS,BRAIN_OWNERS,SUPPORT_OWNERS
    rows=validate_technology_inventory(Path(__file__).resolve().parents[1])
    assert [g["id"] for g in rows]==[f"{i:02}" for i in range(1,11)]
    owners=BRAIN_OWNERS|SUPPORT_OWNERS
    assert all(g["owner_file"]==owners[g["responsibility"]] and set(g["process_ids"])<=set(PROCESS_IDS)
               and g["pending_technology_trials"] and g["acceptance"]=="NOT_VERIFIED" for g in rows)
    assert all(not g[k] for g in rows for k in ("execution_authorized","data_acquisition_authorized",
        "provider_activation_authorized","integration_authorized","release_authorized"))
    review=plan("a"*40)["technology_review"]
    assert review==rows
    review[0]["process_ids"].clear()
    assert plan("a"*40)["technology_review"]==rows
    with pytest.raises(ValueError,match="Missing technology component"):
        validate_technology_inventory(Path("/nonexistent-qa-technology-fixture"))


def test_ordered_speech_drafts_preserve_paragraphs_without_audio():
    from guide_structure import speech_segment_drafts
    from xml.etree.ElementTree import fromstring
    paragraphs=[" ".join(["QA"]*15),"Mẫu & A"," ".join(["B"]*15)]
    result=speech_segment_drafts(paragraphs,max_units=20)
    assert len(result["segments"])==2
    assert [p.text for s in result["segments"] for p in fromstring(s["ssml"])]==paragraphs
    assert result==speech_segment_drafts(paragraphs,max_units=20)
    assert not result["audio_generated"] and not result["playback_authorized"]
    assert not result["streaming_verified"]
    with pytest.raises(ValueError):
        speech_segment_drafts([" ".join(["QA"]*21)],max_units=20)


def test_cognitive_stage_metrics_exclude_private_content():
    audit=attach({},"Private synthetic query","HISTORY",[],[],
                 {"answer":"Synthetic output","data_status":"UNKNOWN"})["cognitive_control"]
    metrics=audit["local_stage_metrics"]
    assert set(metrics["stages"])=={"scope_review","evidence_review","decision_review","advisory_review","research_feedback"}
    assert all(type(x) is int and x>=0 for x in metrics["stages"].values())
    assert "Private" not in str(metrics) and not metrics["external_export"]


def test_local_interoperability_is_read_only_and_reuses_process_registry():
    from hdvia_evolution_control import local_interoperability_review
    from hdvia_process_registry import owner_for
    base={"jsonrpc":"2.0","id":1,"method":"tasks/get","params":{"id":"27"}}
    response=local_interoperability_review(base,sha="a"*40)
    assert response["result"]["owner"]==owner_for("27")
    assert response["result"]["acceptance"]=="NOT_VERIFIED"
    assert not response["result"]["execution_authorized"]
    assert local_interoperability_review({**base,"method":"tools/list","params":{}},sha="a"*40)["result"]=={"tools":[]}
    for method in ("tools/call","message/send","tasks/cancel"):
        assert local_interoperability_review({**base,"method":method},sha="a"*40)["error"]["code"]==-32601
    assert local_interoperability_review({**base,"params":{"id":"99"}},sha="a"*40)["error"]["code"]==-32602


def test_all_ten_offline_entrypoints_are_linked_to_governance():
    from pathlib import Path
    from hdvia_process_registry import validate_technology_entrypoints, technology_inventory
    assert validate_technology_entrypoints(Path(__file__).resolve().parents[1])
    rows=technology_inventory()
    review=plan("a"*40)["technology_next_review"]
    assert len(rows)==len(review["groups"])==10
    for row, task in zip(rows,review["groups"]):
        assert task["id"]==row["id"]
        assert task["entrypoint_count"]==len(row["offline_entrypoints"])>0
        assert task["pending_trials"]==row["pending_technology_trials"]
        assert task["acceptance"]=="NOT_VERIFIED"
    assert not review["data_acquisition_authorized"]
    assert not review["external_calls_authorized"]


def test_spoken_narrative_connects_to_offline_speech_preparation():
    from knowledge_cognition import build_guide_narrative
    sections=[{"entity_id":"qa:subject","subject":"Điểm mẫu","facet":"topic:09",
               "label":"Lịch sử","facts":[{"source":"HDVIA Verified Knowledge Warehouse",
                   "source_urls":["https://example.invalid/qa"],"value":"Dữ kiện giả lập.",
                   "claim_ids":["qa:claim"],"event_year":None}]}]
    lines,report=build_guide_narrative({"guide_mode":"ON_SITE"},sections)
    prep=report["speech_preparation"]
    assert prep["segment_count"]>0 and not prep["audio_generated"]
    assert not prep["playback_authorized"] and "ssml" not in prep
    _,article=build_guide_narrative({"guide_format":"ARTICLE"},sections)
    assert "speech_preparation" not in article


def test_feedback_receives_final_hybrid_order_before_handoff(monkeypatch):
    from cognitive_control import attach
    from unittest.mock import Mock
    gateway=Mock()
    gateway.ask_cognitive.return_value={"ok":True,"attempted":True,
        "text":'{"order":["culture","history"],"clarify":false}'}
    for k,v in {"VERCEL_ENV":"preview","HDVIA_COGNITIVE_PREVIEW":"1",
                "HDVIA_COGNITIVE_BUDGET_APPROVED":"1",
                "HDVIA_COGNITIVE_PROVIDER":"qa-fixture"}.items():
        monkeypatch.setenv(k,v)
    def feedback(typed,audit,entities):
        assert audit["problem_structure"]["planning_mode"]=="BOUNDED_HYBRID_REVIEW"
        assert audit["problem_structure"]["review_order"]==["culture","history"]
        assert not audit["problem_structure"]["execution_authorized"]
        return {"state":"REVIEW_PLAN_ONLY","execution_authorized":False}
    audit=attach({},"Synthetic request","HISTORY",["CULTURE"],[],
                 {"answer":"Synthetic response","data_status":"UNKNOWN"},
                 gateway=gateway,feedback=feedback)["cognitive_control"]
    assert audit["research_feedback"]["state"]=="REVIEW_PLAN_ONLY"


def test_research_feedback_priority_keeps_exact_scope_and_negative_grants(monkeypatch):
    from research_brain import ResearchBrain
    import knowledge_recognition
    entities=[{"entity_id":f"qa:{i}","name":f"Điểm mẫu {i}"} for i in range(7)]
    index={False:{knowledge_recognition.normalize(e["name"]):{
        e["entity_id"]:{**e,"recognition_status":"CATALOG","entity_type":"DESTINATION"}}
        for e in entities}}
    monkeypatch.setattr(knowledge_recognition,"build_index",lambda:(index,None))
    matrix=[{"entity_id":e["entity_id"],"topic_id":"topic:09","state":"MISSING"}
            for e in entities[:6]]
    matrix.append({"entity_id":entities[6]["entity_id"],"topic_id":"topic:18","state":"MISSING"})
    typed={"action":"LOOKUP","matrix":matrix}
    audit={"problem_structure":{"planning_mode":"BOUNDED_HYBRID_REVIEW",
                                "review_order":["culture","history"]}}
    rows=ResearchBrain().answer_gap_questions(typed,audit,entities)
    assert len(rows)==6 and rows[0]["entity_id"]=="qa:6"
    assert rows[0]["topic_id"]=="topic:18"
    assert all(r["review_only"] and not r["execution_authorized"]
               and not r["source_read_authorized"] and not r["publication_authorized"] for r in rows)
    assert len(typed["matrix"])==7 and typed["matrix"][0]["entity_id"]=="qa:0"


def test_request_handoff_receipt_does_not_claim_background_execution(tmp_path):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from hdvia_process_registry import BRAIN_HANDOFFS
    orch=IntelligenceOrchestrator(tmp_path)
    cns=orch.begin_user_request("QA",[],primary_intent="HISTORY",intents=[])
    result=orch.finalize_user_answer(cns,"QA","HISTORY",[],[],
                                   {"answer":"Synthetic response","data_status":"UNKNOWN"})
    receipt=result["handoff_review"]
    assert len(receipt["contracts"])==len(BRAIN_HANDOFFS)==11
    observed={(r["from"],r["to"]):r["observation"] for r in receipt["contracts"]}
    assert observed["synthesis","evaluation"]=="REQUEST_REVIEW_OBSERVED"
    assert observed["evaluation","research"]=="FEEDBACK_REVIEW_OBSERVED"
    assert observed["research","verification"]=="NOT_OBSERVED_IN_REQUEST"
    assert all(r["acceptance"]=="NOT_VERIFIED" for r in receipt["contracts"])
    assert not receipt["runtime_verified"] and not receipt["execution_authorized"]


def test_request_evaluation_routes_editorial_and_evidence_to_existing_evolution_owner(tmp_path):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from selfqa_feedback_loop import offline
    from copy import deepcopy
    orch=IntelligenceOrchestrator(tmp_path)
    result={"answer":"Synthetic private draft","data_status":"UNKNOWN"}
    before=deepcopy(result)
    with offline():
        cns=orch.begin_user_request("Thuyết minh và lịch sử",[],
                                    primary_intent="GUIDE_SCRIPT",intents=["HISTORY"])
        final=orch.finalize_user_answer(cns,"Thuyết minh và lịch sử","GUIDE_SCRIPT",
                                        ["HISTORY"],[],result)
    review=final["improvement_review"]
    assert {t["route"] for t in review["tasks"]}=={
        "EDITORIAL_QUALITY_REVIEW","EVIDENCE_AND_SCOPE_REVIEW"}
    assert all(t["process_id"]=="27" and not t["execution_authorized"] for t in review["tasks"])
    assert not review["revision_bound"] and not review["persisted"]
    assert not review["data_acquisition_authorized"]
    assert "Synthetic private draft" not in str(review)
    assert result==before
    assert not orch.memory.data["tasks"]
    assert any(r["from"]=="evaluation" and r["to"]=="evolution"
               and r["observation"]=="IMPROVEMENT_REVIEW_OBSERVED"
               and r["acceptance"]=="NOT_VERIFIED" for r in final["handoff_review"]["contracts"])


def test_feedback_failure_reaches_recovery_owner_without_authorizing_repair(tmp_path):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from selfqa_feedback_loop import offline
    orch=IntelligenceOrchestrator(tmp_path)
    with offline(), patch.object(orch,"answer_feedback",side_effect=RuntimeError("synthetic")):
        result=orch.finalize_user_answer({},"Lịch sử","HISTORY",[],[],
                                        {"answer":"Fixture","data_status":"UNKNOWN"})
    review=result["improvement_review"]
    assert review["tasks"][0]["route"]=="ANSWER_EXECUTION_REPAIR"
    assert review["tasks"][0]["process_id"]=="28"
    assert not review["execution_authorized"] and not review["release_authorized"]
    assert review["quality_gaps_closed"]==0


def test_duration_budget_prioritizes_requested_facets_and_keeps_narrative_order():
    from knowledge_cognition import build_guide_narrative, GUIDE_UNITS_PER_MINUTE
    from copy import deepcopy
    def fact(key,value):
        return {"source":"HDVIA Verified Knowledge Warehouse","source_urls":["https://example.invalid/qa"],
                "value":value,"claim_ids":[key],"event_year":None}
    sections=[
        {"entity_id":"qa:a","subject":"Điểm mẫu","facet":"topic:09","label":"Lịch sử",
         "facts":[fact("qa:history-1","Dữ kiện lịch sử mẫu."),
                  fact("qa:history-2","Chi tiết mở rộng "+" ".join(["mẫu"]*85)+"."),
                  fact("qa:history-3","Chi tiết khác "+" ".join(["mẫu"]*60)+".")]},
        {"entity_id":"qa:a","subject":"Điểm mẫu","facet":"topic:18","label":"Văn hóa",
         "facts":[fact("qa:culture","Dữ kiện văn hóa mẫu.")]}]
    original=deepcopy(sections)
    lines,report=build_guide_narrative({"guide_mode":"ON_SITE","duration_minutes":1},sections)
    assert report["duration_selection_policy"]=="FACET_COVERAGE_FIRST"
    assert report["spoken_facets"]==2 and report["supported_facets"]==2
    assert report["spoken_units"]<=GUIDE_UNITS_PER_MINUTE
    ids=[x["claim_ids"][0] for x in report["rendered_claims"]]
    assert ids[0]=="qa:history-1" and ids[-1]=="qa:culture"
    assert report["omitted_for_duration"]>=1
    assert "Dữ kiện văn hóa mẫu." in "\n".join(lines)
    assert sections==original and not report["accepted"]
    _,unlimited=build_guide_narrative({"guide_mode":"ON_SITE"},sections)
    assert unlimited["fact_count"]==4 and unlimited["spoken_facets"]==2


def test_guide_request_scope_agrees_between_planning_rendering_and_review():
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query, build_guide_narrative
    from guide_structure import guide_delivery_review, guide_request_profile
    q="Thuyết minh tại điểm Mỹ Sơn bằng tiếng Anh 5 phút"
    plan=plan_query(q,recognize(q),"GUIDE_SCRIPT")
    assert plan["duration_minutes"]==5
    assert plan["guide_delivery_request"]==guide_request_profile(q)
    sections=[{"entity_id":"qa:a","subject":"Điểm mẫu","facet":"topic:09",
        "label":"Lịch sử","facts":[{"source":"HDVIA Verified Knowledge Warehouse",
        "source_urls":["https://example.invalid/qa"],"claim_ids":["qa:1"],
        "value":"Dữ kiện giả lập.","event_year":None}]}]
    lines,report=build_guide_narrative(plan,sections)
    assert report["output_language_state"]=="HOLD_TRANSLATION_REVIEW"
    assert "speech_preparation" not in report
    assert any("chưa có bản dịch" in line for line in lines)
    audit=guide_delivery_review(q,["script"],{"cognition":{
        "guide_quality":report,"duration_minutes":5}})
    assert "OUTPUT_LANGUAGE_NOT_VERIFIED" in audit["gaps"]
    assert not audit["truth_verified"]
    for q in ("Thuyết minh Mỹ Sơn 5-10 phút","Thuyết minh Mỹ Sơn 5 phút và 10 phút",
              "Thuyết minh Mỹ Sơn 0 phút"):
        profile=guide_request_profile(q)
        assert profile["duration_state"]=="REVIEW_REQUIRED"
        assert profile["duration_minutes"] is None
        assert "DURATION_SCOPE_REVIEW" in guide_delivery_review(q,["script"],{})["gaps"]
    assert guide_request_profile("Thuyet minh 120 phut")["duration_minutes"]==120


def test_guide_connectives_adapt_without_altering_reviewed_facts_or_repeating_year():
    from knowledge_cognition import build_guide_narrative
    from copy import deepcopy
    sections=[{"entity_id":"qa:subject","subject":"Điểm mẫu","facet":"topic:09",
        "label":"Lịch sử","facts":[{"source":"HDVIA Verified Knowledge Warehouse",
        "source_urls":["https://example.invalid/qa"],"claim_ids":["qa:year"],
        "value":"Năm 1900, sự kiện giả lập diễn ra.","event_year":1900}]},
        {"entity_id":"qa:subject","subject":"Điểm mẫu","facet":"topic:24",
        "label":"Giai thoại","facts":[{"source":"HDVIA Verified Knowledge Warehouse",
        "source_urls":["https://example.invalid/qa"],"claim_ids":["qa:legend"],
        "value":"Giai thoại mẫu.","event_year":None}]}]
    original=deepcopy(sections)
    student,s=build_guide_narrative({"guide_mode":"ON_SITE","guide_audience":"STUDENTS",
                                     "guide_style":"DISCOVERY"},sections)
    senior,r=build_guide_narrative({"guide_mode":"ON_SITE","guide_audience":"SENIOR"},sections)
    article,a=build_guide_narrative({"guide_format":"ARTICLE","guide_audience":"STUDENTS"},sections)
    assert "Điểm mẫu" in student[2] and "Điểm mẫu" in senior[2]
    assert student[2]!=senior[2]
    assert any("Các em thử tìm một chi tiết đáng nhớ về lịch sử" in x for x in student)
    assert any("Chúng ta cùng tìm hiểu từng nét về lịch sử" in x for x in senior)
    assert not any("Các em" in x for x in article)
    for lines,report in ((student,s),(senior,r),(article,a)):
        assert sum(x.count("1900") for x in lines)==1
        assert any("Năm 1900, sự kiện giả lập diễn ra." in x for x in lines)
        assert any("phân biệt với sự kiện lịch sử" in x for x in lines)
        assert not report["accepted"] and report["fact_count"]==2
    def source_trace(report):
        return [{k:v for k,v in row.items() if k not in {"answer_line_index","paragraph_sha256"}}
                for row in report["rendered_claims"]]
    assert source_trace(s)==source_trace(r)==source_trace(a)
    assert sections==original


def test_guide_render_review_matches_exact_selected_evidence_and_answer(monkeypatch):
    from knowledge_cognition import synthesize,plan_query
    from knowledge_recognition import recognize
    from guide_structure import guide_delivery_review
    from copy import deepcopy
    import knowledge_cognition as kc
    import knowledge_sync_engine as sync
    q="Thuyết minh ngắn gọn tại điểm Mỹ Sơn về lịch sử"
    plan=plan_query(q,recognize(q),"GUIDE_SCRIPT")
    assert plan["action"]=="GUIDE_SCRIPT"
    def collect(rows,value,facet):
        return ([{"slot":"qa","source":"HDVIA Verified Knowledge Warehouse",
                  "source_urls":["https://example.invalid/qa"],"claim_ids":["qa:"+facet],
                  "claim_revisions":[{"knowledge_id":"qa:"+facet,"revision":1}],
                  "value":"Dữ kiện giả lập "+facet+".","event_year":None}],[])
    monkeypatch.setattr(kc,"_typed_index",lambda:(set(),{}))
    monkeypatch.setattr(kc,"collect_facet",collect)
    monkeypatch.setattr(sync,"confirm_cognition_selection",lambda *a,**kw:True)
    result=synthesize(plan)
    audit=guide_delivery_review(q,["script"],result)
    assert audit["state"]=="DRAFT_STRUCTURE_PRESENT"
    assert not audit["truth_verified"]
    report=result["cognition"]["guide_quality"]
    trace=report["rendered_claims"][0]
    tampered=deepcopy(result)
    lines=tampered["answer"].split("\n")
    lines[trace["answer_line_index"]]+=" Thay đổi giả lập."
    tampered["answer"]="\n".join(lines)
    assert "RENDER_PARAGRAPH_MISMATCH" in guide_delivery_review(q,["script"],tampered)["gaps"]
    # Rehashing a changed paragraph does not make its content match the
    # selected source. The independent contract still detects drift.
    from hashlib import sha256
    rewritten=deepcopy(result)
    trace2=rewritten["cognition"]["guide_quality"]["rendered_claims"][0]
    changed=rewritten["answer"].split("\n")
    changed[trace2["answer_line_index"]]="Một nội dung giả lập khác."
    trace2["paragraph_sha256"]=sha256(changed[trace2["answer_line_index"]].encode("utf-8")).hexdigest()
    rewritten["answer"]="\n".join(changed)
    assert "RENDER_SOURCE_TEXT_MISMATCH" in guide_delivery_review(q,["script"],rewritten)["gaps"]
    wrong=deepcopy(result)
    wrong["knowledge_evidence"][0]["entity_id"]="qa:wrong"
    assert "RENDER_EVIDENCE_MISMATCH" in guide_delivery_review(q,["script"],wrong)["gaps"]
    absent=deepcopy(result)
    absent["cognition"]["guide_quality"]["rendered_claims"]=[]
    assert "RENDER_COUNT_MISMATCH" in guide_delivery_review(q,["script"],absent)["gaps"]

    # The independent QA path must reject the same delivered draft defects,
    # even when source evidence and the claimed coverage are unchanged.
    from self_qa_loop import evaluate_case
    def grade(query,payload):
        return evaluate_case(query,"GUIDE",{**payload,"intent":"GUIDE_SCRIPT",
            "places":[{"name":"Mỹ Sơn","entity_id":"dst:my-son"}]})
    clean=grade(q,result)
    assert "guide_delivery_contract" not in clean["failures"]
    assert clean["quality_feedback"]["guide_delivery"]["state"]=="DRAFT_STRUCTURE_PRESENT"
    for query,payload,gap in (
        (q,tampered,"RENDER_PARAGRAPH_MISMATCH"),
        (q,wrong,"RENDER_EVIDENCE_MISMATCH"),
        (q,absent,"RENDER_COUNT_MISMATCH"),
        (q+" bằng tiếng Anh","", "OUTPUT_LANGUAGE_NOT_VERIFIED"),
        (q+" trong 5 phút","", "DURATION_NOT_CONFIRMED"),
        ("Thuyết minh trên xe và tại điểm Mỹ Sơn về lịch sử","",
         "SEPARATE_COACH_AND_SITE_REQUIRED")):
        evaluated=grade(query,payload if isinstance(payload,dict) else result)
        assert not evaluated["ok"]
        assert "guide_delivery_contract" in evaluated["failures"]
        feedback=evaluated["quality_feedback"]
        assert gap in feedback["guide_delivery"]["gaps"]
        assert "EDITORIAL_QUALITY_REVIEW" in feedback["repair_routes"]
        assert not feedback["publication_authorized"]
        assert not feedback["guide_delivery"]["truth_verified"]


def test_guide_shared_profile_checks_audience_style_and_fractional_duration():
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query,build_guide_narrative
    from guide_structure import guide_request_profile,guide_delivery_review
    query="Thuyết minh trên xe về lịch sử Mỹ Sơn cho học sinh và khách lớn tuổi, 2,5 phút, tương tác và hài hước"
    profile=guide_request_profile(query)
    assert profile["audience_state"]=="REVIEW_REQUIRED"
    assert profile["style_state"]=="REVIEW_REQUIRED"
    assert profile["duration_state"]=="REVIEW_REQUIRED"
    plan=plan_query(query,recognize(query),"GUIDE_SCRIPT")
    assert plan["guide_delivery_request"]==profile
    assert plan["guide_audience"]=="GENERAL" and plan["guide_style"]=="STORY"
    sections=[{"entity_id":"qa:one","subject":"Điểm mẫu","facet":"topic:09",
               "label":"Lịch sử","facts":[{"source":"HDVIA Verified Knowledge Warehouse",
               "source_urls":["https://example.invalid/qa"],"value":"Dữ kiện giả lập.",
               "claim_ids":["qa:claim"],"event_year":None}]}]
    lines,report=build_guide_narrative(plan,sections)
    assert report["audience"]=="GENERAL"
    assert report["style"]=="STORY"
    assert any("nhóm khách chính" in x for x in lines)
    result={"answer":"\n".join(lines),"cognition":{"guide_quality":report}}
    audit=guide_delivery_review(query,["script"],result)
    assert {"AUDIENCE_SCOPE_REVIEW","STYLE_SCOPE_REVIEW","DURATION_SCOPE_REVIEW"}<=set(audit["gaps"])
    assert not audit["publication_authorized"]
    exact="Thuyết minh trên xe về lịch sử Mỹ Sơn cho học sinh, phong cách tương tác"
    mismatch=guide_delivery_review(exact,["script"],result)
    assert {"AUDIENCE_MISMATCH","STYLE_MISMATCH"}<=set(mismatch["gaps"])


def test_narrative_context_bridges_follow_rendered_topics_and_reflection_respects_budget():
    from knowledge_cognition import build_guide_narrative,GUIDE_UNITS_PER_MINUTE
    def section(facet,label,key,value):
        return {"entity_id":"qa:subject","subject":"Điểm mẫu","facet":facet,"label":label,
                "facts":[{"source":"HDVIA Verified Knowledge Warehouse","source_urls":["https://example.invalid/qa"],
                          "value":value,"claim_ids":[key],"event_year":None}]}
    history=section("topic:09","Lịch sử","qa:h","Dữ kiện lịch sử giả lập.")
    architecture=section("topic:27","Kiến trúc","qa:a","Dữ kiện kiến trúc giả lập.")
    culture=section("topic:18","Văn hóa","qa:c","Dữ kiện văn hóa giả lập.")
    plan={"guide_mode":"ON_SITE","guide_style":"DISCOVERY"}
    lines,report=build_guide_narrative(plan,[culture,architecture,history])
    answer="\n".join(lines)
    assert report["context_bridge_count"]==2 and report["reflection_prompt_included"]
    assert "Sau bối cảnh lịch sử" in answer and "Bên cạnh kiến trúc" in answer
    assert "Trong phần văn hóa vừa chia sẻ" in answer
    assert [r["claim_ids"][0] for r in report["rendered_claims"]]==["qa:h","qa:a","qa:c"]
    assert not report["accepted"]
    # If history cannot fit, it cannot be used as the preceding story topic.
    long_history=section("topic:09","Lịch sử","qa:long"," ".join(["mẫu"]*200))
    lines,short=build_guide_narrative({**plan,"duration_minutes":1},[long_history,architecture,culture])
    assert short["spoken_units"]<=GUIDE_UNITS_PER_MINUTE
    assert short["omitted_for_duration"]==1
    assert "Sau bối cảnh lịch sử" not in "\n".join(lines)
    assert short["context_bridge_count"]==1
    _,article=build_guide_narrative({**plan,"guide_format":"ARTICLE"},[history,architecture,culture])
    assert not article["reflection_prompt_included"] and article["context_bridge_count"]==0


def test_narrative_theme_is_bound_to_selected_facets_and_checked():
    from knowledge_cognition import synthesize,plan_query
    from knowledge_recognition import recognize
    from guide_structure import guide_delivery_review
    from copy import deepcopy
    from unittest.mock import patch
    q="Thuyết minh ngắn gọn tại điểm Mỹ Sơn về lịch sử và văn hóa"
    plan=plan_query(q,recognize(q),"GUIDE_SCRIPT")
    def collect(rows,value,facet):
        return ([{"slot":"qa","source":"HDVIA Verified Knowledge Warehouse",
                  "source_urls":["https://example.invalid/qa"],"claim_ids":["qa:"+facet],
                  "claim_revisions":[{"knowledge_id":"qa:"+facet,"revision":1}],
                  "value":"Dữ kiện giả lập "+facet+".","event_year":None}],[])
    with patch("knowledge_cognition._typed_index",return_value=(set(),{})), \
         patch("knowledge_cognition.collect_facet",side_effect=collect), \
         patch("knowledge_sync_engine.confirm_cognition_selection",return_value=True):
        result=synthesize(plan)
    report=result["cognition"]["guide_quality"]
    assert report["theme_opening_included"] and report["unrendered_facets"]==0
    assert [row["facet"] for row in report["theme_sequence"]]==["topic:09","topic:18"]
    assert "Mỹ Sơn, ta có thể bắt đầu từ lịch sử và văn hóa." in result["answer"].splitlines()[2]
    assert guide_delivery_review(q,["script"],result)["state"]=="DRAFT_STRUCTURE_PRESENT"
    changed=deepcopy(result)
    changed["cognition"]["guide_quality"]["theme_sequence"].reverse()
    assert "THEME_SEQUENCE_MISMATCH" in guide_delivery_review(q,["script"],changed)["gaps"]
    with patch("knowledge_cognition._typed_index",return_value=(set(),{})), \
         patch("knowledge_cognition.collect_facet",side_effect=lambda rows,value,facet:
             collect(rows,value,facet) if facet=="topic:09" else ([],[])), \
         patch("knowledge_sync_engine.confirm_cognition_selection",return_value=True):
        partial=synthesize(plan)
    report=partial["cognition"]["guide_quality"]
    assert report["theme_opening_included"] and report["unrendered_facets"]==1
    opening=partial["answer"].splitlines()[2]
    assert "Mỹ Sơn" in opening and "lịch sử" in opening and "văn hóa" not in opening
    assert "REQUESTED_FACETS_NOT_ALL_RENDERED" in guide_delivery_review(q,["script"],partial)["gaps"]
    assert [row["facet"] for row in report["theme_sequence"]]==["topic:09"]
    assert "Phần cần chuẩn bị thêm: Mỹ Sơn — Văn hóa." in partial["answer"]
    assert report["facet_gap_policy"]=="GUIDE_FACET_GAPS_V1"
    assert len(report["facet_gaps"])==1
    assert report["facet_gaps"][0]["facet"]=="topic:18"
    assert report["facet_gaps"][0]["reason"]=="MISSING_VERIFIED_FACT"
    changed=deepcopy(partial)
    changed["cognition"]["guide_quality"]["facet_gaps"][0]["reason"]="SUPPORTED_NOT_RENDERED"
    assert "FACET_GAP_TRACE_MISMATCH" in guide_delivery_review(q,["script"],changed)["gaps"]
    assert not report["accepted"]


def test_guide_facet_gap_reasons_include_empty_and_duration_limited_drafts():
    from knowledge_cognition import build_guide_narrative
    def section(facet,label,values):
        return {"entity_id":"qa:site","subject":"Điểm giả lập","facet":facet,"label":label,
                "facts":[{"source":"HDVIA Verified Knowledge Warehouse",
                          "source_urls":["https://example.invalid/qa"],"claim_ids":["qa:"+facet],
                          "value":value,"event_year":None} for value in values]}
    history=section("topic:09","Lịch sử",[" ".join(["mẫu"]*500)])
    culture=section("topic:18","Văn hóa",[])
    architecture=section("topic:27","Kiến trúc",["Dữ kiện giả lập."])
    _,limited=build_guide_narrative({"guide_mode":"ON_SITE","duration_minutes":1},[history,culture,architecture])
    assert limited["spoken_facets"]==1 and limited["supported_facets"]==2
    assert {row["facet"]:row["reason"] for row in limited["facet_gaps"]}=={
        "topic:09":"SUPPORTED_NOT_RENDERED","topic:18":"MISSING_VERIFIED_FACT"}
    _,empty=build_guide_narrative({"guide_mode":"ON_SITE"},[culture])
    assert empty["unrendered_facets"]==1 and empty["spoken_facets"]==0
    assert empty["facet_gaps"]==[{"entity_id":"qa:site","facet":"topic:18","reason":"MISSING_VERIFIED_FACT"}]
    assert not empty["accepted"] and not limited["accepted"]



def test_compact_anchor_preserves_multiple_topics_without_reordering_history():
    from knowledge_cognition import build_guide_narrative, GUIDE_UNITS_PER_MINUTE
    from copy import deepcopy
    def fact(cid,value,year=None):
        return {"source":"HDVIA Verified Knowledge Warehouse",
                "source_urls":["https://example.invalid/qa"],
                "claim_ids":[cid],"value":value,"event_year":year}
    def section(facet,label,facts):
        return {"entity_id":"qa:site","subject":"Điểm giả lập",
                "facet":facet,"label":label,"facts":facts}
    history=section("topic:09","Lịch sử",[
        fact("qa:early"," ".join(["mẫu"]*100),1900),
        fact("qa:later","Dữ kiện lịch sử ngắn.",1950)])
    culture=section("topic:18","Văn hóa",[
        fact("qa:culture","Dữ kiện văn hóa giả lập.")])
    architecture=section("topic:27","Kiến trúc",[
        fact("qa:architecture","Dữ kiện kiến trúc giả lập.")])
    sections=[history,culture,architecture]
    original=deepcopy(sections)
    _,short=build_guide_narrative({"guide_mode":"ON_SITE","duration_minutes":1},sections)
    assert short["spoken_facets"]==3
    assert short["spoken_units"]<=GUIDE_UNITS_PER_MINUTE
    assert short["coverage_anchor_policy"]=="COMPACT_COMPLETE_FACT_FIRST"
    assert short["detail_allocation_policy"]=="FACET_ROUND_ROBIN"
    ids=[r["claim_ids"][0] for r in short["rendered_claims"]]
    assert ids==["qa:later","qa:architecture","qa:culture"]
    assert short["facet_gaps"]==[]
    assert short["omitted_for_duration"]==1
    _,full=build_guide_narrative({"guide_mode":"ON_SITE"},sections)
    assert [r["claim_ids"][0] for r in full["rendered_claims"]]==[
        "qa:early","qa:later","qa:architecture","qa:culture"]
    assert sections==original and not short["accepted"] and not full["accepted"]



def test_reviewed_interpretive_questions_reach_explanation_not_generic_facts(monkeypatch):
    from cognitive_evidence_bridge import reviewed_explanation_key
    from knowledge_cognition import plan_query,synthesize
    key="phan tich gia tri kien truc"
    assert reviewed_explanation_key("Giá trị kiến trúc là gì?",[key])==key
    assert reviewed_explanation_key("Giải thích giá trị kiến trúc",[key])==key
    assert reviewed_explanation_key("Giá trị văn hóa là gì?",[key]) is None
    process="phan tich qua trinh hinh thanh"
    assert reviewed_explanation_key("Quá trình hình thành diễn ra như thế nào?",[process])==process
    entity={"entity_id":"qa:site","name":"Huế","entity_type":"DESTINATION","is_geographic":True}
    recognition={"entities":[entity],"mention_spans":[{"start":4,"end":5}],"purpose":"LOOKUP"}
    url="https://example.org/source"
    claim={"entity_id":"qa:site","topic_id":"topic:27","status":"VERIFIED",
           "knowledge_id":"qa:significance","value":"Dữ kiện diễn giải giả lập.","sources":[url],
           "provenance":[{"source":"fixture","url":url,"locator":"p1"}],
           "explanation_annotations":[{"aspect":"SIGNIFICANCE","target_key":"fixture",
                "request_keys":[key],"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM",
                "excerpt":"Dữ kiện diễn giải giả lập."}]}
    index=({"qa:site"},{("qa:site","topic:27"):[claim]})
    monkeypatch.setattr("knowledge_cognition._typed_index",lambda:index)
    monkeypatch.setattr("knowledge_cognition._confirm_selected_rows",lambda *a,**k:True)
    plan=plan_query("Giá trị kiến trúc Huế là gì?",recognition,"ARCHITECTURE")
    assert plan["action"]=="EXPLAIN" and plan["analysis_key"]==key
    result=synthesize(plan)
    assert "Dữ kiện diễn giải giả lập." in result["answer"]
    assert result["cognition"]["requested_explanation_aspect_present"] is True
    assert result["data_status"]=="PARTIAL" and not result["cognition"]["complete"]
    # A reviewed background chronology alone cannot substitute for value.
    claim["explanation_annotations"][0]["aspect"]="PROCESS"
    result=synthesize(plan)
    assert not result["knowledge_evidence"]
    assert result["cognition"]["requested_explanation_aspect_present"] is False
    assert "Chưa đủ căn cứ đã xác nhận về ý nghĩa và giá trị." in result["answer"]
    claim["explanation_annotations"][0]["aspect"]="SIGNIFICANCE"
    monkeypatch.setattr("knowledge_cognition._confirm_selected_rows",lambda *a,**k:False)
    result=synthesize(plan)
    assert not result["knowledge_evidence"] and not result["cognition"]["requested_explanation_aspect_present"]
    # A direct explanation request without any approved key remains an explicit gap.
    index[1].clear()
    explicit=plan_query("Giải thích giá trị kiến trúc Huế",
        {**recognition,"mention_spans":[{"start":6,"end":7}]},"ARCHITECTURE")
    assert explicit["action"]=="EXPLAIN" and explicit["analysis_key"]==key
    assert synthesize(explicit)["data_status"]=="UNKNOWN"



def test_reviewed_interpretive_detail_flows_into_guide_with_evidence(monkeypatch):
    from copy import deepcopy
    from knowledge_cognition import plan_query,synthesize
    from guide_structure import guide_delivery_review
    from knowledge_recognition import recognize
    q="Thuyết minh tại điểm Mỹ Sơn về lịch sử 1 phút"
    plan=plan_query(q,recognize(q),"GUIDE_SCRIPT")
    entity=plan["jobs"][0]["entity"]["entity_id"]
    facet="topic:09"
    url="https://example.org/source"
    def row(cid,slot,value,year,notes=None):
        return {"entity_id":entity,"topic_id":facet,"status":"VERIFIED",
                "knowledge_id":cid,"claim_slot":slot,"value":value,
                "event_year":year,"sources":[url],
                "provenance":[{"source":"QA","url":url,"locator":"p1"}],
                "explanation_annotations":notes or []}
    anchor=row("qa:anchor","anchor","Mốc giả lập.",1800)
    background=row("qa:background","background"," ".join(["mẫu"]*100)+".",1850)
    value="Ý nghĩa giả lập "+" ".join(["mẫu"]*60)+"."
    note={"aspect":"SIGNIFICANCE","target_key":"fixture",
          "request_keys":["phan tich gia tri mau"],
          "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":value}
    meaning=row("qa:meaning","meaning",value,1900,[note])
    original=deepcopy([anchor,background,meaning])
    index=({entity},{(entity,facet):[anchor,background,meaning]})
    monkeypatch.setattr("knowledge_cognition._typed_index",lambda:index)
    monkeypatch.setattr("knowledge_sync_engine.confirm_cognition_selection",lambda *a,**k:True)
    result=synthesize(plan)
    report=result["cognition"]["guide_quality"]
    assert [r["claim_ids"][0] for r in report["rendered_claims"]]==["qa:anchor","qa:meaning"]
    assert report["rendered_interpretive_fact_count"]==1 and report["spoken_facets"]==1
    assert report["rendered_claims"][-1]["reviewed_aspects"]==["SIGNIFICANCE"]
    assert value in result["answer"] and report["spoken_units"]<=180
    assert report["interpretive_cue_count"]==1
    assert "Cùng tìm hiểu thêm về ý nghĩa và giá trị:" in result["answer"]
    assert "INTERPRETIVE_CUE_MISMATCH" not in guide_delivery_review(q,["script"],result)["gaps"]
    altered=deepcopy(result)
    altered["cognition"]["guide_quality"]["rendered_claims"][-1]["interpretive_cue"]="Lời dẫn sai"
    assert "INTERPRETIVE_CUE_MISMATCH" in guide_delivery_review(q,["script"],altered)["gaps"]
    assert "INTERPRETIVE_TRACE_MISMATCH" not in guide_delivery_review(q,["script"],result)["gaps"]
    tampered=deepcopy(result)
    tampered["cognition"]["guide_quality"]["rendered_claims"][-1]["reviewed_aspects"]=["CAUSE"]
    assert "INTERPRETIVE_TRACE_MISMATCH" in guide_delivery_review(q,["script"],tampered)["gaps"]
    assert [anchor,background,meaning]==original
    note["excerpt"]="Không có trong dữ kiện."
    other=synthesize(plan)
    assert other["cognition"]["guide_quality"]["rendered_interpretive_fact_count"]==0
    assert not any(e.get("reviewed_aspects") for e in other["knowledge_evidence"])
    assert not report["accepted"]



def test_interpretive_cue_respects_audience_article_and_legend_boundaries():
    from knowledge_cognition import build_guide_narrative
    from guide_structure import guide_interpretive_cue
    def fact(cid,value,roles):
        return {"source":"HDVIA Verified Knowledge Warehouse","source_urls":["https://example.org/source"],
                "claim_ids":[cid],"value":value,"event_year":None,"reviewed_aspects":roles}
    def section(facet,label,facts):
        return {"entity_id":"qa:site","subject":"Điểm mẫu","facet":facet,"label":label,"facts":facts}
    history=section("topic:09","Lịch sử",[
        fact("qa:1","Dữ kiện thứ nhất.",["SIGNIFICANCE"]),
        fact("qa:2","Dữ kiện thứ hai.",["SIGNIFICANCE"])])
    legend=section("topic:24","Truyền thuyết",[fact("qa:3","Giai thoại giả lập.",["CAUSE"])])
    plan={"guide_mode":"ON_SITE","guide_audience":"STUDENTS","guide_style":"DISCOVERY"}
    lines,report=build_guide_narrative(plan,[history,legend])
    assert report["interpretive_cue_count"]==1
    assert "\n".join(lines).count("Các em thử chú ý đến ý nghĩa và giá trị:")==1
    assert not any(r.get("interpretive_cue") for r in report["rendered_claims"] if r["facet"]=="topic:24")
    article,ar=build_guide_narrative({**plan,"guide_format":"ARTICLE"},[history])
    assert ar["interpretive_cue_count"]==1 and "Ý nghĩa và giá trị:" in "\n".join(article)
    assert not guide_interpretive_cue("topic:09",["CAUSE","SIGNIFICANCE"])
    assert not report["accepted"]



def test_guide_chronology_and_actual_body_editorial_receipt(monkeypatch):
    from copy import deepcopy
    from knowledge_cognition import plan_query,synthesize
    from knowledge_recognition import recognize
    from guide_structure import guide_delivery_review
    q="Thuyết minh ngắn gọn tại điểm Mỹ Sơn về lịch sử"
    plan=plan_query(q,recognize(q),"GUIDE_SCRIPT")
    def fact(cid,value,year):
        return {"slot":cid,"source":"HDVIA Verified Knowledge Warehouse",
                "source_urls":["https://example.org/source"],"claim_ids":[cid],
                "claim_revisions":[{"knowledge_id":cid,"revision":1}],
                "value":value,"event_year":year}
    facts=[fact("qa:one","Dữ kiện giả lập đầu tiên.",1800),
           fact("qa:two","Dữ kiện giả lập thứ hai.",1850),
           fact("qa:three","Năm 1900: Dữ kiện giả lập cuối.",1900)]
    monkeypatch.setattr("knowledge_cognition._typed_index",lambda:(set(),{}))
    monkeypatch.setattr("knowledge_cognition.collect_facet",lambda *a:(facts,[]))
    monkeypatch.setattr("knowledge_sync_engine.confirm_cognition_selection",lambda *a,**k:True)
    result=synthesize(plan)
    report=result["cognition"]["guide_quality"]
    assert "Đến năm 1850: Dữ kiện giả lập thứ hai." in result["answer"]
    assert "Năm 1900: Dữ kiện giả lập cuối." in result["answer"]
    assert report["chronology_link_count"]==1
    assert report["rendered_claims"][1]["chronology_link_from"]==1800
    assert report["body_editorial"]["spoken_units"]==report["spoken_units"]
    assert not report["body_editorial"]["semantic_verified"]
    assert guide_delivery_review(q,["script"],result)["state"]=="DRAFT_STRUCTURE_PRESENT"
    altered=deepcopy(result)
    altered["cognition"]["guide_quality"]["rendered_claims"][1]["chronology_link_from"]=1790
    assert "CHRONOLOGY_LINK_MISMATCH" in guide_delivery_review(q,["script"],altered)["gaps"]
    altered=deepcopy(result)
    altered["cognition"]["guide_quality"]["body_editorial"]["spoken_units"]+=1
    assert "BODY_EDITORIAL_TRACE_MISMATCH" in guide_delivery_review(q,["script"],altered)["gaps"]
    from language_core import guide_editorial_profile
    line="Đây là một đoạn văn mẫu để kiểm tra."
    profile=guide_editorial_profile([line,line," ".join(["mẫu"]*121)])
    assert profile["repeated_paragraph_count"]==1 and profile["long_paragraph_count"]==1
    assert profile["repeated_opening_count"]==1 and not profile["publication_authorized"]



def test_selfqa_distinguishes_traceable_guide_draft_from_knowledge_gap():
    from copy import deepcopy
    from self_qa_loop import evaluate_case,research_tasks
    query="Thuyết minh tại điểm về lịch sử"
    result={"answer":"Lời thuyết minh lịch sử giả lập đủ dài để kiểm tra bản nháp.",
            "intent":"GUIDE_SCRIPT","data_status":"PARTIAL",
            "cognition":{"action":"GUIDE_SCRIPT","complete":False,"total":1,"fulfilled":1,
                         "coverage":[{"entity_id":"qa:site","topic_id":"topic:09",
                                      "status":"AVAILABLE","fact_count":1,"conflict_count":0}]},
            "knowledge_evidence":[{"entity_id":"qa:site","claim_key":"topic:09",
                "status":"VERIFIED","source":"HDVIA Verified Knowledge Warehouse",
                "fact":"Dữ kiện giả lập.","claim_ids":["qa:1"],"source_urls":["https://example.org/source"]}]}
    grade=evaluate_case(query,"GUIDE",result)
    assert not grade["ok"] and "guide_draft_review_required" in grade["failures"]
    assert "knowledge_gap_declared" not in grade["failures"]
    feedback=grade["quality_feedback"]
    assert feedback["guide_evidence_scope_traceable"] is True
    assert "EDITORIAL_QUALITY_REVIEW" in feedback["repair_routes"]
    assert "EVIDENCE_AND_SCOPE_REVIEW" not in feedback["repair_routes"]
    # Keep other synthesis failures separate; skip only strictly editorial rows.
    row={**grade,"entity_name":"Điểm giả lập","quality_feedback":{
        **feedback,"repair_routes":["EDITORIAL_QUALITY_REVIEW"]}}
    assert research_tasks([row])==[]
    missing=deepcopy(result)
    missing["knowledge_evidence"]=[]
    failed=evaluate_case(query,"GUIDE",missing)
    assert not failed["ok"] and "knowledge_gap_declared" in failed["failures"]
    assert failed["quality_feedback"]["guide_evidence_scope_traceable"] is False
    assert "EVIDENCE_AND_SCOPE_REVIEW" in failed["quality_feedback"]["repair_routes"]
    explicit=deepcopy(result)
    explicit["answer_scope_gaps"]=["QA fixture"]
    assert "knowledge_gap_declared" in evaluate_case(query,"GUIDE",explicit)["failures"]



def test_shared_guide_review_routes_editorial_without_research(monkeypatch,tmp_path):
    from copy import deepcopy
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query,synthesize
    from cognitive_evidence_bridge import guide_evidence_scope_traceable
    from intelligence_orchestrator import IntelligenceOrchestrator
    from selfqa_feedback_loop import offline
    from self_qa_loop import evaluate_case
    query="Thuyết minh tại điểm Mỹ Sơn về lịch sử"
    recognition=recognize(query)
    plan=plan_query(query,recognition,"GUIDE_SCRIPT")
    entity=plan["jobs"][0]["entity"]
    place={"name":entity["name"],"entity_id":entity["entity_id"]}
    fact={"slot":"qa","source":"HDVIA Verified Knowledge Warehouse",
          "source_urls":["https://example.org/source"],"claim_ids":["qa:guide"],
          "claim_revisions":[{"knowledge_id":"qa:guide","revision":1}],
          "value":"Dữ kiện lịch sử giả lập dùng để kiểm tra lời kể.",
          "event_year":None}
    monkeypatch.setattr("knowledge_cognition._typed_index",lambda:(set(),{}))
    monkeypatch.setattr("knowledge_cognition.collect_facet",lambda *a:([fact],[]))
    monkeypatch.setattr("knowledge_sync_engine.confirm_cognition_selection",lambda *a,**k:True)
    result={**synthesize(plan),"intent":"GUIDE_SCRIPT","places":[place]}
    before=deepcopy(result)
    assert guide_evidence_scope_traceable(result)
    from guide_structure import guide_delivery_review
    assert plan["duration_minutes"]==30
    assert "DURATION_NOT_CONFIRMED" in guide_delivery_review(query,["script"],result)["gaps"]
    unstamped=deepcopy(result)
    unstamped["knowledge_evidence"][0]["claim_revisions"]=[]
    assert not guide_evidence_scope_traceable(unstamped)
    grade=evaluate_case(query,"GUIDE",result)
    assert grade["quality_feedback"]["guide_evidence_scope_traceable"] is True
    assert not grade["ok"]
    orch=IntelligenceOrchestrator(tmp_path)
    with offline():
        final=orch.finalize_user_answer({},query,"GUIDE_SCRIPT",["HISTORY"],[place],result)
    audit=final["cognitive_control"]
    assert audit["guide_evidence_scope_traceable"] is True
    assert audit["metacognition"]["state"]=="EDITORIAL_GAP"
    assert audit["quality_review"]["review_actions"]==["REVIEW_GUIDE_DELIVERY"]
    assert audit["research_feedback"]["candidate_count"]==0
    assert [task["route"] for task in final["improvement_review"]["tasks"]]==["EDITORIAL_QUALITY_REVIEW"]
    assert not final["improvement_review"]["execution_authorized"]
    assert result==before
    missing=deepcopy(result)
    missing["knowledge_evidence"]=[]
    assert not guide_evidence_scope_traceable(missing)
    with offline():
        other=orch.finalize_user_answer({},query,"GUIDE_SCRIPT",["HISTORY"],[place],missing)
    assert other["cognitive_control"]["evidence_review_required_before_delivery"]
    assert "EVIDENCE_AND_SCOPE_REVIEW" in [task["route"] for task in other["improvement_review"]["tasks"]]
    assert not other["improvement_review"]["execution_authorized"]
    conflict=deepcopy(result)
    conflict["cognition"]["coverage"][0]["conflict_count"]=1
    assert not guide_evidence_scope_traceable(conflict)
    assert not guide_evidence_scope_traceable({**result,"answer_scope_gaps":["fixture"]})
