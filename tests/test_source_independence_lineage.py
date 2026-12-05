from source_independence_engine import SourceIndependenceEngine


def test_all_wikimedia_products_are_one_source_family():
    engine = SourceIndependenceEngine()
    sources = [
        "wikipedia", "wikimedia_vi", "wikidata",
        "wikimedia_commons", "wikivoyage",
    ]
    rows = [{"source": source} for source in sources]
    result = engine.assess(rows)

    assert result["source_count"] == 5
    assert result["independent_source_families"] == 1
    assert result["families"] == ["wikimedia"]


def test_known_provider_family_cannot_be_overridden_by_observation_metadata():
    engine = SourceIndependenceEngine()
    rows = [
        {"source": "wikipedia", "source_family": "official-government"},
        {"source": "wikidata", "source_family": "independent-database"},
    ]
    result = engine.assess(rows)

    assert result["independent_source_families"] == 1
    assert result["families"] == ["wikimedia"]


def test_unknown_provider_can_declare_its_lineage_family():
    engine = SourceIndependenceEngine()
    assert engine.family("regional_archive_api", {"source_family": "regional-archive"}) == "regional-archive"
