from pathlib import Path
import json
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
    assert r["version"]=="2.4.2"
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


def test_knowledge_sync_receipt_is_idempotent(tmp_path):
    from knowledge_sync_engine import KnowledgeSyncEngine
    bus_event={"event_id":"evt:test","type":"KNOWLEDGE_VERIFIED",
               "payload":{"knowledge_id":"k1","entity":"X","domain":"GENERAL"},
               "created_at":"2026-01-01T00:00:00Z"}
    engine=KnowledgeSyncEngine(tmp_path)
    engine._propagate(bus_event)
    engine._propagate(bus_event)
    out=tmp_path/"data"/"warehouse"/"downstream_propagation_receipts.jsonl"
    assert len(out.read_text().splitlines())==1
    assert json.loads(out.read_text().splitlines()[0])["receipt_id"]=="rcpt:evt:test"


def test_self_qa_detects_duplicate_ids(tmp_path):
    import json
    import self_qa_engine as qa
    path=tmp_path/"data"/"warehouse"/"knowledge_events.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"event_id":"evt:1"})+"\n"+json.dumps({"event_id":"evt:1"})+"\n")
    original=qa.ROOT
    qa.ROOT=tmp_path
    try:
        result=qa.audit_unique_ids(path,"event_id")
    finally:
        qa.ROOT=original
    assert result["duplicates"]==1
    assert result["passed"] is False



def test_continuous_learning_skips_matching_verified_static_gap(tmp_path, monkeypatch):
    import json
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    verified = tmp_path/"data"/"warehouse"/"validated_knowledge.jsonl"
    verified.parent.mkdir(parents=True)
    verified.write_text(json.dumps({
        "status":"VERIFIED","entity":"Hue","question":"Hue có những điểm tham quan nào?"
    }) + "\n")
    result = worker.run_once([{
        "entity":"Hue","question":"Hue có những điểm tham quan nào?",
        "answer":"","confidence":0.2,"domain":"TOURISM"
    }])
    assert result["task_count"] == 0
    assert result["skipped_verified_tasks"] == 1


