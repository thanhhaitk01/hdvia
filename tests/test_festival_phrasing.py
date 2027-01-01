"""A change in phrasing cannot turn a calendar request into a festival profile."""
import pytest
from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import recognize


@pytest.mark.parametrize("query", [
    "Lễ hội tại Huế", "Huế có lễ hội gì?", "Cho tôi hỏi, Huế có lễ hội gì nổi bật?",
    "Hue co nhung le hoi dia phuong nao tieu bieu?", "Xin hỏi, Huế có lễ hội gì?"
])
def test_only_local_undated_examples(query):
    engine = ConversationIntelligenceEngine()
    rec = recognize(query)
    places = rec["entities"]
    assert engine._local_festival_examples(query, "FESTIVAL", places,
                                           recognition=rec, requested=["festival"])
    for extra in (" năm 2030", " vào tháng sau", " giá vé", " tuan toi", " da ket thuc chua"):
        assert not engine._local_festival_examples(query.rstrip("?") + extra, "FESTIVAL", places,
                                                    recognition=rec, requested=["festival"])
