import pytest
import json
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


@pytest.mark.usefixtures("model_research_stop")
def test_orchestrator_2_2_sync_loop(tmp_path):
    o=IntelligenceOrchestrator(tmp_path)
    cycle={"research":{"tasks":[{"task_id":"t1","entity":"Test","question":"Q","domain":"GENERAL"}]}}
    o.collector.collect=lambda task,limit=5:{"ok":True,"observations":[
      {"claim_key":"Test|Q","entity":"Test","question":"Q","source":"wikipedia","source_family":"wikimedia","value":"A","confidence":.9},
      {"claim_key":"Test|Q","entity":"Test","question":"Q","source":"openstreetmap","source_family":"osm","value":"A","confidence":.9}],"sources":[],"skipped_sources":[]}
    r=o.execute_research_cycle(cycle,max_tasks=1)
    # Current orchestrator release; keep all sync and promotion assertions.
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


@pytest.mark.usefixtures("model_research_stop")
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
    path.write_text(json.dumps({"event_id":"evt:1","type":"CREATED"})+"\n"+json.dumps({"event_id":"evt:1","type":"UPDATED"})+"\n")
    original=qa.ROOT
    qa.ROOT=tmp_path
    try:
        result=qa.audit_unique_ids(path,"event_id")
    finally:
        qa.ROOT=original
    assert result["duplicates"]==1
    assert result["passed"] is False



@pytest.mark.usefixtures("model_research_stop")
def test_continuous_learning_skips_matching_verified_static_gap(tmp_path, monkeypatch):
    import json
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    verified = tmp_path/"data"/"warehouse"/"validated_knowledge.jsonl"
    verified.parent.mkdir(parents=True)
    verified.write_text(json.dumps({
        "knowledge_id":"qa:hue-attractions","status":"VERIFIED","entity":"Hue",
        "entity_id":"qa:hue","topic_id":"topic:36","domain":"TOURISM",
        "question":"Hue có những điểm tham quan nào?",
        "value":"Synthetic approved QA fact",
        "sources":["https://example.invalid/qa"],
        "provenance":[{"url":"https://example.invalid/qa","source":"QA","locator":"fixture:1"}]
    }) + "\n")
    result = worker.run_once([{
        "entity":"Hue","entity_id":"qa:hue","question":"Hue có những điểm tham quan nào?",
        "answer":"","confidence":0.2,"domain":"TOURISM"
    }])
    assert result["task_count"] == 0
    assert result["skipped_verified_tasks"] == 1


@pytest.mark.usefixtures("model_research_stop")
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


