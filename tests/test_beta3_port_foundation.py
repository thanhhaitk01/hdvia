"""Isolated Beta 3 foundation port; not a live conversation acceptance test."""
import pytest
from knowledge_recognition import recognize, taxonomy, normalize
from knowledge_cognition import plan_query
from knowledge_layer import load_typed_claims

def test_taxonomy_and_population():
    rows = taxonomy()
    assert len(rows) == len({x["id"] for x in rows}) == 40
    assert "topic:31" in recognize("Huế có bao nhiêu dân số, bao nhiêu dân tộc cùng sinh sống?")["topics"]

@pytest.mark.parametrize("query,name,kind", [
    ("Nguyễn Du cuộc đời và sự nghiệp", "Nguyễn Du", "PERSON"),
    ("Chùa Thiên Mụ", "Chùa Thiên Mụ", "PAGODA"),
    ("Bún bò Huế", "Bún bò Huế", "FOOD"),
    ("Vịnh Hạ Long", "Vịnh Hạ Long", "BAY"),
])
def test_recognition(query, name, kind):
    r = recognize(query)
    assert r["status"] == "RECOGNIZED", r
    assert [(x["name"], x["entity_type"]) for x in r["entities"]] == [(name, kind)]

def test_route_and_accent_boundary():
    assert [x["name"] for x in recognize("Đà Nẵng - Hội An - Huế")["entities"]] == ["Đà Nẵng", "Hội An", "Huế"]
    assert normalize("Tân An") != normalize("Tân Ân")

def test_operational_route_kept_separate():
    q = "Thời tiết Huế"
    assert plan_query(q, recognize(q), "WEATHER") is None

def test_unknown_site_is_not_parent_fact():
    q = "Giới thiệu lịch sử chùa QA chưa xác minh Hà Nội"
    r = recognize(q)
    assert r["status"] == "UNRESOLVED_SPECIFIC"
    assert plan_query(q, r, "HISTORY") is None

def test_typed_loader_only_explicit_verified():
    assert all(x.get("status") == "VERIFIED" and x.get("entity_id") and x.get("topic_id") for x in load_typed_claims())
