from source_research_engine import SourceResearchEngine


def test_text_provider_search_seed_keeps_root_claim_context():
    task = {
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "research_strategy": "INDEPENDENT_SOURCE_REQUIRED",
    }
    question = "Hue ở đâu? — hãy đối chiếu bằng nguồn địa lý độc lập về tên và vị trí của địa điểm này"
    seed = SourceResearchEngine._search_seed("wikipedia", "Hue", question, task)
    assert seed.startswith("Hue ")
    assert "Hue ở đâu?" in seed
    assert "tên và vị trí" in seed


def test_geocoding_provider_keeps_canonical_entity_only():
    task = {
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "research_strategy": "INDEPENDENT_SOURCE_REQUIRED",
    }
    question = "Hue ở đâu? — hãy đối chiếu bằng OpenStreetMap về tên và vị trí"
    seed = SourceResearchEngine._search_seed("open_meteo_geocoding", "Hue", question, task)
    assert seed == "Hue"
