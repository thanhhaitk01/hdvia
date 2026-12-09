import json

import knowledge_layer
from knowledge_layer import search_knowledge, answer_from_knowledge


def test_knowledge_base_has_central_vietnam_seed_data():
    hits = search_knowledge("Huế lịch sử cố đô")
    assert hits
    assert any("Huế" in x["destination"] for x in hits)


def test_knowledge_answer_is_retrieval_not_empty():
    answer, hits = answer_from_knowledge("Hội An ẩm thực")
    assert hits
    assert "Kho tri thức" not in answer
    assert "Khám Phá Di Sản" not in answer


def test_verified_knowledge_ledger_is_loaded_but_candidates_are_excluded(monkeypatch, tmp_path):
    ledger = tmp_path / "validated_knowledge.jsonl"
    rows = [
        {
            "knowledge_id": "k:people-danang",
            "entity_id": "dst:da-nang",
            "entity": "Đà Nẵng",
            "domain": "PEOPLE",
            "topic_id": "topic:17",
            "question": "Cộng đồng nào gắn với Đà Nẵng?",
            "value": "Cộng đồng cư dân ven biển gắn với hoạt động đánh bắt và dịch vụ hàng hải.",
            "status": "VERIFIED",
            "sources": ["https://example.invalid/people"],
            "provenance": [{"source": "QA", "url": "https://example.invalid/people", "locator": "Section 1"}],
        },
        {
            "knowledge_id": "k:candidate-danang",
            "entity": "Đà Nẵng",
            "domain": "PEOPLE",
            "question": "Thông tin chưa kiểm chứng",
            "value": "Nội dung chưa được xác minh.",
            "status": "CANDIDATE",
            "sources": ["source-a"],
        },
    ]
    ledger.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(knowledge_layer, "VERIFIED_KNOWLEDGE_FILE", str(ledger))
    knowledge_layer.load_verified_knowledge.cache_clear()
    knowledge_layer._knowledge_index.cache_clear()
    knowledge_layer._search_knowledge_cached.cache_clear()
    try:
        hits = search_knowledge("Cộng đồng cư dân ven biển Đà Nẵng", intent="PEOPLE")
        verified = [row for row in hits if row.get("id") == "k:people-danang"]
        assert verified
        assert verified[0]["status"] == "VERIFIED"
        assert verified[0]["source_type"] == "verified_knowledge"
        assert not any(row.get("id") == "k:candidate-danang" for row in hits)
    finally:
        knowledge_layer.load_verified_knowledge.cache_clear()
        knowledge_layer._knowledge_index.cache_clear()
        knowledge_layer._search_knowledge_cached.cache_clear()


def test_promoted_verified_record_retains_its_domain(tmp_path):
    from knowledge_promotion_engine import KnowledgePromotionEngine

    promoter = KnowledgePromotionEngine(tmp_path)
    result = promoter.promote(
        {
            "entity_id": "danang",
            "entity": "Đà Nẵng",
            "domain": "PEOPLE",
            "question": "Cộng đồng nào gắn với Đà Nẵng?",
        },
        {
            "status": "VERIFIED",
            "confidence": 0.91,
            "evidence_grade": "A",
            "selected": {"value": "Nội dung đã được đối chiếu."},
            "evidence": [{"source": "source-a"}, {"source": "source-b"}],
            "source_family_names": ["official", "academic"],
        },
    )
    assert result["promoted"] is True
    assert result["record"]["domain"] == "PEOPLE"
