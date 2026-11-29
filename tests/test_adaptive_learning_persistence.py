import json


def test_adaptive_memory_persists_and_expands(monkeypatch, tmp_path):
    db = tmp_path / "learning.db"
    fallback = tmp_path / "learning.json"
    monkeypatch.setenv("HDVIA_LEARNING_DB", str(db))
    monkeypatch.setenv("HDVIA_LEARNING_MEMORY_FILE", str(fallback))
    import importlib
    import knowledge_learning_memory as m
    m=importlib.reload(m)
    profile={
        "canonical_name":"Đà Nẵng",
        "entity_resolution":{"aliases":["Da Nang","TP Đà Nẵng"]},
        "related_entities":[{"label":"Ngũ Hành Sơn","description":"quần thể danh thắng"}],
        "sources":["Wikidata","Wikipedia tiếng Việt"],
        "research_depth":"DEEP",
        "knowledge_blocks":[{"title":"Đà Nẵng lịch sử","extract":"Thông tin lịch sử tham khảo."}],
    }
    first=m.learn(destination="Đà Nẵng",question="Đà Nẵng có gì hay cho khách Hàn Quốc?",domain="TOURISM",profile=profile)
    assert first["memory_status"] == "REFERENCE"
    assert "Ngũ Hành Sơn" in first["entities"]
    assert "Da Nang" in first["aliases"]
    # Simulate a fresh process by reloading the module; SQLite is the source of truth.
    m=importlib.reload(m)
    recalled=m.recall("Đà Nẵng")
    assert recalled["name"] == "Đà Nẵng"
    expanded=m.expand_queries("Đà Nẵng", domain="TOURISM", limit=10)
    assert expanded
    assert any("Ngũ Hành Sơn" in x or "Da Nang" in x for x in expanded)


def test_learning_status_uses_persistent_store(monkeypatch, tmp_path):
    db=tmp_path/"learning.db"
    monkeypatch.setenv("HDVIA_LEARNING_DB",str(db))
    monkeypatch.setenv("HDVIA_LEARNING_MEMORY_FILE",str(tmp_path/"fallback.json"))
    import importlib
    import knowledge_learning_memory as m
    m=importlib.reload(m)
    m.learn(destination="Hội An",question="Hội An có gì?",profile={"canonical_name":"Hội An"})
    status=m.status()
    assert status["storage"] == "sqlite"
    assert status["destinations"] == 1
