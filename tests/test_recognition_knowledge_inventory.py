from destination_catalog import DESTINATIONS
from coverage_registry import resolve_known_place
from scripts.audit_recognition_knowledge import inventory

def test_catalog_import_and_mang_den_unknown_coordinates():
    row=next(d for d in DESTINATIONS if d["slug"]=="mang-den")
    assert row["lat"] is None and row["lon"] is None
    assert row["overview"] and row["source_urls"]
    hits=resolve_known_place("Măng đen")
    assert any(h.get("catalog",{}).get("slug")=="mang-den" for h in hits)

def test_name_boundary_does_not_match_word_suffix():
    assert not any(h.get("name")=="Măng Đen" for h in resolve_known_place("Măng đenxyz"))

def test_inventory_keeps_missing_facts_explicit():
    result=inventory()
    assert not result["errors"]
    assert result["counts"]["identities"]>=result["counts"].get("catalog_profiles",0)
    assert all(row["status"]=="REVIEW_REQUIRED" for row in result["gaps"])


def test_registry_lookup_can_expand_beyond_eight_without_unbounded_results(monkeypatch):
    import coverage_registry as c
    rows={"điểm "+str(i):{"name":"Điểm "+str(i)} for i in range(20)}
    monkeypatch.setattr(c,"RECOGNIZED_PLACES",rows)
    monkeypatch.setattr(c,"_FIRST_TOKEN_INDEX",{"điểm":list(rows)})
    c.resolve_known_place.cache_clear()
    try:
        text="; ".join(rows)
        assert len(c.resolve_known_place(text))==8
        assert len(c.resolve_known_place(text,limit=64))==20
    finally:
        c.resolve_known_place.cache_clear()
