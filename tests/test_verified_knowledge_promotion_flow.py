import json

import knowledge_layer
from knowledge_promotion_engine import KnowledgePromotionEngine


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
            {
                "entity_id": "danang",
                "entity": "Đà Nẵng",
                "domain": "PEOPLE",
                "question": "Cộng đồng nào gắn với Đà Nẵng?",
            },
            {
                "status": "VERIFIED",
                "confidence": 0.95,
                "evidence_grade": "A",
                "selected": {
                    "value": "Thông tin được xác minh bằng hai nhóm nguồn độc lập."
                },
                "evidence": [
                    {"source": "official-source"},
                    {"source": "academic-source"},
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
        assert loaded[0]["destination"] == "Đà Nẵng"
    finally:
        knowledge_layer.load_verified_knowledge.cache_clear()
        knowledge_layer._knowledge_index.cache_clear()
        knowledge_layer._search_knowledge_cached.cache_clear()
