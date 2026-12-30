import pytest
import json
from knowledge_gap_engine import KnowledgeGapEngine
from knowledge_change_detector import KnowledgeChangeDetector
from learning_priority_engine import LearningPriorityEngine


def test_gap_engine_detects_time_sensitive_gap():
    r = KnowledgeGapEngine().detect("Đà Nẵng hôm nay có mưa không?", answer="", domain="WEATHER", place="Đà Nẵng")
    assert r["ok"] and r["gaps"]
    assert "UNANSWERED_OR_THIN" in r["gaps"][0]["reason"]
    assert r["gaps"][0]["required_freshness_hours"] == 24.0


def test_change_detector_persists_and_detects_change(tmp_path):
    p = tmp_path / "changes.json"
    d = KnowledgeChangeDetector(p)
    a = d.observe("weather:danang", {"rain": 20}, source="weather")
    b = d.observe("weather:danang", {"rain": 20}, source="weather")
    c = d.observe("weather:danang", {"rain": 80}, source="weather")
    assert a["status"] == "NEW"
    assert b["status"] == "UNCHANGED"
    assert c["status"] == "CHANGED"
    assert d.classify(c) == "MATERIAL_CHANGE"
    assert json.loads(p.read_text())['observations']['weather:danang']['status'] == 'CHANGED'


def test_priority_engine_puts_weather_change_first():
    tasks = [
        {"domain":"HISTORY", "freshness_need":.1, "user_demand":.5, "risk":.1, "change_rate":.1, "geo_relevance":.5, "source_availability":.8, "gap_severity":.3},
        {"domain":"WEATHER", "freshness_need":1, "user_demand":.7, "risk":.8, "change_rate":.9, "geo_relevance":.8, "source_availability":.9, "gap_severity":.7},
    ]
    ranked = LearningPriorityEngine().rank(tasks)
    assert ranked[0]["domain"] == "WEATHER"
    assert ranked[0]["priority"] in {"URGENT", "HIGH"}


def test_gap_engine_accepts_conversation_confidence_and_coverage_metadata():
    engine = KnowledgeGapEngine()
    base = {"question": "Lịch sử địa phương?", "answer": "Nội dung minh họa đã có nguồn tham chiếu.",
            "domain": "HISTORY", "place": "Địa phương mẫu", "sources": ["fixture"],
            "coverage": {"recognized_place_count": 1}, "confidence": "HIGH"}
    assert engine.from_record({**base, "data_status": "VERIFIED"}) == []
    for status in ("UNKNOWN", "PARTIAL", "CANDIDATE", "CONFLICT", "ESTIMATE"):
        gap, = engine.from_record({**base, "data_status": status})
        assert "INCOMPLETE_OR_UNVERIFIED_ANSWER" in gap["reason"]
    gap, = engine.from_record({**base, "confidence": "LOW"})
    assert "LOW_CONFIDENCE" in gap["reason"]
    assert engine.from_record({**base, "confidence": "MEDIUM"}) == []
    for fields in ({"answer_scope_gaps": ["history"]}, {"cognition": {"complete": False}}):
        gap, = engine.from_record({**base, **fields})
        assert "MISSING_REQUESTED_SCOPE" in gap["reason"]
    gap, = engine.from_record({**base, "coverage": 0.3, "confidence": 0.2})
    assert "LOW_COVERAGE" in gap["reason"] and "LOW_CONFIDENCE" in gap["reason"]
    for invalid in (float("nan"), {}, True, "unexpected"):
        gap, = engine.from_record({**base, "confidence": invalid})
        assert "UNRECOGNIZED_CONFIDENCE" in gap["reason"]


@pytest.mark.usefixtures("model_research_stop")
def test_worker_keeps_partial_answer_as_research_gap(tmp_path):
    from continuous_learning_worker import run_once
    result = run_once([{"entity":"Địa phương mẫu", "entity_id":"qa:1",
                        "question":"Lịch sử địa phương?", "domain":"HISTORY",
                        "answer":"Nội dung minh họa đã có nguồn tham chiếu.",
                        "confidence":"HIGH", "sources":["fixture"],
                        "data_status":"PARTIAL", "coverage":{"recognized_place_count":1},
                        "publication_policy":"REVIEW_REQUIRED",
                        "curator_approved_for_publication":False}], sandbox_root=tmp_path)
    assert result["task_count"] == 1
    task, = result["tasks"]
    assert task["publication_policy"] == "REVIEW_REQUIRED"
    assert task["curator_approved_for_publication"] is False
    assert "INCOMPLETE_OR_UNVERIFIED_ANSWER" in task["reason"]