@pytest.mark.usefixtures("model_research_stop")
def test_continuous_learning_does_not_cross_entity_suppress_verified_gap(tmp_path, monkeypatch):
    import json
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path/"state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path/"candidates.json")
    verified = tmp_path/"data"/"warehouse"/"validated_knowledge.jsonl"
    verified.parent.mkdir(parents=True)
    verified.write_text(json.dumps({
        "knowledge_id":"qa:hue-other","status":"VERIFIED","entity":"Hue",
        "entity_id":"qa:hue","topic_id":"topic:36","domain":"TOURISM",
        "question":"Có những điểm tham quan nổi bật nào?",
        "value":"Synthetic approved QA fact",
        "sources":["https://example.invalid/qa"],
        "provenance":[{"url":"https://example.invalid/qa","source":"QA","locator":"fixture:1"}]
    }) + "\n")
    result = worker.run_once([{
        "entity":"Da Nang","entity_id":"qa:da-nang","question":"Có những điểm tham quan nổi bật nào?",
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


@pytest.mark.usefixtures("model_research_stop")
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


@pytest.mark.usefixtures("model_research_stop")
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
    path.write_text(json.dumps({"completion_id":"rc:1","decision":"DONE"})+"\n"+json.dumps({"completion_id":"rc:1","decision":"RETRY"})+"\n")
    original=qa.ROOT
    qa.ROOT=tmp_path
    try:
        result=qa.audit_unique_ids(path,"completion_id")
    finally:
        qa.ROOT=original
    assert result["duplicates"] == 1
    assert result["passed"] is False

@pytest.mark.usefixtures("model_research_stop")
def test_continuous_learning_preserves_distinct_identities_and_dedupes_before_cap(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    from research_completion_ledger import ResearchCompletionLedger
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path / "candidates.json")
    monkeypatch.setenv("HDVIA_LEARNING_TASK_CAP", "2")
    base = {"entity": "Tên trùng", "question": "Lịch sử hình thành?", "domain": "HISTORY",
            "answer": "", "confidence": 0.2}
    a = dict(base, entity_id="qa:a")
    b = dict(base, entity_id="qa:b")
    result = worker.run_once([a, a, a, b])
    assert result["task_count"] == 2
    assert {t["entity_id"] for t in result["tasks"]} == {"qa:a", "qa:b"}
    assert len({t["task_key"] for t in result["tasks"]}) == 2
    assert len(worker.load(worker.CAND, {})["items"]) == 2
    ledger = ResearchCompletionLedger(tmp_path)
    ledger.mark(a, {"decision": "DONE"}, {"status": "VERIFIED"})
    result = worker.run_once([a, b])
    assert result["skipped_completed_tasks"] == 1
    assert [t["entity_id"] for t in result["tasks"]] == ["qa:b"]
    assert result["policy"] == "CANDIDATE_ONLY"
    assert [t["entity_id"] for t in worker.load(worker.CAND, {})["items"]] == ["qa:b"]


@pytest.mark.usefixtures("model_research_stop")
def test_completed_temporal_task_remains_refreshable(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    from research_completion_ledger import ResearchCompletionLedger
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path / "candidates.json")
    task = {"entity": "Huế", "question": "Thời tiết Huế hôm nay?", "domain": "WEATHER",
            "answer": "", "confidence": 0.2}
    ResearchCompletionLedger(tmp_path).mark(task, {"decision": "DONE"}, {"status": "VERIFIED"})
    result = worker.run_once([task])
    assert result["task_count"] == 1 and result["skipped_completed_tasks"] == 0

@pytest.mark.usefixtures("model_research_stop")
def test_continuous_learning_preserves_explicit_review_holds(tmp_path, monkeypatch):
    import continuous_learning_worker as worker
    from knowledge_claims import requires_curator_review
    from research_completion_ledger import ResearchCompletionLedger
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path / "candidates.json")
    monkeypatch.setenv("HDVIA_LEARNING_TASK_CAP", "20")
    base = {"entity_id": "qa:site", "entity": "Điểm mẫu",
            "question": "Danh mục công trình thành phần?", "domain": "GENERAL"}
    ResearchCompletionLedger(tmp_path).mark(base, {"decision": "DONE"}, {"status": "VERIFIED"})
    held = [{**base, marker: value} for marker, value in (
        ("publication_policy", "REVIEW_REQUIRED"),
        ("publication_status", "REVIEW_REQUIRED"),
        ("candidate_status", "CANDIDATE"),
        ("curator_approved_for_publication", False),
    )]
    result = worker.run_once([base, *held])
    assert result["skipped_completed_tasks"] == 1
    assert len(result["tasks"]) == len(held)
    assert all(requires_curator_review(t) for t in result["tasks"])
    assert len({t["task_key"] for t in result["tasks"]}) == len(held)
    stored = worker.load(worker.CAND, {})["items"]
    assert all(requires_curator_review(t) for t in stored)
    assert len(worker.run_once(held)["tasks"]) == len(held)
    refresh = {"task_type": "KNOWLEDGE_REFRESH", "knowledge_key": "qa:site"}
    marked_refresh = worker._carry_review_fields(dict(refresh), held[0])
    assert requires_curator_review(marked_refresh)
    assert worker._task_key(marked_refresh) != worker._task_key(refresh)
    assert result["policy"] == "CANDIDATE_ONLY"


@pytest.mark.usefixtures("model_research_stop")
def test_continuous_learning_accepts_micro_site_review_batch_in_isolation(tmp_path, monkeypatch):
    import pytest
    import continuous_learning_worker as worker
    from journey_engine.micro_site_review import build_review_queue, learning_batch
    from knowledge_claims import requires_curator_review
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path / "candidates.json")
    monkeypatch.setenv("HDVIA_LEARNING_TASK_CAP", "100")
    report = build_review_queue(["Đại Nội Huế", "Phố cổ Hội An"])
    assert report["task_count"] == 16
    first = learning_batch(report, limit=10)
    last = learning_batch(report, offset=first["next_offset"], limit=10)
    assert first["count"] == 10 and last["count"] == 6 and last["next_offset"] is None
    records = first["records"] + last["records"]
    assert len({r["candidate_id"] for r in records}) == 16
    assert all(requires_curator_review(r) for r in records)
    assert all(r["question"].startswith(r["entity"] + ": ") and r["required_evidence"] for r in records)
    assert all("value" not in r and "sources" not in r for r in records)
    result = worker.run_once(records)
    assert result["task_count"] == 16
    assert result["policy"] == "CANDIDATE_ONLY"
    assert all(requires_curator_review(t) and t["research_field"] and t["site_key"]
               and t["preferred_sources"] and t["required_evidence"] for t in result["tasks"])
    assert {t["candidate_id"] for t in worker.load(worker.CAND, {})["items"]} == {r["candidate_id"] for r in records}
    assert not (tmp_path / "data" / "warehouse" / "validated_knowledge.jsonl").exists()
    assert learning_batch(report, offset=16)["records"] == []
    for kwargs in ({"offset": -1}, {"offset": 17}, {"limit": 0}, {"limit": 101}):
        with pytest.raises(ValueError):
            learning_batch(report, **kwargs)
    for bad in ({**report, "policy": "AUTO_PUBLISH"},
                {**report, "tasks": [{**report["tasks"][0], "publication_policy": "APPROVED"}] + report["tasks"][1:]},
                {**report, "tasks": [report["tasks"][0]] + report["tasks"][:-1]}):
        with pytest.raises(ValueError):
            learning_batch(bad)


@pytest.mark.usefixtures("model_research_stop")
def test_continuous_learning_full_micro_site_inventory(tmp_path, monkeypatch):
    import json
    from collections import Counter
    import continuous_learning_worker as worker
    from journey_engine.micro_site_review import registry_review_queue, learning_batch, REVIEW_FIELDS
    from knowledge_claims import requires_curator_review
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path / "candidates.json")
    monkeypatch.setenv("HDVIA_LEARNING_TASK_CAP", "100")
    report = registry_review_queue()
    assert report["site_count"] >= 93
    assert report["task_count"] == report["site_count"] * len(REVIEW_FIELDS)
    expected = {t["task_key"]: t for t in report["tasks"]}
    assert len(expected) == report["task_count"]
    offset = 0
    sizes = []
    while offset is not None:
        batch = learning_batch(report, offset=offset, limit=100)
        result = worker.run_once(batch["records"])
        assert result["task_count"] == batch["count"] <= 100
        assert result["policy"] == "CANDIDATE_ONLY"
        assert all(requires_curator_review(t) for t in result["tasks"])
        sizes.append(batch["count"])
        offset = batch["next_offset"]
    assert sum(sizes) == report["task_count"]
    stored = worker.load(worker.CAND, {})["items"]
    assert len(stored) == len(expected)
    assert {t["candidate_id"] for t in stored} == set(expected)
    assert len({t["task_key"] for t in stored}) == len(expected)
    for task in stored:
        original = expected[task["candidate_id"]]
        assert task["site_key"] == original["site_key"]
        assert task["entity_id"] == original["entity_id"]
        assert task["research_field"] == original["field"]
        assert task["required_evidence"] == original["required_evidence"]
        assert task["preferred_sources"] == original["preferred_sources"]
        assert requires_curator_review(task)
    assert set(Counter(t["research_field"] for t in stored).values()) == {report["site_count"]}
    # Replay the first batch without creating additional candidates or publishing.
    worker.run_once(learning_batch(report, limit=100)["records"])
    replayed = worker.load(worker.CAND, {})["items"]
    assert {t["task_key"] for t in replayed} == {t["task_key"] for t in stored}
    assert len(replayed) == len(stored)
    assert all(requires_curator_review(t) for t in replayed)
    assert not (tmp_path / "data" / "warehouse" / "validated_knowledge.jsonl").exists()
    print("HDVIA_MICRO_SITE_BATCH_QA", json.dumps({
        "sites": report["site_count"], "tasks": len(expected),
        "batch_sizes": sizes, "stored": len(stored),
        "review_holds": sum(requires_curator_review(t) for t in stored),
        "replay_duplicates": len(replayed) - len(stored),
        "publication_writes": 0,
    }))


