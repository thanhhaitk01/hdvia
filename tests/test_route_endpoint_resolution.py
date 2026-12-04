from source_research_engine import SourceResearchEngine

def test_route_question_resolves_two_endpoints(monkeypatch):
    calls = []

    def fake_geocode(name, count=3, language="vi"):
        calls.append(name)
        coords = {
            "Đà Nẵng": {"longitude": 108.2022, "latitude": 16.0544},
            "Hội An": {"longitude": 108.3350, "latitude": 15.8797},
        }
        return {"ok": True, "data": {"results": [coords[name]]}}

    monkeypatch.setattr("source_research_engine.geocode", fake_geocode)
    coords = SourceResearchEngine._route_coords_from_question(
        "Từ Đà Nẵng đến Hội An khoảng bao xa?",
        "Đà Nẵng",
    )
    assert coords == "108.2022,16.0544;108.335,15.8797"
    assert calls == ["Đà Nẵng", "Hội An"]


def test_route_call_uses_resolved_coordinates(monkeypatch):
    engine = SourceResearchEngine()
    monkeypatch.setattr(
        engine,
        "_route_coords_from_question",
        lambda question, entity: "108.2022,16.0544;108.335,15.8797",
    )
    monkeypatch.setattr(
        "source_research_engine.route",
        lambda coords, profile="driving": {
            "ok": True,
            "data": {"routes": [{"distance": 30000, "duration": 3600}]},
        },
    )
    result = engine._call(
        "osrm",
        "Đà Nẵng",
        "Từ Đà Nẵng đến Hội An khoảng bao xa?",
        {"domain": "ROUTE"},
    )
    assert result["ok"] is True


def test_osrm_result_becomes_atomic_route_claims(monkeypatch):
    engine = SourceResearchEngine()
    monkeypatch.setattr(
        "source_research_engine.route",
        lambda coords, profile="driving": {
            "ok": True,
            "data": {
                "routes": [{
                    "distance": 30000,
                    "duration": 3600,
                    "geometry": {"type": "LineString", "coordinates": []},
                }]
            },
        },
    )

    result = engine._call(
        "osrm",
        "Đà Nẵng",
        "Từ Đà Nẵng đến Hội An khoảng bao xa?",
        {
            "domain": "ROUTE",
            # This test isolates OSRM payload normalization; endpoint resolution
            # is covered independently by the tests above.
            "route_coords": "108.2022,16.0544;108.335,15.8797",
        },
    )
    observation = engine._observation(
        "osrm",
        "Đà Nẵng",
        "Từ Đà Nẵng đến Hội An khoảng bao xa?",
        result,
    )

    claims = {
        claim["claim_field"]: claim["claim_value"]
        for claim in observation["atomic_claims"]
    }
    assert claims["distance"] == 30000
    assert claims["travel_time"] == 3600
    assert "route" not in claims
