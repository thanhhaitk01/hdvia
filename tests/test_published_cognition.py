import json
from pathlib import Path
from conversation_engine import ConversationIntelligenceEngine
from knowledge_layer import load_typed_claims
from knowledge_recognition import recognize
from knowledge_cognition import plan_query, synthesize

ROOT=Path(__file__).resolve().parents[1]

def production(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV","production")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","0")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED","1")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION","1")

def test_exact_published_claims_are_available(monkeypatch):
    production(monkeypatch)
    rows=json.loads((ROOT/"data/warehouse/typed_knowledge_seed_v3.json").read_text())["records"]
    assert len(rows)==11
    ids={r["knowledge_id"] for r in load_typed_claims()}
    assert {r["knowledge_id"] for r in rows} <= ids
    staged=json.loads((ROOT/"data/staging/beta3/typed_knowledge_seed_v3.json").read_text())["records"]
    assert not (ids & ({r["knowledge_id"] for r in staged}-{r["knowledge_id"] for r in rows}))
    for row in rows:
        assert row["status"]=="VERIFIED" and row["publication_status"]=="APPROVED_FOR_PUBLICATION"
        assert row["sources"] and row["provenance"]

def test_production_answer_uses_published_history(monkeypatch):
    production(monkeypatch)
    engine=ConversationIntelligenceEngine()
    result=engine.answer("Lịch sử Mỹ Sơn",allow_inline_research=False)
    assert result.get("cognition")
    assert any(r.get("entity_id")=="dst:my-son" and r.get("claim_key")=="topic:09" and r.get("claim_ids") for r in result["knowledge_evidence"])
    assert "Chăm Pa" in result["answer"]

def test_operational_specialist_not_replaced(monkeypatch):
    production(monkeypatch)
    engine=ConversationIntelligenceEngine()
    assert engine._published_cognition_answer("Thời tiết Mỹ Sơn","WEATHER",["WEATHER"],[]) is None

def test_published_path_has_no_empty_answer_override(monkeypatch):
    production(monkeypatch)
    engine=ConversationIntelligenceEngine()
    assert engine._published_cognition_answer("Tên địa điểm QA không xác định","GENERAL_QA",[],[]) is None


def test_explicit_cultural_dimensions_are_preserved():
    engine = ConversationIntelligenceEngine()
    cases = [
        ("Hà Giang có những dân tộc nào sinh sống và lễ hội nào đặc sắc?", "FESTIVAL", {"people", "festival"}),
        ("Lễ hội và ẩm thực Huế", "FESTIVAL", {"festival", "food"}),
        ("Những danh nhân và lễ hội Nghệ An", "PEOPLE", {"people", "festival"}),
        ("Lịch sử và văn hóa Hội An", "HISTORY", {"history", "culture"}),
    ]
    for query, primary, expected in cases:
        contract = engine._query_contract(query, primary, [])
        assert expected <= set(contract["requested_dimensions"]), query
    assert engine._query_contract("Giá vé Đại Nội Huế", "PRICE", [])["requested_dimensions"] == ["price"]