@pytest.mark.usefixtures("model_research_stop")
def test_continuous_learning_transport_facility_inventory(tmp_path, monkeypatch):
    import pytest
    import continuous_learning_worker as worker
    from journey_engine.transport_site_review import inventory_from_candidates, learning_batch
    from knowledge_claims import requires_curator_review
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path / "candidates.json")
    monkeypatch.setenv("HDVIA_LEARNING_TASK_CAP", "100")
    report = inventory_from_candidates([
        {"candidate_id": "qa:a", "canonical_name_candidate": "Sân bay Mẫu"},
        {"candidate_id": "qa:b", "canonical_name_candidate": "Sân bay Mẫu"},
        {"candidate_id": "qa:c", "canonical_name_candidate": "Ga Mẫu"},
    ])
    first = learning_batch(report, limit=10)
    last = learning_batch(report, offset=first["next_offset"], limit=10)
    assert first["count"] == 10 and last["count"] == 8 and last["next_offset"] is None
    records = first["records"] + last["records"]
    assert len({r["candidate_id"] for r in records}) == 18
    assert all(requires_curator_review(r) and r["entity_id"] is None for r in records)
    assert all("lat" not in r and "lon" not in r and "value" not in r for r in records)
    for batch in (first, last, first):
        result = worker.run_once(batch["records"])
        assert result["task_count"] == batch["count"]
        assert result["policy"] == "CANDIDATE_ONLY"
        assert all(requires_curator_review(t) and t["required_evidence"] for t in result["tasks"])
    stored = worker.load(worker.CAND, {})["items"]
    assert len(stored) == 18
    assert {t["site_key"] for t in stored} == {"qa:a", "qa:b", "qa:c"}
    assert {t["candidate_id"] for t in stored} == {r["candidate_id"] for r in records}
    assert all(requires_curator_review(t) and t["entity_id"] is None for t in stored)
    assert not (tmp_path / "data" / "warehouse" / "validated_knowledge.jsonl").exists()
    for args in ({"limit": 101}, {"offset": 19}, {"offset": -1}):
        with pytest.raises(ValueError):
            learning_batch(report, **args)
    for bad in ({**report, "policy": "AUTO_PUBLISH"},
                {**report, "sites": [{**report["sites"][0], "lat": 16.0}] + report["sites"][1:]},
                {**report, "tasks": [{**report["tasks"][0], "label": "Ga khác"}] + report["tasks"][1:]},
                {**report, "tasks": report["tasks"][1:], "task_count": 17}):
        with pytest.raises(ValueError):
            learning_batch(bad)

