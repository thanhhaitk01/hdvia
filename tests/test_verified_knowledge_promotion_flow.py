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


def test_promotion_holds_mismatched_and_qualified_observations(tmp_path):
    import json
    from research_evidence_ledger import ResearchEvidenceLedger
    task={"entity_id":"qa:a","entity":"A","topic_id":"topic:09","domain":"HISTORY","question":"Fixture"}
    base={"source":"official","source_url":"https://example.invalid/a","locator":"p1","value":"fixture"}
    promoter=KnowledgePromotionEngine(tmp_path)
    ledger=ResearchEvidenceLedger(tmp_path)
    for scope in ({"entity_id":"qa:b"},{"topic_id":"topic:12"},{"related_entity_id":"qa:c"},
                  {"event_year":1900},{"event_year":1950},{"valid_to":"2020-01-01"}):
        observation={**base,**scope}
        result=promoter.promote(task,{"status":"VERIFIED","selected":observation,"evidence":[observation]})
        assert not result["promoted"]
        assert result["reason"]=="HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
        assert ledger.record(task,[observation],status="CANDIDATE_REVIEW")["written"]==1
        assert ledger.record(task,[observation],status="CANDIDATE_REVIEW")["skipped_existing"]==1
    assert not promoter.path.exists()
    rows=[json.loads(line) for line in ledger.path.read_text().splitlines()]
    assert len(rows)==6 and len({r["evidence_id"] for r in rows})==6
    assert all(r["publication_status"]=="NOT_PUBLISHED" and r["observation_scope"] for r in rows)
