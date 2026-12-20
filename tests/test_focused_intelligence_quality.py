import os
from unittest.mock import patch
import pytest
from answer_focus import reviewed_focus_examples
from knowledge_layer import exact_place_claims

@pytest.mark.parametrize("place,eid,record_id,terms",[
    ("Huế","dst:hue","hue-architecture-unesco",("Hoàng thành","Tử Cấm thành","Đại Nội","hành chính")),
    ("Hội An","dst:hoi-an","ha-architecture-restoration",("kết cấu gỗ","tu bổ","chuyển hàng")),
])
def test_specific_reviewed_answer(place,eid,record_id,terms):
    from conversation_engine import ConversationIntelligenceEngine
    from selfqa_feedback_loop import offline
    from qa.knowledge_coverage_diagnostic import FLAGS
    query=f"Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm tại {place}?"
    facts=exact_place_claims([place])
    assert record_id in reviewed_focus_examples(query,"ARCHITECTURE",[{"entity_id":eid}],facts)
    with offline(),patch.dict(os.environ,FLAGS):
        r=ConversationIntelligenceEngine().answer(query,allow_inline_research=False)
    assert all(term.casefold() in r["answer"].casefold() for term in terms)
    assert "chưa đủ căn cứ" in r["answer"].lower()
    assert "Kiến trúc và cảnh quan –" not in r["answer"]
    assert r["data_status"] != "VERIFIED"
    assert r["answer_scope_gaps"]

def test_receipt_rejects_changed_text_and_wrong_entity():
    matches=[dict(x) for x in exact_place_claims(["Huế"]) if x.get("id")=="hue-architecture-unesco"]
    q="Chi tiết kiến trúc cần giải thích thêm?"
    assert reviewed_focus_examples(q,"ARCHITECTURE",[{"entity_id":"dst:hue"}],matches)
    assert not reviewed_focus_examples(q,"ARCHITECTURE",[{"entity_id":"dst:hoi-an"}],matches)
    changed=[{**matches[0],"summary":matches[0]["summary"]+" Thông tin không có nguồn."}]
    assert not reviewed_focus_examples(q,"ARCHITECTURE",[{"entity_id":"dst:hue"}],changed)