def test_continuous_learning_full_transport_source_inventory(tmp_path, monkeypatch, synthetic_transport_inventory, model_research_stop):
    import json
    import continuous_learning_worker as worker
    from journey_engine.transport_site_review import registry_transport_inventory, learning_batch, FIELDS
    from knowledge_claims import requires_curator_review
    monkeypatch.setattr(worker, "BASE", tmp_path)
    monkeypatch.setattr(worker, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(worker, "CAND", tmp_path / "candidates.json")
    monkeypatch.setenv("HDVIA_LEARNING_TASK_CAP", "100")
    report = registry_transport_inventory()
    source_sites = [site for site in report["sites"] if site["candidate_id"].startswith("transport-lead:")]
    assert len(source_sites) == 79
    assert {site["facility_type_hint"] for site in source_sites} == {"AIRPORT", "RAIL_STATION", "WATER_TERMINAL", "BUS_TERMINAL"}
    assert all(site["source_reference"]["url"].startswith("https://") and not site["route_ready"]
               and site["lat"] is None and site["lon"] is None for site in source_sites)
    expected = {"transport-review:" + t["task_key"] for t in report["tasks"]}
    assert len(expected) == report["site_count"] * len(FIELDS)
    offset, sizes = 0, []
    while offset is not None:
        batch = learning_batch(report, offset=offset)
        outcome = worker.run_once(batch["records"])
        assert outcome["task_count"] == batch["count"] <= 100
        assert all(requires_curator_review(t) and t["entity_id"] is None for t in outcome["tasks"])
        sizes.append(batch["count"])
        offset = batch["next_offset"]
    worker.run_once(learning_batch(report)["records"])
    stored = worker.load(worker.CAND, {})["items"]
    assert len(stored) == len(expected)
    assert {t["candidate_id"] for t in stored} == expected
    source_by_id = {s["candidate_id"]: s["source_reference"] for s in source_sites}
    evidence_by_id = {s["candidate_id"]: s["staged_evidence_ref"] for s in source_sites}
    assert len(evidence_by_id) == 79
    assert sum("staged_evidence_ref" in t for t in stored) == 79 * len(FIELDS)
    for task in stored:
        assert requires_curator_review(task)
        if task["site_key"] in source_by_id:
            assert task["source_reference"] == source_by_id[task["site_key"]]
            assert task["staged_evidence_ref"] == evidence_by_id[task["site_key"]]
            assert task["staged_evidence_ref"]["review_status"] == "REVIEW_REQUIRED"
        else:
            assert "staged_evidence_ref" not in task
    assert not (tmp_path / "data" / "warehouse" / "validated_knowledge.jsonl").exists()
    print("HDVIA_TRANSPORT_BATCH_QA", json.dumps({
        "source_leads": len(source_sites), "sites": report["site_count"],
        "tasks": len(expected), "batch_sizes": sizes, "stored": len(stored),
        "review_holds": sum(requires_curator_review(t) for t in stored),
        "publication_writes": 0,
    }))
