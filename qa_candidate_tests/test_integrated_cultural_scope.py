"""Cross-layer scope regression: one coarse intent must not erase requested facets."""
from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline


def test_compound_culture_reaches_exact_facet_synthesis_without_typed_data(monkeypatch):
    import knowledge_cognition as cognition
    monkeypatch.setattr(cognition, "_typed_index", lambda: (set(), {}))
    with offline():
        engine=ConversationIntelligenceEngine()
        cases=[
            ("Giá trị văn hóa, tín ngưỡng và tập quán gắn với Đà Nẵng là gì?",
             {"topic:18","topic:20","topic:18/customs"}),
            ("Giá trị văn hóa, phong tục và nghề truyền thống tại Đà Nẵng là gì?",
             {"topic:18","topic:18/customs","topic:25"}),
        ]
        answers=[]
        for query,expected in cases:
            recognition=recognize(query)
            assert len(recognition["entities"])==1
            assert not recognition["ambiguities"]
            places=recognition["entities"]
            result=engine._identity_scoped_answer(query,"CULTURE",["CULTURE"],places)
            assert result is not None
            coverage=result["cognition"]["coverage"]
            assert {row["topic_id"] for row in coverage}==expected
            assert {row["entity_id"] for row in coverage}=={places[0]["entity_id"]}
            assert not result["cognition"]["complete"]
            assert result["data_status"] in {"UNKNOWN","REFERENCE","PARTIAL"}
            assert all(row["status"]!="AVAILABLE" for row in coverage)
            assert all(row["status"]!="VERIFIED" for row in result["knowledge_evidence"])
            answers.append(result["answer"])
        assert answers[0]!=answers[1]


def test_general_culture_keeps_existing_legacy_route(monkeypatch):
    with offline():
        engine=ConversationIntelligenceEngine()
        query="Văn hóa Đà Nẵng"
        assert engine._identity_scoped_answer(query,"CULTURE",["CULTURE"],recognize(query)["entities"]) is None
