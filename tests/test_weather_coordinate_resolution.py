import source_research_engine as source_module
from source_research_engine import SourceResearchEngine


def test_weather_research_geocodes_when_task_has_no_coordinates(monkeypatch):
    calls = {}
    monkeypatch.setattr(source_module, "geocode", lambda *args, **kwargs: {
        "ok": True,
        "provider": "open_meteo_geocoding",
        "data": {"results": [{
            "name": "Đà Nẵng", "country_code": "VN",
            "latitude": 16.0544, "longitude": 108.2022,
        }]},
    })

    def fake_weather(lat, lon, days):
        calls.update({"lat": lat, "lon": lon, "days": days})
        return {"ok": True, "provider": "open_meteo", "data": {"daily": {"time": ["2026-12-05"]}}}

    monkeypatch.setattr(source_module, "weather", fake_weather)
    result = SourceResearchEngine()._call(
        "open_meteo", "Đà Nẵng", "Thời tiết Đà Nẵng thế nào?",
        {"domain": "WEATHER"},
    )

    assert result["ok"] is True
    assert calls == {"lat": 16.0544, "lon": 108.2022, "days": 7}
    assert result["coordinate_resolution"]["matched_name"] == "Đà Nẵng"


def test_weather_research_refuses_ambiguous_or_non_vietnam_geocoding(monkeypatch):
    weather_called = []
    monkeypatch.setattr(source_module, "geocode", lambda *args, **kwargs: {
        "ok": True,
        "data": {"results": [
            {"name": "Da Nang", "country_code": "US", "latitude": 35.9, "longitude": -81.2},
            {"name": "Đà Nẵng", "country_code": "VN", "latitude": 16.05, "longitude": 108.2},
            {"name": "Đà Nẵng", "country_code": "VN", "latitude": 15.9, "longitude": 108.1},
        ]},
    })
    monkeypatch.setattr(source_module, "weather", lambda *args, **kwargs: weather_called.append(args))

    result = SourceResearchEngine()._call(
        "open_meteo", "Đà Nẵng", "Thời tiết thế nào?", {"domain": "WEATHER"}
    )

    assert result["ok"] is False
    assert result["error"] == "geocoding_match_not_unique"
    assert result["candidate_count"] == 2
    assert weather_called == []


def test_weather_research_keeps_explicit_coordinates_without_geocoding(monkeypatch):
    geocode_called = []
    monkeypatch.setattr(source_module, "geocode", lambda *args, **kwargs: geocode_called.append(args))
    monkeypatch.setattr(source_module, "weather", lambda lat, lon, days: {
        "ok": True, "data": {"lat": lat, "lon": lon, "days": days}
    })

    result = SourceResearchEngine()._call(
        "open_meteo", "Huế", "Thời tiết Huế thế nào?",
        {"domain": "WEATHER", "lat": 16.4637, "lon": 107.5909},
    )

    assert result["ok"] is True
    assert result["data"]["lat"] == 16.4637
    assert geocode_called == []


def test_question_and_research_planning_preserve_entity_coordinates():
    from question_brain import QuestionBrain
    from research_brain import ResearchBrain

    entity = {
        "entity_id": "dn-1", "name": "Đà Nẵng", "lat": 16.0544,
        "lon": 108.2022, "province": "Đà Nẵng", "entity_type": "CITY",
    }
    questions = QuestionBrain().generate(entity, domains=["WEATHER"], limit=80)
    weather_question = next(row for row in questions if row["domain"] == "WEATHER")
    assert weather_question["lat"] == 16.0544
    assert weather_question["lon"] == 108.2022

    tasks = ResearchBrain().plan([weather_question])
    assert tasks[0]["lat"] == 16.0544
    assert tasks[0]["lon"] == 108.2022
    assert tasks[0]["entity_id"] == "dn-1"


