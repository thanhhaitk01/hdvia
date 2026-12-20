from adaptive_research_policy import source_families, order_sources, next_action
from adaptive_research_engine import AdaptiveResearchEngine


def _patch_source_keys(monkeypatch, chooser):
    monkeypatch.setattr("source_registry.source_keys_for", chooser)
    monkeypatch.setattr("source_research_engine.source_keys_for", chooser)


def _synthetic_authority_register(monkeypatch):
    # Fictional publisher metadata, not a real designation. The actual
    # scope/authority checks, receipts and Merkle verification remain active.
    from pathlib import Path
    import national_heritage_designations as designations
    if (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip() != "1.0.0":
        return
    assert designations.reference_leads("adm:46", "CULTURE") == []
    row = {"record_id": "qa:designation", "subject": "QA fictional heritage",
           "decision_number": "999999/QĐ-BVHTTDL", "decision_date": "2020-01-01",
           "source_row_label": "QA-1", "checked_on": "2020-01-02",
           "source_url": "https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789",
           "source_read": True, "designation_type": "national_intangible_heritage",
           "historical_scope_ids": ["qa:historical"], "successor_entity_ids": ["adm:46"],
           "publication_authorized": False, "exact_subject_mapping_verified": False}
    monkeypatch.setattr(designations, "_load", lambda: {"records": [row]})


def test_order_prefers_independent_family_without_adding_sources():
    original = ['wiki', 'wikidata', 'unknown', 'official', 'museum']
    families = {'wiki':'wiki', 'wikidata':'wiki', 'unknown':'', 'official':'government', 'museum':'museum'}
    assert order_sources({'adaptive_seen_families':['wiki']}, original, families.get) == ['official','museum','wiki','wikidata','unknown']
    assert original == ['wiki','wikidata','unknown','official','museum']


def test_supervised_and_missing_strategy_preserve_order():
    for task in ({}, {'adaptive_seen_families':['wiki'],'review_lane':True}, {'adaptive_seen_families':['wiki'],'catalog_reference_review':True}):
        assert order_sources(task,['a','b'],lambda x: x) == ['a','b']


def test_first_attempt_interleaves_independent_sources():
    keys=["a1","a2","b1","a3","c1","b2"]
    families={"a1":"a","a2":"a","a3":"a","b1":"b","b2":"b","c1":"c"}
    assert order_sources({},keys,families.get)==["a1","b1","c1","a2","b2","a3"]
    assert order_sources({"adaptive_failed_families":["a"]},keys,families.get)==["b1","c1","b2","a1","a2","a3"]
    assert order_sources({"review_lane":True},keys,families.get)==keys


def test_collector_refreshes_old_plan_and_spends_first_attempts_on_different_families(monkeypatch):
    import source_research_engine as mod
    e=mod.SourceResearchEngine()
    _patch_source_keys(monkeypatch,lambda *a,**kw:["wikipedia","wikidata","openverse","vn_state_archives"])
    def unexpected(*args):
        raise AssertionError("Text/media task must not geocode")
    monkeypatch.setattr(mod,"_resolve_coordinates",unexpected)
    calls=[]
    monkeypatch.setattr(e,"_call",lambda source,*args: calls.append(source) or {"ok":False,"status_code":404})
    task={"entity":"Hội An","domain":"MEDIA","question":"Ảnh Hội An","sources":["wikipedia"]}
    out=e.collect(task,limit=2)
    assert calls==["wikipedia","openverse"]
    assert out["source_selection"]["retained_plan_differs"]
    assert out["source_selection"]["attempted_families"]==["openverse","wikimedia"]
    assert not out["source_selection"]["coordinate_resolution_attempted"]
    assert {"source":"vn_state_archives","reason":"SOURCE_POLICY_HOLD"} in out["skipped_sources"]
    calls.clear()
    out=e.collect({**task,"review_lane":True,"review_source_allowlist":["wikidata"]},limit=2)
    assert calls==["wikidata"]
    assert out["source_selection"]["attempted_families"]==["wikimedia"]


def test_bounded_family_list():
    assert source_families([' WIKI ', 'wiki', None], 'bad', ['official']) == ['wiki','official']
    assert len(source_families([str(i) for i in range(100)])) == 16


def test_child_carries_family_history_only_for_single_family():
    engine = AdaptiveResearchEngine()
    task = {'task_id':'r:root','entity':'Huế','domain':'HISTORY','adaptive_seen_families':['old']}
    result = engine.followups(task, {'status':'CANDIDATE','evidence_grade':'SINGLE_FAMILY','source_family_names':['wiki']},max_questions=1)
    assert result[0]['adaptive_seen_families'] == ['old','wiki']
    assert 'adaptive_seen_families' not in engine.followups(task, {'status':'CONFLICT','evidence_grade':'SINGLE_FAMILY','source_family_names':['wiki']},max_questions=1)[0]


def test_actions_distinguish_review_unavailability_and_retry():
    assert next_action('CONFLICT',[]) == 'ESCALATE_UNRESOLVED'
    assert next_action('CONFLICT',[{}]) == 'TRY_DIFFERENT_METHOD'
    assert next_action('LIVE_UNAVAILABLE',[]) == 'DEFER_SOURCE_UNAVAILABLE'
    assert next_action('VERIFIED',[]) == 'CHECK_PUBLICATION_AND_CONSUMPTION'
    assert next_action('CANDIDATE_REVIEW',[]) == 'CURATOR_REVIEW'


def test_evaluator_exhausted_conflict_remains_open_without_false_retry():
    from research_result_evaluator import ResearchResultEvaluator
    evaluator = ResearchResultEvaluator()
    result = evaluator.evaluate({}, {'status':'CONFLICT'}, [])
    assert result['decision'] == 'ESCALATE'
    assert result['adaptive_action'] == 'ESCALATE_UNRESOLVED'
    assert result['quality_gap_closed'] is False
    assert result['publication_authorized'] is False
    assert evaluator.evaluate({}, {'status':'CONFLICT'}, [{}])['decision'] == 'RESEARCH_AGAIN'


def test_evaluator_keeps_publication_and_review_separate():
    from research_result_evaluator import ResearchResultEvaluator
    evaluator = ResearchResultEvaluator()
    assert evaluator.evaluate({}, {'status':'VERIFIED'}, [])['quality_state'] == 'WAITING_PUBLICATION'
    result = evaluator.evaluate({}, {'status':'CANDIDATE_REVIEW'}, [])
    assert result['decision'] == 'DONE'
    assert result['quality_state'] == 'WAITING_CURATOR'
    assert result['publication_authorized'] is False


def test_strategy_and_identity_survive_ordinary_learning_worker_and_review_handoff(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    from autonomous_learning_loop import continuous_task_review_handoff
    from research_brain import ResearchBrain
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"data/acquisition/continuous_learning_candidates.json")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    parent = {"task_id":"r:parent","question_id":"q:parent","entity_id":"dst:hoi-an",
              "entity":"Hội An","domain":"HISTORY","question":"Lịch sử Hội An",
              "topic_id":"topic:09"}
    evidence = {"status":"CANDIDATE","evidence_grade":"SINGLE_FAMILY",
                "source_family_names":["wikimedia"]}
    child, = AdaptiveResearchEngine().followups(parent, evidence, max_questions=1)
    planned, = ResearchBrain().plan([child])
    from memory_brain import MemoryBrain
    MemoryBrain(tmp_path).remember_task(planned)
    result = worker.run_once([planned])
    queued, = result["tasks"]
    assert not queued.get("curator_approved_for_publication")
    assert queued["adaptive_seen_families"] == ["wikimedia"]
    assert queued["parent_task_id"] == parent["task_id"]
    assert queued["question_id"] == planned["question_id"]
    assert queued["topic_id"] == "topic:09"
    replanned, = ResearchBrain().plan([queued])
    assert replanned["task_id"] == planned["task_id"]
    assert replanned["adaptive_seen_families"] == ["wikimedia"]
    assert replanned["followup_reason"] == child["reason"]
    receipt = continuous_task_review_handoff(tmp_path)
    held, = receipt["task_preview"]
    assert held["adaptive_seen_families"] == ["wikimedia"]
    assert held["execution_authorized"] is False
    assert held["source_read_authorized"] is False
    assert held["publication_policy"] == "REVIEW_REQUIRED"


def test_ordinary_followup_handoff_does_not_grant_explicit_authority(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    task = {"task_id":"r:child","question_id":"q:child","parent_task_id":"r:parent",
            "entity_id":"dst:hoi-an","entity":"Hội An","domain":"HISTORY",
            "question":"Nguồn nào xác nhận lịch sử Hội An?",
            "adaptive_generation":1,"adaptive_seen_families":["wiki"],
            "execution_authorized":True,"source_read_authorized":True}
    queued, = worker.run_once([task])["tasks"]
    assert queued["question_id"] == task["question_id"]
    assert queued.get("execution_authorized") is not True
    assert queued.get("source_read_authorized") is not True


def test_unmatched_persisted_scope_is_not_inherited(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    from research_brain import ResearchBrain
    from memory_brain import MemoryBrain
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    q = {"question_id":"q:child","parent_task_id":"r:parent",
         "entity_id":"dst:hoi-an","entity":"Hội An","domain":"HISTORY",
         "question":"Lịch sử Hội An?","topic_id":"topic:09"}
    saved, = ResearchBrain().plan([q])
    MemoryBrain(tmp_path).remember_task(saved)
    changed = {**saved,"topic_id":"topic:14","provenance":{"fixture":"untrusted"}}
    queued, = worker.run_once([changed])["tasks"]
    assert "topic_id" not in queued
    assert "provenance" not in queued
    assert queued.get("execution_authorized") is not True
    assert queued.get("source_read_authorized") is not True


def test_verified_storage_failure_remains_open_for_existing_recovery(tmp_path, monkeypatch):
    from research_result_evaluator import ResearchResultEvaluator
    from research_completion_ledger import ResearchCompletionLedger
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    task = {"entity_id":"qa:site","entity":"Fixture","domain":"HISTORY",
            "question":"Synthetic research task"}
    evidence = {"status":"VERIFIED","independent_sources":2}
    ledger = ResearchCompletionLedger(tmp_path)
    for reason in ("LEDGER_UNAVAILABLE","SERVERLESS_LEDGER_UNAVAILABLE"):
        result = ResearchResultEvaluator().evaluate(task,evidence,[],
            pipeline={"promotion":{"promoted":False,"reason":reason}})
        assert result["decision"] == "ESCALATE"
        assert result["reason"] == reason
        assert result["quality_state"] == "WAITING_PUBLICATION"
        assert not result["publication_authorized"]
        assert not result["quality_gap_closed"]
        assert ledger.mark(task,result,evidence)["status"] == "OPEN"
        assert not ledger.is_completed(task)


def test_sync_failure_does_not_close_task_or_remove_curator_hold(tmp_path, monkeypatch):
    from research_result_evaluator import ResearchResultEvaluator
    from research_completion_ledger import ResearchCompletionLedger
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    task = {"entity_id":"qa:site","entity":"Fixture","domain":"HISTORY",
            "question":"Synthetic synchronization task"}
    evidence = {"status":"VERIFIED","independent_sources":2}
    url = "https://example.invalid/fixture"
    record = {"knowledge_id":"qa:claim","entity_id":"qa:site","entity":"Fixture",
              "domain":"HISTORY","topic_id":"topic:09","revision":1,
              "status":"VERIFIED","publication_status":"APPROVED_FOR_PUBLICATION",
              "value":"Synthetic QA fact","sources":[url],
              "provenance":[{"url":url,"source":"QA","locator":"p.1"}]}
    evaluator = ResearchResultEvaluator()
    ledger = ResearchCompletionLedger(tmp_path)
    promotion = {"promoted":True,"record":record}
    blocked = evaluator.evaluate(task,evidence,[],pipeline={"promotion":promotion,"sync":{"ok":False}})
    assert blocked["decision"] == "ESCALATE"
    assert blocked["reason"] == "KNOWLEDGE_SYNC_FAILED"
    assert blocked["quality_state"] == "WAITING_PUBLICATION_OR_SYNC"
    assert ledger.mark(task,blocked,evidence)["status"] == "OPEN"
    assert not ledger.is_completed(task)
    recovered = evaluator.evaluate(task,evidence,[],pipeline={
        "promotion":{"promoted":False,"reason":"ALREADY_CURRENT","record":record},
        "sync":{"ok":True}})
    assert recovered["decision"] == "DONE"
    assert recovered["quality_gap_closed"] is False
    assert ledger.mark(task,recovered,evidence)["status"] == "COMPLETED"
    held = evaluator.evaluate(task,{"status":"CANDIDATE_REVIEW"},[],
        pipeline={"promotion":{"reason":"HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"},"sync":{"ok":False}})
    assert held["decision"] == "DONE"
    assert held["quality_state"] == "WAITING_CURATOR"
    assert not held["publication_authorized"]


def test_failed_source_history_survives_restarts_within_attempt_limit(tmp_path, monkeypatch):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from selfqa_feedback_loop import offline

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    _patch_source_keys(monkeypatch,
                        lambda *args, **kwargs: ["wikipedia", "wikidata", "osrm", "open_meteo"])
    task = {"entity_id": "dst:hoi-an", "entity": "Hội An", "domain": "HISTORY",
            "question": "Lịch sử Hội An", "lat": 15.88, "lon": 108.33,
            "publication_policy": "REVIEW_REQUIRED"}
    calls = []

    def collect_source(source, *args):
        calls.append(source)
        if source == "open_meteo":
            return {"ok": True, "data": {"description": "QA payload only"}}
        return {"ok": False, "status_code": 503}

    with offline():
        expected = [
            (["wikimedia"], "LIVE_UNAVAILABLE"),
            (["wikimedia", "osm"], "LIVE_UNAVAILABLE"),
            (["wikimedia", "osm"], "UNVERIFIED"),
        ]
        for failures, verdict in expected:
            orch = IntelligenceOrchestrator(tmp_path)
            monkeypatch.setattr(orch.collector.connector_manager, "can_collect", lambda key: True)
            monkeypatch.setattr(orch.collector, "_call", collect_source)
            result = orch.execute_research_cycle({"research": {"tasks": [task]}},
                                                 max_tasks=1, source_limit=1)
            row, = result["collected"]
            assert row["internet_pipeline"]["state"] == verdict
            assert orch.completion_ledger.get(task)["adaptive_failed_families"] == failures
            assert not orch.completion_ledger.is_completed(task)
            assert result["promoted_claims"] == 0
        assert calls == ["wikipedia", "osrm", "open_meteo"]
        assert len(result["next_tasks"]) == 3
        assert all(row["adaptive_failed_families"] == ["wikimedia", "osm"]
                   for row in result["next_tasks"])



def test_official_weather_priority_and_independent_reference_fallback():
    from source_registry import alternative_reference_plan
    from research_brain import ResearchBrain
    task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng","domain":"HISTORY","question":"Lịch sử Đà Nẵng"}])
    plan=alternative_reference_plan(task,blocked_families=["WIKIMEDIA"])
    assert plan["scoped_candidates"]
    assert any("chinhphu.vn" in r["url"] for r in plan["scoped_candidates"])
    assert plan["reference_candidates"]
    assert all(not r["automatic_collection"] and not r["verified"] for r in plan["reference_candidates"])
    assert not plan["publication_authorized"]
    weather=alternative_reference_plan({"domain":"WEATHER","entity_id":"dst:tam-ky"})
    primary=weather["reference_candidates"][0]
    assert primary["source_id"]=="vietnam_official_weather_bulletins"
    assert primary["station_reference"]["scope_entity_id"]=="dst:tam-ky"
    assert primary["rss_access"]=="NONCOMMERCIAL_SERVICE_ONLY"
    assert not primary["commercial_permission_confirmed"]
    assert not primary["automatic_collection"]
    assert not primary["forecast_values_verified"]
    assert not weather["forecast_values_verified"]
    other=alternative_reference_plan({"domain":"WEATHER","entity_id":"dst:hoi-an"})
    assert "station_reference" not in other["reference_candidates"][0]
    assert weather["external_calls"]==0


def test_collector_refusal_skips_same_family_and_tries_independent_connector(monkeypatch):
    import source_research_engine as module
    engine=module.SourceResearchEngine()
    _patch_source_keys(monkeypatch,lambda *a,**kw:["wikipedia","wikidata","openverse"])
    monkeypatch.setattr(module,"_resolve_coordinates",lambda *a:None)
    calls=[]
    def call(source,*args):
        calls.append(source)
        if source=="wikipedia":
            return {"ok":False,"status_code":429}
        return {"ok":False,"status_code":404}
    monkeypatch.setattr(engine,"_call",call)
    result=engine.collect({"entity":"Hội An","question":"Hội An","domain":"MEDIA"},limit=3)
    assert calls==["wikipedia","openverse"]
    assert result["blocked_source_families"]==["wikimedia"]
    assert {"source":"wikidata","reason":"PROVIDER_FAMILY_REFUSED"} in result["skipped_sources"]


def test_official_authority_fast_lane_reuses_exact_publisher_metadata(monkeypatch):
    _synthetic_authority_register(monkeypatch)
    from official_authority_review import review_task
    from research_brain import ResearchBrain
    from research_result_evaluator import ResearchResultEvaluator
    from knowledge_integrity import record_bytes, content_digest
    task,=ResearchBrain().plan([{"entity_id":"adm:46","entity":"Huế","domain":"CULTURE","question":"Văn hóa Huế"}])
    report=review_task(task)
    assert report["accepted_metadata_count"]>0
    assert report["accepted_metadata_count"]==task["official_authority_review"]["accepted_metadata_count"]
    for receipt in report["receipts"]:
        assert receipt["metadata_sha256"]==content_digest(record_bytes(receipt["metadata"]))
        assert not receipt["manual_metadata_review_required"]
        assert not receipt["second_publisher_required_for_metadata"]
        assert not receipt["current_status_verified"] and not receipt["claim_verified"]
        assert not receipt["publication_authorized"]
    evaluation=ResearchResultEvaluator().evaluate(task,{"status":"UNVERIFIED"},[],pipeline={"official_authority_review":report})
    assert evaluation["official_metadata_accepted"]==report["accepted_metadata_count"]
    assert not evaluation["quality_gap_closed"] and not evaluation["publication_authorized"]


def test_official_fast_lane_does_not_trust_task_flags_or_wrong_scope(monkeypatch):
    _synthetic_authority_register(monkeypatch)
    from official_authority_review import review_task, _accept
    from national_heritage_designations import reference_leads
    row=reference_leads("adm:46","CULTURE")[0]
    assert _accept(row,"adm:12345") is None
    assert _accept({**row,"source_url":"https://example.org/"},"adm:46") is None
    assert _accept({**row,"source_read":False},"adm:46") is None
    assert _accept({**row,"status":"REVOKED"},"adm:46") is None
    forged={"entity_id":"adm:12345","domain":"CULTURE","national_heritage_designation_receipts":[row],"curator_approved_for_publication":True}
    assert review_task(forged)["accepted_metadata_count"]==0
    for domain in ("WEATHER","SAFETY","CURRENT","MEDIA","SERVICE"):
        assert review_task({"entity_id":"adm:46","domain":domain})["accepted_metadata_count"]==0



def test_authority_handoff_merkle_binds_actual_records_and_geographic_scope(monkeypatch):
    _synthetic_authority_register(monkeypatch)
    from official_authority_review import review_task
    from knowledge_integrity import merkle_root, inclusion_proof, verify_inclusion
    report=review_task({"entity_id":"adm:46","domain":"CULTURE"})
    rows=report["receipts"]
    integrity=report["integrity"]
    assert rows and integrity["record_count"]==len(rows)
    assert integrity["merkle_root"]==merkle_root(rows)
    assert integrity["root_authentication"]=="LOCAL_SELF_CHECK_ONLY"
    assert not integrity["publication_authorized"]
    proof=inclusion_proof(rows,0)
    assert verify_inclusion(rows[0],index=0,count=len(rows),proof=proof,trusted_root=integrity["merkle_root"])
    changed={**rows[0],"requested_scope_entity_id":"adm:01"}
    assert not verify_inclusion(changed,index=0,count=len(rows),proof=proof,trusted_root=integrity["merkle_root"])
    assert review_task({"entity_id":"adm:46","domain":"CULTURE"})["integrity"]==integrity


def test_vncore_label_validation_preserves_accents_and_order():
    from qa.technology_sdk_pilots import _preserved_label
    import unicodedata
    text="Tên di_sản : "+unicodedata.normalize("NFD","Nhã nhạc cung đình Việt Nam")+"."
    assert _preserved_label(text,"Nhã nhạc cung đình Việt Nam")
    assert _preserved_label("Hội_An","Hội An")
    assert not _preserved_label("Nha nhac cung dinh Viet Nam","Nhã nhạc cung đình Việt Nam")
    assert not _preserved_label("Nhã nhạc cung đình Việt Bắc","Nhã nhạc cung đình Việt Nam")
    assert not _preserved_label("Mỹ An Hội Sơn","Hội An")


def test_independent_media_reference_is_not_claim_or_asset(monkeypatch):
    import source_research_engine as mod
    e=mod.SourceResearchEngine()
    _patch_source_keys(monkeypatch,lambda *a,**kw:["openverse"])
    valid="12345678-1234-1234-1234-123456789abc"
    monkeypatch.setattr(e,"_call",lambda *a,**kw:{"ok":True,"status_code":200,"data":{"results":[
        {"id":valid,"source":"flickr","provider":"flickr","license":"by","mature":False},
        {"id":"22345678-1234-1234-1234-123456789abc","source":"wikimedia","provider":"wikimedia","license":"by","mature":False},
        {"id":"32345678-1234-1234-1234-123456789abc","source":"flickr","provider":"flickr","license":"by-nc","mature":False},
        {"id":"42345678-1234-1234-1234-123456789abc","source":"flickr","provider":"flickr","license":"by","mature":True}]}})
    result=e.collect({"entity":"Hội An","question":"Ảnh Hội An","domain":"MEDIA",
                      "review_lane":True,"review_source_allowlist":["openverse"],
                      "catalog_reference_review":True,"independent_media_reference_only":True,
                      "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False},limit=1)
    assert result["observations"]==[]
    assert result["sources"][0]["result"]["data"]=={"reference_only":True,"reference_ids":[valid]}
    assert result["reference_review"]["reference_count"]==1
    assert not result["reference_review"]["claim_verified"]


def test_retained_advisory_refresh_preserves_rights_identity_and_receipts():
    from research_brain import ResearchBrain,refresh_research_advisory,SOURCE_PLAN_SCHEMA
    task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng","domain":"HISTORY",
        "question":"Lịch sử Đà Nẵng","review_only":True,"execution_authorized":False,
        "source_read_authorized":False,"publication_policy":"REVIEW_REQUIRED",
        "curator_approved_for_publication":False}])
    stale={**task,"sources":["wikipedia"],"source_plan_schema":"OLD",
           "national_provincial_reference_leads":[],"_shared_task_revision":7,
           "advance_receipt":{"reference_only":True}}
    revised=refresh_research_advisory(stale)
    assert revised["source_plan_schema"]==SOURCE_PLAN_SCHEMA
    assert revised["sources"]==task["sources"]
    assert revised["national_provincial_reference_leads"]==task["national_provincial_reference_leads"]
    for key in ("task_id","question","entity_id","domain","_shared_task_revision",
                "advance_receipt","review_only","execution_authorized",
                "source_read_authorized","curator_approved_for_publication","publication_policy"):
        assert revised[key]==stale[key]
    assert stale["sources"]==["wikipedia"]
    supervised=refresh_research_advisory({**stale,"review_lane":True,"review_source_allowlist":["wikipedia"]})
    assert supervised["sources"]==["wikipedia"]
    assert supervised["review_source_allowlist"]==["wikipedia"]


def test_continuous_worker_preserves_completed_quality_review_across_cycles(tmp_path,monkeypatch):
    import json
    import continuous_learning_worker as worker
    from research_completion_ledger import ResearchCompletionLedger
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT",str(tmp_path))
    task={"task_id":"r:legacy","task_type":"KNOWLEDGE_GAP","entity_id":"dst:hoi-an",
          "entity":"Hội An","domain":"HISTORY","question":"Lịch sử Hội An"}
    ledger=ResearchCompletionLedger(tmp_path)
    ledger.mark(task,{"decision":"DONE","quality_state":"WAITING_FULL_ANSWER_RETEST"},
                {"status":"VERIFIED"})
    path=tmp_path/"data/acquisition"/worker.CAND.name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps({"items":[task]},ensure_ascii=False),encoding="utf8")
    first=worker.run_once([],sandbox_root=tmp_path)
    second=worker.run_once([],sandbox_root=tmp_path)
    assert first["task_count"]==second["task_count"]==0
    assert first["quality_review"]["count"]==second["quality_review"]["count"]==1
    item=second["quality_review"]["pending"][0]
    assert item["next_action"]=="RETEST_EXACT_PUBLISHED_ANSWER"
    assert item["execution_authorized"] is False
    assert item["source_read_authorized"] is False
    assert item["quality_gap_closed"] is False
    stored=json.loads(path.read_text(encoding="utf8"))
    assert stored["items"]==[]
    assert len(stored["quality_review"])==1
    ledger.mark(task,{"decision":"RESEARCH_AGAIN"},{"status":"CONFLICT"})
    third=worker.run_once([],sandbox_root=tmp_path)
    assert third["quality_review"]["count"]==0


def test_supervised_source_limits_survive_planning_and_adaptive_children(monkeypatch):
    from research_brain import ResearchBrain
    from source_research_engine import SourceResearchEngine
    parent={"question":"Ảnh Hội An","entity":"Hội An","entity_id":"dst:hoi-an","domain":"MEDIA",
            "review_lane":True,"review_source_allowlist":["wikidata"],
            "publication_authorized":False}
    planned,=ResearchBrain().plan([parent])
    assert planned["review_source_allowlist"]==["wikidata"]
    assert planned["publication_policy"]=="REVIEW_REQUIRED"
    assert planned["publication_authorized"] is False
    child,=AdaptiveResearchEngine().followups(planned,{"status":"CANDIDATE"},max_questions=1)
    next_task,=ResearchBrain().plan([child])
    assert next_task["review_only"] is True
    assert next_task["source_read_authorized"] is False
    assert next_task["review_source_allowlist"]==["wikidata"]
    engine=SourceResearchEngine()
    calls=[]
    _patch_source_keys(monkeypatch,lambda *a,**kw:["wikipedia","wikidata"])
    monkeypatch.setattr(engine,"_call",lambda source,*a:calls.append(source) or {"ok":False})
    engine.collect(planned)
    assert calls==["wikidata"]
    calls.clear()
    engine.collect({**parent,"review_source_allowlist":None})
    assert calls==[]


def test_supervised_coordinate_read_does_not_escape_allowlist(monkeypatch):
    import source_research_engine as mod
    monkeypatch.setattr(mod,"_catalog_coordinates",lambda name:(16.0,108.0,"PARENT_DESTINATION_CATALOG"))
    def deny(*a,**kw):
        raise AssertionError("unlisted geocode must not run")
    monkeypatch.setattr(mod,"geocode",deny)
    task={"entity":"Test point","question":"Weather","domain":"WEATHER",
          "review_lane":True,"review_source_allowlist":["open_meteo"]}
    assert mod._resolve_coordinates("Test point",task) is None
    engine=mod.SourceResearchEngine()
    _patch_source_keys(monkeypatch,lambda *a,**kw:["open_meteo"])
    monkeypatch.setattr(engine,"_call",deny)
    result=engine.collect(task)
    assert result["sources"]==[]
    assert {"source":"open_meteo","reason":"HOLD_EXACT_COORDINATES_OR_GEOCODER_ALLOWLIST"} in result["skipped_sources"]


def test_explicit_review_hold_cannot_be_overridden_by_old_curator_flags():
    from knowledge_claims import requires_curator_review
    base={"identity_resolution_status":"SAME_ENTITY_CONFIRMED","curator_approved_for_publication":True}
    assert not requires_curator_review(base)
    for field,value in (("publication_authorized",False),("review_only",True),
                        ("execution_authorized",False),("source_read_authorized",False),("review_lane",True)):
        assert requires_curator_review({**base,field:value})


def test_qualified_evidence_missing_period_or_unit_is_not_comparable():
    from evidence_engine import EvidenceEngine
    task={"domain":"ECONOMY","entity_id":"adm:48","unit":"visits","as_of":"2026-01-01"}
    row={"source":"wikipedia","entity_id":"adm:48","domain":"ECONOMY","value":"100"}
    eligible,rejected=EvidenceEngine.partition_task_observations(task,[row])
    assert not eligible and rejected[0]["reason"]=="MISSING_QUALIFIED_SCOPE"
    exact={**row,"unit":"visits","as_of":"2026-01-01"}
    assert EvidenceEngine.partition_task_observations(task,[exact])==([exact],[])
    assert EvidenceEngine.partition_task_observations(task,[{**exact,"unit":"people"}])[1][0]["reason"]=="WRONG_SCOPE"


def test_exact_craft_metadata_candidates_route_across_domain_without_claim_grants(tmp_path, monkeypatch):
    from official_authority_review import review_task
    from historical_province_references import GROUPS
    mapping={name:"adm:"+code for code,_,names in GROUPS for name in names}
    eid=mapping["Ninh Bình"]
    task={"entity_id":eid,"topic_id":"topic:25","domain":"ECONOMY"}
    from pathlib import Path
    if (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip() == "1.0.0":
        import json
        import reviewed_official_register_metadata as metadata
        assert review_task(task)["retained_candidate_metadata"] == []
        rows = [{"row_label": label, "subject": "QA fictional craft " + label,
                 "decision_number": "999999/QĐ-BVHTTDL", "decision_date": "2020-01-01",
                 "publisher_category": metadata.CATEGORY,
                 "historical_province": "Ninh Bình" if label == "316" else "Huế"}
                for label in ("289", "316", "433", "434")]
        # Pick another actual catalogue key only as an identity fixture;
        # all craft content is fictional and remains inside tmp_path.
        other = next(name for name, entity in mapping.items() if entity != eid)
        for row in rows:
            if row["row_label"] != "316":
                row["historical_province"] = other
        packet = tmp_path / "qa-candidate.json"
        packet.write_text(json.dumps({"schema": "official-craft-candidate-metadata-v1",
            "source_url": metadata.SOURCE, "checked_on": "2026-12-15",
            "publication_authorized": False, "automatic_collection": False,
            "records": rows}))
        monkeypatch.setattr(metadata, "CANDIDATE_PACKET", packet)
        monkeypatch.setattr(metadata, "PACKET", tmp_path / "missing-reviewed.json")
    report=review_task(task)
    rows=report["retained_candidate_metadata"]
    assert any(r["metadata"]["row_label"]=="316" for r in rows)
    assert rows==review_task({**task,"domain":"CULTURE"})["retained_candidate_metadata"]
    assert all(not r["claim_verified"] and not r["publication_authorized"] for r in rows)
    assert not review_task({**task,"topic_id":"topic:31"})["retained_candidate_metadata"]


def test_worker_retains_source_allowlist_and_publication_hold():
    from continuous_learning_worker import _carry_review_fields
    task=_carry_review_fields({},{"review_lane":True,"review_source_allowlist":["wikipedia"],
                                   "publication_authorized":False})
    assert task["review_source_allowlist"]==["wikipedia"]
    assert task["review_lane"] is True and task["publication_authorized"] is False
    assert task["publication_policy"]=="REVIEW_REQUIRED"
    assert _carry_review_fields({},{"review_source_allowlist":None})["review_source_allowlist"]==[]


def test_direct_collector_respects_negative_read_permissions(monkeypatch):
    from source_research_engine import SourceResearchEngine
    engine=SourceResearchEngine()
    def deny(*a,**kw):
        raise AssertionError("held task must not call a provider")
    monkeypatch.setattr(engine,"_call",deny)
    monkeypatch.setattr(engine,"_collect_integrated_article_review",deny)
    for k,v in (("review_only",True),("execution_authorized",False),("source_read_authorized",False)):
        for extra in ({},{"integrated_review_case":{}},{"research_alternate_source":"wikipedia"}):
            result=engine.collect({"entity":"Hội An","domain":"CULTURE",k:v,**extra})
            assert result["sources"]==[] and not result["execution_ok"]
            assert result["reference_review"]["status"]=="HOLD_EXPLICIT_RESEARCH_PERMISSION"


def test_duplicate_queue_task_keeps_restrictive_authority_in_both_orders():
    from continuous_learning_worker import _merge_queue_restrictions
    held = {"review_lane": True, "review_source_allowlist": ["wikipedia", "wikidata"],
            "review_only": True, "source_read_authorized": False, "publication_authorized": False}
    other = {"review_source_allowlist": ["wikidata", "openverse"],
             "source_read_authorized": True, "publication_authorized": True}
    for a,b in ((held,other),(other,held)):
        result = _merge_queue_restrictions(a,b)
        assert result["review_source_allowlist"] == ["wikidata"]
        assert result["source_read_authorized"] is False
        assert result["publication_authorized"] is False
        assert result["review_only"] is True
        assert result["curator_approved_for_publication"] is False
        assert result["publication_policy"] == "REVIEW_REQUIRED"
    assert _merge_queue_restrictions(held, {})["review_source_allowlist"] == ["wikipedia", "wikidata"]
    assert _merge_queue_restrictions(held, {"review_source_allowlist": None})["review_source_allowlist"] == []


def test_alternate_collector_cannot_bypass_supervised_allowlist(monkeypatch):
    from source_research_engine import SourceResearchEngine
    engine = SourceResearchEngine()
    def deny(*a, **kw):
        raise AssertionError("unlisted alternate must not reach network")
    monkeypatch.setattr(engine, "_collect_alternate_reference", deny)
    for selection in ({"research_alternate_source":"wikidata"},
                      {"research_reference_review":{"source_id":"wikidata","reference_id":"Q1"}}):
        for allowed in ([], ["wikipedia"], None, ["wikidata", None]):
            result = engine.collect({**selection, "review_lane":True,"review_source_allowlist":allowed})
            assert result["reference_review"]["status"] == "HOLD_SOURCE_ALLOWLIST"
            assert not result["execution_ok"] and not result["sources"]


def test_worker_returned_tasks_keep_persisted_restrictions(monkeypatch,tmp_path):
    import json
    import continuous_learning_worker as worker
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT",str(tmp_path))
    task={"task_type":"KNOWLEDGE_GAP","entity":"Hội An","entity_id":"dst:hoi-an",
          "place":"Hội An","domain":"CULTURE","question":"Phong tục Hội An",
          "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False,
          "review_lane":True,"review_source_allowlist":["wikipedia","wikidata"],
          "confidence":"LOW","data_status":"UNKNOWN"}
    first=worker.run_once([task],sandbox_root=tmp_path)
    assert first["task_count"]==1
    path=tmp_path/"data/acquisition"/worker.CAND.name
    stored=json.loads(path.read_text(encoding="utf8"))
    stored["items"][0]["review_source_allowlist"]=["wikidata"]
    stored["items"][0]["source_read_authorized"]=False
    path.write_text(json.dumps(stored,ensure_ascii=False),encoding="utf8")
    second=worker.run_once([task],sandbox_root=tmp_path)
    assert second["task_count"]==1
    returned=second["tasks"][0]
    assert returned["source_read_authorized"] is False
    assert returned["review_source_allowlist"]==["wikidata"]
    saved=json.loads(path.read_text(encoding="utf8"))["items"]
    assert len(saved)==1 and saved[0]==returned