def test_continuous_learning_keeps_temporal_gap_refreshable(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    verified = tmp_path/"data"/"warehouse"/"validated_knowledge.jsonl"
    verified.parent.mkdir(parents=True)
    verified.write_text('{"status":"VERIFIED","entity":"Hue","question":"Thời tiết Huế hôm nay thế nào?"}\n')
    result = worker.run_once([{
        "entity":"Hue","question":"Thời tiết Huế hôm nay thế nào?",
        "answer":"","confidence":0.2,"domain":"WEATHER"
    }])
    assert result["task_count"] == 1
    assert result["skipped_verified_tasks"] == 0


def test_continuous_learning_does_not_cross_entity_suppress_verified_gap(tmp_path, monkeypatch):
    import json
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    verified = tmp_path/"data"/"warehouse"/"validated_knowledge.jsonl"
    verified.parent.mkdir(parents=True)
    verified.write_text(json.dumps({
        "status":"VERIFIED","entity":"Hue","question":"Có những điểm tham quan nổi bật nào?"
    }) + "\n")
    result = worker.run_once([{
        "entity":"Da Nang","question":"Có những điểm tham quan nổi bật nào?",
        "answer":"","confidence":0.2,"domain":"TOURISM"
    }])
    assert result["task_count"] == 1
    assert result["skipped_verified_tasks"] == 0



def test_autonomous_learning_memory_is_idempotent(tmp_path):
    from autonomous_learning_memory import AutonomousLearningMemory
    memory=AutonomousLearningMemory(tmp_path)
    task={"entity":"Hue","question":"Hue có những điểm tham quan nào?","domain":"TOURISM"}
    evaluation={"decision":"DONE"}
    stats={"source_count":2,"source_families":2,"status":"VERIFIED"}
    first=memory.remember(task,evaluation,stats)
    second=memory.remember(task,evaluation,stats)
    assert first["memory_id"] == second["memory_id"]
    assert second.get("idempotent") is True
    path=tmp_path/"data"/"warehouse"/"research_memory.jsonl"
    assert len(path.read_text(encoding="utf8").splitlines()) == 1


def test_autonomous_learning_memory_allows_decision_transition(tmp_path):
    from autonomous_learning_memory import AutonomousLearningMemory
    memory=AutonomousLearningMemory(tmp_path)
    task={"entity":"Hue","question":"Hue có những điểm tham quan nào?","domain":"TOURISM"}
    first=memory.remember(task,{"decision":"RESEARCH_AGAIN"},{"source_count":1})
    second=memory.remember(task,{"decision":"DONE"},{"source_count":2})
    assert first["memory_id"] != second["memory_id"]
    assert len((tmp_path/"data"/"warehouse"/"research_memory.jsonl").read_text(encoding="utf8").splitlines()) == 2


def test_research_completion_ledger_is_idempotent(tmp_path):
    from research_completion_ledger import ResearchCompletionLedger
    ledger=ResearchCompletionLedger(tmp_path)
    task={"task_id":"t1","entity":"Hue","question":"Hue có những điểm tham quan nào?","domain":"TOURISM"}
    evidence={"status":"VERIFIED","independent_sources":2,"source_families":2}
    first=ledger.mark(task,{"decision":"DONE"},evidence)
    second=ledger.mark(task,{"decision":"DONE"},evidence)
    assert first["completion_id"] == second["completion_id"]
    assert second.get("idempotent") is True
    path=tmp_path/"data"/"warehouse"/"research_completion_ledger.jsonl"
    assert len(path.read_text(encoding="utf8").splitlines()) == 1
    assert ledger.is_completed(task) is True


def test_orchestrator_writes_completion_ledger_for_done_task(tmp_path):
    o=IntelligenceOrchestrator(tmp_path)
    cycle={"research":{"tasks":[{"task_id":"t1","entity":"Test","question":"Q","domain":"GENERAL"}]}}
    o.collector.collect=lambda task,limit=5:{"ok":True,"observations":[
      {"claim_key":"Test|Q","entity":"Test","question":"Q","source":"wikipedia","source_family":"wikimedia","value":"A","confidence":.9},
      {"claim_key":"Test|Q","entity":"Test","question":"Q","source":"openstreetmap","source_family":"osm","value":"A","confidence":.9}],"sources":[],"skipped_sources":[]}
    r=o.execute_research_cycle(cycle,max_tasks=1)
    assert r["verified_claims"] == 1
    path=tmp_path/"data"/"warehouse"/"research_completion_ledger.jsonl"
    rows=[json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]
    assert len(rows) == 1
    assert rows[0]["decision"] == "DONE"
    assert rows[0]["status"] == "COMPLETED"


def test_continuous_learning_suppresses_completed_research_task(tmp_path, monkeypatch):
    import json
    import continuous_learning_worker as worker
    from research_completion_ledger import ResearchCompletionLedger
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    task={"entity":"Hue","question":"Hue có những điểm tham quan nào?","domain":"TOURISM"}
    ResearchCompletionLedger(tmp_path).mark(task,{"decision":"DONE"},{"status":"VERIFIED","independent_sources":2,"source_families":2})
    result=worker.run_once([{**task,"answer":"","confidence":0.2}])
    assert result["task_count"] == 0
    assert result["skipped_completed_tasks"] == 1
    assert result["skipped_verified_tasks"] == 0


def test_research_again_is_not_marked_completed(tmp_path):
    from research_completion_ledger import ResearchCompletionLedger
    ledger=ResearchCompletionLedger(tmp_path)
    task={"entity":"Hue","question":"Q","domain":"HISTORY"}
    row=ledger.mark(task,{"decision":"RESEARCH_AGAIN"},{"status":"CONFLICT"})
    assert row["status"] == "OPEN"
    assert ledger.is_completed(task) is False


def test_self_qa_detects_duplicate_completion_ids(tmp_path):
    import json
    import self_qa_engine as qa
    path=tmp_path/"data"/"warehouse"/"research_completion_ledger.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"completion_id":"rc:1"})+"\n"+json.dumps({"completion_id":"rc:1"})+"\n")
    original=qa.ROOT
    qa.ROOT=tmp_path
    try:
        result=qa.audit_unique_ids(path,"completion_id")
    finally:
        qa.ROOT=original
    assert result["duplicates"] == 1
    assert result["passed"] is False


def test_orchestrator_health_loads_only_canonical_verified_knowledge(tmp_path):
    from intelligence_orchestrator import IntelligenceOrchestrator
    path=tmp_path/"data"/"warehouse"/"validated_knowledge.jsonl"
    path.parent.mkdir(parents=True)
    rows=[
        {"knowledge_id":"k1","entity_id":"e1","entity":"Hue","question":"History?","value":"Verified fact","status":"VERIFIED","source":"official"},
        {"knowledge_id":"k2","entity_id":"e1","entity":"Hue","question":"Unverified?","value":"Candidate fact","status":"CANDIDATE","source":"unverified"},
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows)+"\nnot-json\n",encoding="utf-8")
    result=IntelligenceOrchestrator(tmp_path).health()["knowledge_health"]
    assert result["records"] == 1
    assert result["verification"] == 1.0
    assert result["provenance"] == 1.0
    assert result["source"] == "validated_knowledge.jsonl"
    assert result["warehouse_file_exists"] is True


def test_orchestrator_health_reports_missing_verified_warehouse(tmp_path):
    from intelligence_orchestrator import IntelligenceOrchestrator
    result=IntelligenceOrchestrator(tmp_path).health()["knowledge_health"]
    assert result["records"] == 0
    assert result["overall"] == 0.0
    assert result["warehouse_file_exists"] is False


def test_source_observation_uses_registry_trust_as_prior():
    from source_research_engine import SourceResearchEngine
    from source_registry import SOURCES
    row=SourceResearchEngine._observation("wikipedia","Hue","History?",{"data":{"summary":"x"}})
    assert row["confidence"] == SOURCES["wikipedia"]["trust"]
    assert row["source_trust"] == SOURCES["wikipedia"]["trust"]
    assert row["value"] == {"summary":"x"}


def test_registry_trust_does_not_bypass_independent_family_policy():
    from source_research_engine import SourceResearchEngine
    from evidence_engine import EvidenceEngine
    wiki=SourceResearchEngine._observation("wikipedia","Hue","History?",{"data":"fact"})
    wikidata=SourceResearchEngine._observation("wikidata","Hue","History?",{"data":"fact"})
    result=EvidenceEngine().assess([wiki,wikidata],"HISTORY")
    assert result["source_families"] == 1
    assert result["status"] != "VERIFIED"