def test_refresh_retains_exact_scope_and_distinguishes_questions(tmp_path):
    from continuous_learning_worker import _carry_review_fields, _task_key
    record = {"entity_id": "qa:1", "entity": "Địa phương mẫu",
              "question": "Lịch sử địa phương?", "question_id": "q:one",
              "topic_id": "topic:09", "scope_incomplete": True,
              "publication_policy": "REVIEW_REQUIRED",
              "curator_approved_for_publication": False}
    base = {"task_type": "KNOWLEDGE_REFRESH", "knowledge_key": "fixture:shared",
            "domain": "HISTORY"}
    a = _carry_review_fields(dict(base), record)
    b = _carry_review_fields(dict(base), {**record, "question": "Di tích?",
                                         "question_id": "q:two"})
    assert all(a[k] == v for k, v in record.items())
    assert _task_key(a) != _task_key(b)
    assert _task_key(base) == "refresh:fixture:shared"
    assert "source_read_authorized" not in a


def test_legacy_refresh_is_held_without_inventing_scope(tmp_path):
    from autonomous_learning_loop import continuous_task_review_handoff
    path = tmp_path / "data/acquisition/continuous_learning_candidates.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"items": [
        {"task_type": "KNOWLEDGE_REFRESH", "knowledge_key": "smart:fixture",
         "domain": "DESTINATION"}]}), encoding="utf8")
    report = continuous_task_review_handoff(tmp_path)
    assert report["received"] == 0 and report["incomplete"] == 1
    row, = report["held_preview"]
    assert row["state"] == "HOLD_SCOPE_RECONCILIATION"
    assert set(row["missing_fields"]) == {"entity_id", "entity", "question"}
    assert not row["execution_authorized"] and not row["source_read_authorized"]
    assert not report["held_preview_truncated"]


@pytest.mark.usefixtures("model_research_stop")
def test_refresh_queue_replay_is_not_a_new_observation(tmp_path):
    from continuous_learning_worker import run_once
    from knowledge_change_detector import KnowledgeChangeDetector, now
    path = tmp_path / "data/acquisition/knowledge_change_state.json"
    detector = KnowledgeChangeDetector(path)
    detector.observe("smart:fixture", {"name": "Fixture"}, source="smart_knowledge",
                     topic="DESTINATION", observed_at=now())
    before = path.read_bytes()
    queued = {"task_type": "KNOWLEDGE_REFRESH", "knowledge_key": "smart:fixture",
              "domain": "DESTINATION", "reason": "STALE"}
    queue_path = tmp_path / "data/acquisition/continuous_learning_candidates.json"
    queue_path.write_text(json.dumps({"version":"1.0","items":[queued]}), encoding="utf-8")
    for row in (queued, {**queued, "knowledge_value": None}):
        result = run_once([row], sandbox_root=tmp_path)
        assert result["changed_candidates"] == 0
        assert path.read_bytes() == before
        retained = json.loads(queue_path.read_text(encoding="utf-8"))["items"]
        assert any(item["task_type"] == "KNOWLEDGE_REFRESH" and
                   item["knowledge_key"] == "smart:fixture" for item in retained)
    # Actual retained observation changes still reach the detector.
    result = run_once([{"knowledge_key":"smart:fixture", "knowledge_value":False,
                        "domain":"DESTINATION","source":"smart_knowledge",
                        "checked_at":now()}], sandbox_root=tmp_path)
    assert result["changed_candidates"] == 1
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["observations"]["smart:fixture"]["value"] is False
    assert stored["recent_revisions"]["smart:fixture"][-1]["value"] == {"name":"Fixture"}


@pytest.mark.usefixtures("model_research_stop")
def test_corrupt_continuous_queue_is_never_reset_or_reported_empty(tmp_path):
    import pytest
    from continuous_learning_worker import run_once, load_candidate_queue
    from autonomous_learning_loop import continuous_task_review_handoff
    path = tmp_path / "data/acquisition/continuous_learning_candidates.json"
    assert load_candidate_queue(path)["items"] == []
    assert continuous_task_review_handoff(tmp_path)["received"] == 0
    path.parent.mkdir(parents=True)
    for raw in (b"{broken", b"[]", b"{}", b'{"items":null}', b"\xff"):
        path.write_bytes(raw)
        with pytest.raises(ValueError, match="Invalid continuous candidate queue"):
            run_once([{"knowledge_key":"fixture", "knowledge_value":"new"}], sandbox_root=tmp_path)
        with pytest.raises(ValueError, match="Invalid continuous candidate queue"):
            continuous_task_review_handoff(tmp_path)
        assert path.read_bytes() == raw
        assert not (path.parent / "continuous_learning_state.json").exists()
        assert not (path.parent / "knowledge_change_state.json").exists()


