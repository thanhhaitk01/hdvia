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
