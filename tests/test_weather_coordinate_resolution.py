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
    questions = QuestionBrain().generate(entity, domains=["WEATHER"], limit=5)
    weather_question = next(row for row in questions if row["domain"] == "WEATHER")
    assert weather_question["lat"] == 16.0544
    assert weather_question["lon"] == 108.2022

    tasks = ResearchBrain().plan([weather_question])
    assert tasks[0]["lat"] == 16.0544
    assert tasks[0]["lon"] == 108.2022
    assert tasks[0]["entity_id"] == "dn-1"