def test_legacy_smart_profile_review_cannot_bind_or_promote_identity(tmp_path, monkeypatch):
    import autonomous_learning_loop as loop
    import knowledge_recognition as recognition
    monkeypatch.setattr(loop, "BASE", tmp_path)
    path = tmp_path / "data/warehouse/smart_knowledge_cache.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"profiles":{
        "a":{"name":"Lào Cai","confidence":"HIGH","coordinates":{"lat":1,"lon":2}},
        "b":{"name":"Điểm mẫu"},
        "c":{"name":"Trùng"},"d":{"name":"Trùng"}
    }}), encoding="utf-8")
    monkeypatch.setattr(recognition, "build_index", lambda: ({False:{
        "lào cai":{"adm:1":{"name":"Tỉnh Lào Cai","entity_type":"PROVINCE"},
                   "adm-commune:2":{"name":"Phường Lào Cai","entity_type":"COMMUNE"}},
        "điểm mẫu":{"dst:fixture":{"name":"Điểm mẫu","entity_type":"DESTINATION"}}
    }}, {}))
    queue = tmp_path / "data/acquisition/continuous_learning_candidates.json"
    queue.parent.mkdir(parents=True)
    keys = ["Lào Cai","Điểm mẫu","Trùng","Không có"]
    queue.write_text(json.dumps({"items":[{"task_type":"KNOWLEDGE_REFRESH",
        "knowledge_key":"smart:"+name,"domain":"DESTINATION"} for name in keys]}),encoding="utf-8")
    before = queue.read_bytes()
    report = loop.continuous_task_review_handoff(tmp_path)
    assert report["received"] == 0 and report["incomplete"] == 4
    audit = report["legacy_smart_scope_review"]
    assert audit["total"] == 4
    assert audit["states"] == {"HOLD_MULTIPLE_LOCAL_IDENTITIES":1,
                               "HOLD_SINGLE_LOCAL_LEAD":1,
                               "HOLD_DUPLICATE_PROFILE":1,
                               "HOLD_PROFILE_MISSING":1}
    for row in audit["rows"]:
        assert not row["identity_verified"] and row["question_review_required"]
        assert not row["execution_authorized"] and not row["publication_authorized"]
        assert "coordinates" not in row and "entity_id" not in row
    assert queue.read_bytes() == before
    assert not any(r.get("name") in keys for r in loop.discover_entities())


def test_legacy_review_includes_qualified_admin_names_without_binding(tmp_path, monkeypatch):
    import autonomous_learning_loop as loop
    import knowledge_recognition as recognition
    path = tmp_path / "data/warehouse/smart_knowledge_cache.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"profiles":{
        "a":{"name":"Lào Cai"}, "b":{"name":"Phường Lào Cai"},
        "c":{"name":"Cai"}
    }}), encoding="utf-8")
    monkeypatch.setattr(recognition, "build_index", lambda: ({False:{
        "lào cai":{"dst:fixture":{"name":"Lào Cai","entity_type":"DESTINATION"}},
        "tỉnh lào cai":{"adm:15":{"name":"Tỉnh Lào Cai","entity_type":"PROVINCE",
                                 "admin_unit":"Tỉnh Lào Cai"}},
        "phường lào cai":{"adm-commune:02647":{"name":"Phường Lào Cai",
                              "entity_type":"COMMUNE","province":"Tỉnh Lào Cai"}},
        "xã lào cai":{"adm-commune:other":{"name":"Xã Lào Cai",
                              "entity_type":"COMMUNE","province":"Tỉnh khác"}}
    }}, {}))
    audit = loop.legacy_smart_scope_review(tmp_path, [
        {"task_type":"KNOWLEDGE_REFRESH","knowledge_key":"smart:"+name,"domain":"DESTINATION"}
        for name in ("Lào Cai","Phường Lào Cai","Cai")])
    rows = {r["knowledge_key"]:r for r in audit["rows"]}
    assert {r["entity_id"] for r in rows["smart:Lào Cai"]["identity_leads"]} == {
        "dst:fixture","adm:15","adm-commune:02647","adm-commune:other"}
    assert rows["smart:Phường Lào Cai"]["identity_lead_count"] == 1
    assert rows["smart:Cai"]["identity_lead_count"] == 0
    assert all(not r["identity_verified"] and not r["execution_authorized"] for r in rows.values())
