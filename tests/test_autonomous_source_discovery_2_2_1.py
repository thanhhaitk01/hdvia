from source_auto_discovery_engine import SourceAutoDiscoveryEngine
from universal_connector_manager import UniversalConnectorManager
from source_research_engine import SourceResearchEngine

def test_discovery_surfaces_adapter_backed_sources():
    d=SourceAutoDiscoveryEngine()
    r=d.discover()
    assert r["ok"]
    assert "wikivoyage" in [x["id"] for x in r["review_candidates"]]

def test_connector_manager_has_expanded_sources():
    c=UniversalConnectorManager(None)
    assert c.can_collect("wikivoyage")
    assert c.can_collect("overpass_osm")
    assert c.can_collect("rest_countries")

def test_research_engine_routes_expanded_sources(monkeypatch):
    e=SourceResearchEngine()
    assert e.connector_manager.can_collect("wikivoyage")
    assert e.connector_manager.can_collect("overpass_osm")
    assert e.connector_manager.can_collect("rest_countries")


def test_open_reference_discovery_without_enabling_web_access(tmp_path,monkeypatch,request):
    import json
    import source_reference_catalog as catalog
    retained=tmp_path/"synthetic-source-directory.json"
    retained.write_text(json.dumps({"publication_authorized":False,
        "sources":[{"id":"qa","url":"https://qa.example.org/reference",
                    "publication_authorized":False}]}),encoding="utf8")
    monkeypatch.setattr(catalog,"RETAINED",retained)
    catalog._retained_rows.cache_clear()
    request.addfinalizer(catalog._retained_rows.cache_clear)
    # Clear cache when the test ends.
    # The fixture is never queried online.
    from source_reference_catalog import reference_candidates
    from source_independence_engine import SourceIndependenceEngine
    from source_registry import SOURCES
    from selfqa_feedback_loop import offline
    before = set(SOURCES)
    urls = ["https://travel.example.com/guide", "https://travel.example.com/guide?tracking=x",
            "https://museum.example.org/exhibit", "https://user:pass@private.example.com/a",
            "http://127.0.0.1/a", "https://local.internal/a",
            "https://public.example.com/../a", "https://public.example.com/%2e%2e/a"]
    with offline():
        report = SourceAutoDiscoveryEngine(SourceResearchEngine()).discover(urls)
        rows = report["reference_candidates"]
        external = [r for r in rows if "DISCOVERED_URL" in r["origins"]]
        assert len(external) == 2
        assert set(SOURCES) == before
        assert report["reference_candidate_count"] == len(rows)
        assert len(rows) == len({r["reference_id"] for r in rows})
        assert any("RETAINED_DIRECTORY" in r["origins"] for r in rows)
        assert all(not r[k] for r in rows for k in ("read_authorized", "automatic_collection",
                   "independence_verified", "claim_verified", "publication_authorized"))
        assert not SourceIndependenceEngine().automatic_family(external[0]["reference_id"])
        assert not any("tracking" in r["locator"] or "pass@" in r["locator"] for r in rows)
        assert any(r["query_or_fragment_removed"] for r in external)
        many = reference_candidates(f"https://site{i}.example.org/travel" for i in range(10001))
        assert sum("DISCOVERED_URL" in r["origins"] for r in many) == 10001

def test_reference_leads_route_separately_from_executable_sources():
    from research_brain import ResearchBrain
    from source_expansion_engine import SourceExpansionEngine
    from source_registry import SOURCES
    from selfqa_feedback_loop import offline
    with offline():
        task = ResearchBrain().plan([{"entity":"Hội An","domain":"HISTORY","question":"Lịch sử Hội An"}])[0]
        refs = task["reference_leads"]
        assert refs and all(r.startswith("ref:") for r in refs)
        assert not set(task["sources"]).intersection(refs)
        assert "wikipedia" in task["sources"]
        report = SourceExpansionEngine(SOURCES, UniversalConnectorManager(None)).plan(["HISTORY"])
        assert set(refs) == {r["reference_id"] for r in report["reference_candidates"]}
        assert all(not r["automatic_collection"] for r in report["reference_candidates"])
