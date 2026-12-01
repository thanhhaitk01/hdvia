from pathlib import Path
from evidence_engine import EvidenceEngine
from knowledge_promotion_engine import KnowledgePromotionEngine
from source_independence_engine import SourceIndependenceEngine
from verification_policy_engine import VerificationPolicyEngine
from intelligence_orchestrator import IntelligenceOrchestrator


def test_same_family_is_not_independent():
    e=EvidenceEngine()
    obs=[{"claim_key":"x","source":"wikipedia","source_family":"wikimedia","value":"A","confidence":.8},
         {"claim_key":"x","source":"wikidata","source_family":"wikimedia","value":"A","confidence":.9}]
    r=e.assess(obs,"HISTORY")
    assert r["source_families"]==1
    assert r["status"]!="VERIFIED"


def test_two_independent_families_verify():
    e=EvidenceEngine()
    obs=[{"claim_key":"x","source":"wikipedia","source_family":"wikimedia","value":"A","confidence":.8},
         {"claim_key":"x","source":"openstreetmap","source_family":"osm","value":"A","confidence":.8}]
    r=e.assess(obs,"GENERAL")
    assert r["source_families"]==2
    assert r["status"]=="VERIFIED"


def test_promotion_keeps_full_provenance(tmp_path):
    p=KnowledgePromotionEngine(tmp_path)
    e={"status":"VERIFIED","confidence":.91,"evidence_grade":"MULTI_FAMILY","source_family_names":["wikimedia","official"],"selected":{"source":"wikipedia","value":"A"},"evidence":[{"source":"wikipedia","value":"A"},{"source":"official","value":"A"}]}
    r=p.promote({"entity":"X","question":"Q"},e)
    assert r["promoted"] and len(r["record"]["sources"])==2
    assert len(r["record"]["provenance"])==2


def test_verified_promotion_is_idempotent(tmp_path):
    p=KnowledgePromotionEngine(tmp_path)
    task={"entity":"X","question":"Q"}
    e={"status":"VERIFIED","confidence":.91,"evidence_grade":"MULTI_FAMILY",
       "source_family_names":["wikimedia","official"],
       "selected":{"source":"wikipedia","value":"A"},
       "evidence":[{"source":"wikipedia","value":"A"},{"source":"official","value":"A"}]}
    first=p.promote(task,e)
    second=p.promote(task,e)
    assert first["reason"]=="CREATED"
    assert second["promoted"] is False
    assert second["reason"]=="ALREADY_CURRENT"
    assert len(list((tmp_path/"data"/"warehouse"/"validated_knowledge.jsonl").read_text().splitlines()))==1


def test_policy_requires_more_for_history():
    p=VerificationPolicyEngine()
    assert p.decide("HISTORY",.9,1,0)["decision"]=="CANDIDATE"
    assert p.decide("HISTORY",.9,2,0)["decision"]=="VERIFIED"


def test_orchestrator_2_2_sync_loop(tmp_path):
    o=IntelligenceOrchestrator(tmp_path)
    cycle={"research":{"tasks":[{"task_id":"t1","entity":"Test","question":"Q","domain":"GENERAL"}]}}
    o.collector.collect=lambda task,limit=5:{"ok":True,"observations":[
      {"claim_key":"Test|Q","entity":"Test","question":"Q","source":"wikipedia","source_family":"wikimedia","value":"A","confidence":.9},
      {"claim_key":"Test|Q","entity":"Test","question":"Q","source":"openstreetmap","source_family":"osm","value":"A","confidence":.9}],"sources":[],"skipped_sources":[]}
    r=o.execute_research_cycle(cycle,max_tasks=1)
    assert r["version"]=="2.4.1"
    assert r["verified_claims"]==1
    assert r["promoted_claims"]==1
    assert r["knowledge_sync_events"]==2
    assert r["loop_state"].startswith("RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC")


def test_knowledge_event_publish_is_idempotent(tmp_path):
    from knowledge_event_bus import KnowledgeEventBus
    bus=KnowledgeEventBus(tmp_path)
    payload={"knowledge_id":"k1","entity":"X","claim":"A"}
    first=bus.publish("KNOWLEDGE_VERIFIED",payload)
    second=bus.publish("KNOWLEDGE_VERIFIED",payload)
    assert first["event_id"]==second["event_id"]
    assert len((tmp_path/"data"/"warehouse"/"knowledge_events.jsonl").read_text().splitlines())==1


def test_continuous_learning_candidate_dedupes_repeated_task(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    records=[{"question":"Q","answer":"","confidence":0.2,"domain":"HISTORY","user_demand":1.0}]
    first=worker.run_once(records)
    second=worker.run_once(records)
    assert first["task_count"]==1
    assert second["task_count"]==1
    items=worker.load(worker.CAND, {}).get("items", [])
    assert len(items)==1
    assert items[0]["task_key"].startswith("gap:")


def test_orchestrator_skips_already_verified_static_task(tmp_path):
    o=IntelligenceOrchestrator(tmp_path)
    task={"task_id":"t1","entity":"Test","question":"Who founded Test?","domain":"HISTORY"}
    o.promoter.promote(task, {
        "status":"VERIFIED","confidence":.95,"evidence_grade":"MULTI_FAMILY",
        "source_family_names":["wikimedia","official"],
        "selected":{"source":"wikipedia","value":"Founder A"},
        "evidence":[{"source":"wikipedia","value":"Founder A"},{"source":"official","value":"Founder A"}]
    })
    called={"n":0}
    def fail_pipeline(*args,**kwargs):
        called["n"] += 1
        raise AssertionError("verified static task must not be researched again")
    import intelligence_orchestrator as module
    original=module.run_internet_pipeline
    module.run_internet_pipeline=fail_pipeline
    try:
        r=o.execute_research_cycle({"research":{"tasks":[task]}},max_tasks=1)
    finally:
        module.run_internet_pipeline=original
    assert r["executed_tasks"]==0
    assert r["scheduled_tasks"]==1
    assert r["skipped_verified_tasks"]==1
    assert called["n"]==0