def test_discover_entities_joins_unique_canonical_coordinate_index(monkeypatch, tmp_path):
    import json
    import autonomous_learning_loop as loop

    warehouse = tmp_path / "data" / "warehouse"
    acquisition = tmp_path / "data" / "acquisition"
    warehouse.mkdir(parents=True)
    acquisition.mkdir(parents=True)
    (warehouse / "entity_registry.json").write_text(json.dumps({
        "entities": [
            {"entity_id": "dn", "name": "Đà Nẵng"},
            {"entity_id": "hoi-an", "name": "Hội An"},
            {"entity_id": "hue", "name": "Huế"},
        ]
    }, ensure_ascii=False), encoding="utf-8")
    (warehouse / "coordinate_index.json").write_text(json.dumps({
        "records": {
            "đà nẵng": {"name": "Đà Nẵng", "lat": 16.06814, "lon": 108.222427, "source": "open_meteo+osm", "confidence": "HIGH"},
            "hội an": {"name": "Hội An", "lat": 15.88374, "lon": 108.335894, "source": "open_meteo+osm", "confidence": "HIGH"},
            "huế": {"name": "Huế", "lat": 16.462916, "lon": 107.590899, "source": "open_meteo+osm", "confidence": "HIGH"},
        }
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(loop, "BASE", tmp_path)

    entities = {row["name"]: row for row in loop.discover_entities()}
    assert entities["Đà Nẵng"]["lat"] == 16.06814
    assert entities["Đà Nẵng"]["lon"] == 108.222427
    assert entities["Hội An"]["coordinate_source"] == "open_meteo+osm"
    assert entities["Huế"]["coordinate_confidence"] == "HIGH"
    assert entities["Đà Nẵng"]["entity_type"] == "PLACE"
    assert entities["Hội An"]["entity_type"] == "PLACE"
    assert entities["Huế"]["entity_type"] == "PLACE"


def test_coordinate_index_ignores_single_source_medium_coordinates(monkeypatch, tmp_path):
    import json
    import autonomous_learning_loop as loop

    warehouse = tmp_path / "data" / "warehouse"
    acquisition = tmp_path / "data" / "acquisition"
    warehouse.mkdir(parents=True)
    acquisition.mkdir(parents=True)
    (warehouse / "entity_registry.json").write_text(json.dumps({
        "entities": [{"name": "Tràng An"}]
    }, ensure_ascii=False), encoding="utf-8")
    (warehouse / "coordinate_index.json").write_text(json.dumps({
        "records": {
            "tràng an": {
                "name": "Tràng An", "lat": 21.0994752, "lon": 106.537342,
                "source": "osm_nominatim", "confidence": "MEDIUM",
                "distance_between_sources_km": 36.09,
            }
        }
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(loop, "BASE", tmp_path)

    entity = loop.discover_entities()[0]
    assert entity.get("lat") is None
    assert entity.get("lon") is None
    assert entity.get("coordinate_resolution_required") is not True


def test_coordinate_index_does_not_replace_partial_embedded_coordinates(monkeypatch, tmp_path):
    import json
    import autonomous_learning_loop as loop

    warehouse = tmp_path / "data" / "warehouse"
    acquisition = tmp_path / "data" / "acquisition"
    warehouse.mkdir(parents=True)
    acquisition.mkdir(parents=True)
    (warehouse / "entity_registry.json").write_text(json.dumps({
        "entities": [{"name": "Đà Nẵng", "lat": 16.2}]
    }, ensure_ascii=False), encoding="utf-8")
    (warehouse / "coordinate_index.json").write_text(json.dumps({
        "records": {
            "đà nẵng": {"name": "Đà Nẵng", "lat": 16.06814, "lon": 108.222427}
        }
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(loop, "BASE", tmp_path)

    entity = loop.discover_entities()[0]
    assert entity.get("lat") is None
    assert entity.get("lon") is None
    assert entity["coordinate_resolution_required"] is True


def test_coordinate_index_preserves_explicit_coordinates_and_refuses_ambiguous_matches(monkeypatch, tmp_path):
    import json
    import autonomous_learning_loop as loop

    warehouse = tmp_path / "data" / "warehouse"
    acquisition = tmp_path / "data" / "acquisition"
    warehouse.mkdir(parents=True)
    acquisition.mkdir(parents=True)
    (warehouse / "entity_registry.json").write_text(json.dumps({
        "entities": [
            {"name": "Huế", "lat": 16.5, "lon": 107.6},
            {"name": "Đà Nẵng"},
            {"name": "Da Nang"},
        ]
    }, ensure_ascii=False), encoding="utf-8")
    (warehouse / "coordinate_index.json").write_text(json.dumps({
        "records": {
            "huế": {"name": "Huế", "lat": 16.462916, "lon": 107.590899},
            "đà nẵng": {"name": "Đà Nẵng", "lat": 16.06814, "lon": 108.222427},
            "đà nẵng ": {"name": "Đà Nẵng", "lat": 15.0, "lon": 108.0},
        }
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(loop, "BASE", tmp_path)

    entities = {row["name"]: row for row in loop.discover_entities()}
    assert entities["Huế"]["lat"] == 16.5
    assert entities["Huế"]["lon"] == 107.6
    assert entities["Đà Nẵng"].get("lat") is None
    assert entities["Da Nang"].get("lat") is None
