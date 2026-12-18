"""Isolated Beta 3 foundation port; not a live conversation acceptance test."""
import pytest
from knowledge_recognition import recognize, taxonomy, normalize
from knowledge_cognition import plan_query
from knowledge_layer import load_typed_claims

def test_taxonomy_and_population():
    rows = taxonomy()
    assert len(rows) == len({x["id"] for x in rows}) == 40
    assert "topic:31" in recognize("Huế có bao nhiêu dân số, bao nhiêu dân tộc cùng sinh sống?")["topics"]

@pytest.mark.parametrize("query,name,kind", [
    ("Nguyễn Du cuộc đời và sự nghiệp", "Nguyễn Du", "PERSON"),
    ("Chùa Thiên Mụ", "Chùa Thiên Mụ", "PAGODA"),
    ("Bún bò Huế", "Bún bò Huế", "FOOD"),
    ("Vịnh Hạ Long", "Vịnh Hạ Long", "BAY"),
])
def test_recognition(query, name, kind):
    r = recognize(query)
    assert r["status"] == "RECOGNIZED", r
    assert [(x["name"], x["entity_type"]) for x in r["entities"]] == [(name, kind)]

def test_route_and_accent_boundary():
    assert [x["name"] for x in recognize("Đà Nẵng - Hội An - Huế")["entities"]] == ["Đà Nẵng", "Hội An", "Huế"]
    assert normalize("Tân An") != normalize("Tân Ân")

def test_operational_route_kept_separate():
    q = "Thời tiết Huế"
    assert plan_query(q, recognize(q), "WEATHER") is None

def test_unknown_site_is_not_parent_fact():
    q = "Giới thiệu lịch sử chùa QA chưa xác minh Hà Nội"
    r = recognize(q)
    assert r["status"] == "UNRESOLVED_SPECIFIC"
    assert plan_query(q, r, "HISTORY") is None

def test_typed_loader_only_explicit_verified():
    assert all(x.get("status") == "VERIFIED" and x.get("entity_id") and x.get("topic_id") for x in load_typed_claims())

def test_candidate_conversation_uses_exact_reviewed_subject(monkeypatch):
    import knowledge_cognition as cognition
    from conversation_engine import ConversationIntelligenceEngine
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "1")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "0")
    reviewed = {"topic_id": "topic:15", "status": "VERIFIED", "sources": ["https://example.invalid/qa"],
                "provenance": [{"source": "QA", "url": "https://example.invalid/qa", "locator": "Section 1"}]}
    monkeypatch.setattr(cognition, "load_typed_claims", lambda: [
        {**reviewed, "knowledge_id": "qa:wrong", "entity_id": "dst:hue", "value": "Sai đối tượng"},
        {**reviewed, "knowledge_id": "qa:right", "entity_id": "person:nguyen-du", "value": "Dữ kiện QA giả lập về Nguyễn Du."},
    ])
    result = ConversationIntelligenceEngine().answer("Cuộc đời và sự nghiệp Nguyễn Du")
    assert "Dữ kiện QA giả lập" in result["answer"]
    assert "Sai đối tượng" not in result["answer"]
    assert result["places"] == [] and result["data_status"] == "VERIFIED"

def test_candidate_weather_does_not_treat_person_as_location(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "1")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "0")
    result = ConversationIntelligenceEngine().answer("Thời tiết Nguyễn Du")
    assert result["places"] == [] and result["data_status"] == "UNKNOWN"

def test_candidate_unknown_landmark_does_not_inherit_province(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "1")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "0")
    result = ConversationIntelligenceEngine().answer("Giới thiệu lịch sử chùa QA chưa xác minh Hà Nội")
    assert result["places"] == [] and result["data_status"] == "UNKNOWN"


def test_geography_guard_does_not_conflate_person_and_named_site():
    from entity_geography_guard import known_person_name, has_unqualified_person, non_geographic
    for name in ("Nguyễn Du", "Nguyen Du", "Nguyễn Trãi"):
        assert known_person_name(name)
        assert has_unqualified_person(name)
        assert non_geographic({"name": name, "lat": 18.0, "lon": 105.0})
    for name in ("Đền thờ Nguyễn Du", "Khu lưu niệm Nguyễn Du", "Phường Nguyễn Du", "Den tho Nguyen Du"):
        assert not known_person_name(name)
        assert not has_unqualified_person(name)
        assert not non_geographic({"name": name})
    assert non_geographic({"name": "QA", "entity_type": "HISTORICAL_PERSON"})


def test_production_person_resolution_does_not_call_external_provider(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine, EntityResolver
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "0")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "1")
    calls = []
    def unexpected(*args, **kwargs):
        calls.append(args)
        return None
    monkeypatch.setattr(EntityResolver, "resolve", unexpected)
    assert ConversationIntelligenceEngine().resolve_places("Nguyễn Du") == []
    assert JourneyIntelligenceEngine(geocoder=unexpected).detect_places("Nguyễn Du") == []
    assert not calls


def test_named_site_may_resolve_but_person_result_is_rejected():
    from journey_engine.engine import JourneyIntelligenceEngine
    calls = []
    def geocode(name):
        calls.append(name)
        return {"name": name, "lat": 18.0, "lon": 105.0}
    e = JourneyIntelligenceEngine(geocoder=geocode)
    site = "Đền thờ Nguyễn Du"
    assert e.detect_places(site)[0]["name"] == site
    assert calls == [site]
    bad = JourneyIntelligenceEngine(geocoder=lambda _: {"name": "Nguyễn Du", "lat": 18.0, "lon": 105.0})
    assert bad.detect_places(site) == []
