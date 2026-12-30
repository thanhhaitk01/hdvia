"""An unreviewed catalog POI list is not evidence of proximity."""
import pytest
from conversation_engine import ConversationIntelligenceEngine

PLACES = ("Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Hạ Long", "Đà Lạt",
          "Thành phố Hồ Chí Minh", "Quảng Ngãi")


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("published,authority", [(False, True), (True, False), (True, True)])
def test_nearby_without_relation_stays_unknown(monkeypatch, place, published, authority):
    import conversation_engine as engine_module
    import answer_recovery
    import qa.frozen_answer_scope as scope
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setattr(engine_module, "_published_cognition_enabled", lambda: published)
    monkeypatch.setattr(engine_module, "shared_knowledge_authority", lambda: authority)
    monkeypatch.setattr(scope, "stopped_review_enabled", lambda: True)
    monkeypatch.setattr(answer_recovery, "select_nearby_relation", lambda *args: None)
    engine = ConversationIntelligenceEngine()
    question = f"Các địa danh/POI quan trọng lân cận {place} là gì?"
    places = engine.resolve_places(question)
    assert len(places) == 1
    result = engine._identity_scoped_answer(question, "GEOGRAPHY", ["GEOGRAPHY"], places)
    assert result["data_status"] == "UNKNOWN"
    assert result["scope_incomplete"] is True
    assert result["knowledge_evidence"] == []
    assert result["sources"] == []
    assert "lân cận" in result["answer"]


def test_regular_location_does_not_use_proximity_gap(monkeypatch):
    import conversation_engine as engine_module
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setattr(engine_module, "_published_cognition_enabled", lambda: False)
    engine = ConversationIntelligenceEngine()
    question = "Huế nằm chính xác ở đâu?"
    result = engine._identity_scoped_answer(question, "GEOGRAPHY", ["GEOGRAPHY"], engine.resolve_places(question))
    assert result is None or "địa danh lân cận đã xác minh" not in result.get("answer_scope_gaps", [])
