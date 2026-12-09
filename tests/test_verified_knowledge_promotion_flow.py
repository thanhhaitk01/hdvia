import knowledge_layer
from knowledge_promotion_engine import KnowledgePromotionEngine
from research_brain import ResearchBrain


def test_verified_promotion_is_readable_from_the_same_warehouse_path(monkeypatch, tmp_path):
    promoter = KnowledgePromotionEngine(tmp_path)
    monkeypatch.setattr(
        knowledge_layer,
        "VERIFIED_KNOWLEDGE_FILE",
        str(promoter.path),
    )
    knowledge_layer.load_verified_knowledge.cache_clear()
    knowledge_layer._knowledge_index.cache_clear()
    knowledge_layer._search_knowledge_cached.cache_clear()
    try:
        result = promoter.promote(
            ResearchBrain().plan([{
                "entity_id": "dst:da-nang",
                "entity": "Đà Nẵng",
                "domain": "PEOPLE",
                "topic_id": "topic:17",
                "question": "Cộng đồng nào gắn với Đà Nẵng?",
            }])[0],
            {
                "status": "VERIFIED",
                "confidence": 0.95,
                "evidence_grade": "A",
                "selected": {
                    "value": "Thông tin được xác minh bằng hai nhóm nguồn độc lập."
                },
                "evidence": [
                    {"source": "official-source", "url": "https://example.invalid/official", "locator": "Section 1"},
                    {"source": "academic-source", "url": "https://example.invalid/academic", "locator": "Page 2"},
                ],
                "source_family_names": ["official", "academic"],
            },
        )
        assert result["promoted"] is True
        assert promoter.path.exists()

        loaded = knowledge_layer.load_verified_knowledge()
        assert len(loaded) == 1
        assert loaded[0]["id"] == result["record"]["knowledge_id"]
        assert loaded[0]["status"] == "VERIFIED"
        assert loaded[0]["category"] == "PEOPLE"
        assert loaded[0]["topic_id"] == "topic:17"
        assert loaded[0]["destination"] == "Đà Nẵng"
        assert loaded[0]["source_urls"] == ["https://example.invalid/official", "https://example.invalid/academic"]
        assert any(row["knowledge_id"] == loaded[0]["id"] and row["topic_id"] == "topic:17"
                   for row in knowledge_layer.load_typed_claims())
    finally:
        knowledge_layer.load_verified_knowledge.cache_clear()
        knowledge_layer._knowledge_index.cache_clear()
        knowledge_layer._search_knowledge_cached.cache_clear()
